"""FastMCP-backed server for Open Targets MCP tools."""

from __future__ import annotations

import argparse
import anyio
import fastmcp
import functools
import inspect
import logging
import os
from contextlib import asynccontextmanager
from typing import Annotated, Any, Callable, List, Optional, get_type_hints

from dotenv import load_dotenv
from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from pydantic import Field
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
import mcp.types as mcp_types

from . import __version__
from .exceptions import NetworkError, UpstreamQueryError, ValidationError
from .queries import OpenTargetsClient
from .settings import ServerSettings
from .tools.disease import DiseaseApi
from .tools.drug import DrugApi
from .tools.evidence import EvidenceApi
from .tools.graphql import GraphqlApi
from .tools.meta import MetaApi
from .tools.search import SearchApi
from .tools.study import StudyApi
from .tools.target import TargetApi
from .tools.variant import VariantApi
from .tools.workflows import WorkflowApi
from .resolver import resolve_params
from .utils import (
    MAX_PAGE_SIZE,
    field_paths,
    select_fields,
    validate_field_paths,
    validate_required_int,
)

__all__ = [
    "mcp",
    "get_client",
    "main",
]

# ---------------------------------------------------------------------------
# Logging & environment setup
# ---------------------------------------------------------------------------
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Client lifecycle management
# ---------------------------------------------------------------------------
_client: Optional[OpenTargetsClient] = None


def get_client() -> OpenTargetsClient:
    """Return the active OpenTargetsClient or raise if not initialised."""
    if _client is None:
        raise RuntimeError(
            "OpenTargetsClient not initialised. Tools must be called through the "
            "running MCP server."
        )
    return _client


@asynccontextmanager
async def lifespan(server: FastMCP):
    """Initialise and clean up shared resources for FastMCP."""
    global _client

    logger.info("Starting Open Targets MCP server")
    settings = ServerSettings()
    _client = OpenTargetsClient(base_url=str(settings.open_targets_api_url))
    await _client._ensure_session()

    try:
        yield
    finally:
        if _client is not None:
            await _client.close()
            _client = None
            logger.info("Open Targets MCP server shut down cleanly")


# ---------------------------------------------------------------------------
# FastMCP initialisation
# ---------------------------------------------------------------------------
mcp = FastMCP(
    name="opentargets",
    version=__version__,
    instructions=(
        "Tool selection policy:\n"
        "1) Pass names, symbols or rsIDs directly as ensembl_id/efo_id/chembl_id/variant_id "
        "(or list forms); they auto-resolve. An ambiguous name raises an error listing "
        "candidates: pass one of their IDs. study_id/study_ids take study IDs "
        "(find them with get_studies_by_disease).\n"
        "2) Use get_{entity}_info for basic lookup.\n"
        "3) Use get_{target,disease}_associated_* or get_drug_linked_* for relationships.\n"
        "4) Use get_{target,disease}_known_drugs for therapeutics.\n"
        "5) Use get_drug_repurposing_candidates (the one workflow tool) for multi-hop "
        "disease-target-drug prioritisation.\n"
        "6) If a name fails to resolve, call search_entities to find the canonical ID.\n"
        "7) Use graphql_query only if no curated tool fits.\n"
        "\n"
        "Common conventions:\n"
        "- Every data tool except search_suggestions accepts `fields` to trim the payload to "
        "dot-paths from the response "
        "root key (e.g., [\"target.approvedSymbol\"]); an unknown path is rejected with the "
        "valid ones.\n"
        "- Paging: tools take `page_index` >= 0 and `page_size` in [1, 500]; similar-entity "
        "tools take `size` in the same range. Paged fields come back as `{count, rows}`.\n"
        "- Check `count`, not just `rows`, before concluding something is absent.\n"
        "- Network failures and bad input return readable errors; retry network failures later.\n"
        "- If the Open Targets API rejects a query, the tool error text carries the upstream "
        "GraphQL message (e.g. a field renamed by a data release). Act on that message first; "
        "introspect the schema when it does not name a replacement.\n"
    ),
    mask_error_details=True,
    lifespan=lifespan,
)

_target_api = TargetApi()
_disease_api = DiseaseApi()
_drug_api = DrugApi()
_evidence_api = EvidenceApi()
_search_api = SearchApi()
_variant_api = VariantApi()
_study_api = StudyApi()
_meta_api = MetaApi()
_graphql_api = GraphqlApi()
_workflow_api = WorkflowApi()


def _extract_tool_description(method: Callable[..., Any]) -> str | None:
    """Extract a compact summary from a method's docstring for FastMCP metadata.

    Returns only the leading summary paragraph (text before the first blank
    line or `**section**` heading) so per-tool descriptions stay tight while
    the full docstring remains available for humans via `inspect.getdoc`.
    """
    doc = inspect.getdoc(method)
    if not doc:
        return None
    head = doc.split("\n\n", 1)[0]
    bold_idx = head.find("**")
    if bold_idx != -1:
        head = head[:bold_idx]
    summary = head.strip()
    return summary or None


# Argument descriptions for names that are ambiguous on their own. Only names
# that mean the same thing in every tool belong here.
_PARAM_DESCRIPTIONS = {
    "ensembl_id": "Ensembl gene ID (ENSG00000157764), gene symbol or gene name.",
    "ensembl_ids": "Ensembl gene IDs, gene symbols or gene names.",
    "chembl_id": "ChEMBL ID (CHEMBL1229517) or drug name.",
    "chembl_ids": "ChEMBL IDs or drug names.",
    "efo_id": "MONDO/EFO/HP/Orphanet/DOID ID (MONDO_0005148 or MONDO:0005148) or disease name.",
    "efo_ids": "MONDO/EFO/HP/Orphanet/DOID IDs or disease names.",
    "disease_ids": "MONDO/EFO/HP/Orphanet/DOID IDs or disease names.",
    "study_id": "Study ID such as GCST90002357, from get_studies_by_disease or credible-set results.",
    "page_index": "Zero-based page of results.",
    "page_size": "Rows per page, 1 to 500.",
    "size": "Maximum rows to return, 1 to 500.",
    "threshold": "Minimum similarity score, 0 to 1.",
    "start_year": "Earliest publication year to include.",
    "start_month": "Earliest publication month (1 to 12) in start_year.",
    "end_year": "Latest publication year to include.",
    "end_month": "Latest publication month (1 to 12) in end_year.",
    "operation_name": "Operation to run when the document defines several.",
    "max_concurrency": "Maximum upstream requests in flight at once, 1 to 20.",
    "variant_id": "Variant ID like 1_154453788_C_T, an rsID, or chr-prefixed, colon or hyphen notation.",
    "variant_ids": "One variant: an ID like 1_154453788_C_T, an rsID, or chr-prefixed, colon or "
    "hyphen notation.",
    "fields": 'Dot-paths to keep, from the response root key, e.g. ["target.approvedSymbol"].',
    "entity_names": 'Entity types to include, e.g. ["target", "disease", "drug"].',
    "additional_entity_ids": "Extra target/disease/drug IDs or names to combine with the main entity.",
    "datasource_ids": 'Evidence datasource IDs to keep, e.g. ["eva", "clinical_precedence", "gwas_credible_sets"].',
    "enable_indirect": "Also include data annotated on descendant diseases; false (default) = direct only.",
    "study_types": "Study types: gwas, eqtl, pqtl, sqtl, tuqtl, sceqtl, scpqtl, scsqtl, sctuqtl.",
    "regions": "No longer supported upstream; leave unset (use variant_ids for positions).",
    "credible_set_id": "Credible-set ID (`credibleSetId`) from credible-set results; "
    "IDs change between Open Targets releases.",
    "credible_set_ids": "Credible-set IDs (`credibleSetId`) from credible-set results; "
    "IDs change between Open Targets releases.",
    "category_id": 'Facet category from `categories[].name`, e.g. "GO:BP" or "Reactome".',
    "source_database": "Interaction source: intact, reactome, signor or string.",
    "compact": "Return a smaller response: totals, with a count or one page in place of each "
    "long nested list.",
    "tissues": 'Tissue names or IDs to keep, e.g. ["lung", "breast"]; all tissues by default.',
    "include_screens": "Also return each tissue's individual cell-line screens; large, so "
    "combine with `tissues`.",
    "type_names": 'Schema types to define in full, e.g. ["Target", "Page"]; omit for the '
    "root Query type and the list of type names.",
}
# Tool-specific wording where a shared name does not apply.
_PARAM_DESCRIPTION_OVERRIDES = {
    ("get_studies_by_disease", "study_id"): "Keep only this study.",
    ("get_similar_targets", "entity_id"): "Reference target: Ensembl gene ID, gene symbol or gene name.",
    ("get_target_interactions", "score_threshold"): "Minimum interaction score, 0 to 1.",
    ("search_entities", "query_string"): 'Free-text search term, e.g. "BRAF" or "melanoma".',
    ("search_facets", "query_string"): "Free-text term to facet on; all records when omitted.",
    ("search_suggestions", "query_prefix"): "Start of a name, at least three characters.",
    ("search_suggestions", "max_suggestions"): "Maximum suggestions to return.",
    ("map_ids", "query_terms"): 'Names, symbols or IDs to map, e.g. ["BRAF", "melanoma", "rs7412"].',
    ("graphql_query", "query_string"): "GraphQL query document; mutations are rejected.",
    ("graphql_query", "variables"): "Variables for the query document.",
    ("graphql_batch_query", "query_string"): "GraphQL query document, run once per entry of variables_list.",
    ("graphql_batch_query", "variables_list"): "One variables object per execution, at most 500.",
    ("graphql_batch_query", "key_field"): "Variable whose value labels each result, e.g. the ID variable.",
    ("get_drug_repurposing_candidates", "min_association_score"): "Minimum disease-target association score for a target to be considered, 0 to 1.",
    ("get_drug_repurposing_candidates", "max_targets"): "Maximum associated targets to evaluate, 1 to 200.",
    ("get_drug_repurposing_candidates", "min_clinical_phase"): "Minimum clinical phase (0 to 4) for a drug-target row to count.",
    ("get_drug_repurposing_candidates", "approved_only"): "Keep only approved drugs.",
    ("get_drug_repurposing_candidates", "max_drugs_per_target"): "Maximum known-drug rows to read per target, 1 to 100.",
    ("get_drug_repurposing_candidates", "max_candidates"): "Maximum drug candidates to return, 1 to 200.",
    ("search_facets", "entity_names"): 'Entity types to include: "target" and/or "disease".',
    ("get_target_pathways_and_go_terms", "page_index"): "Zero-based page of GO terms and of "
    "pathways; only with compact=true.",
    ("get_target_pathways_and_go_terms", "page_size"): "Rows per page of GO terms and of "
    "pathways; only with compact=true.",
    ("get_credible_sets", "study_ids"): "One study ID whose credible sets to list.",
}


def _make_tool_wrapper(method: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap an API coroutine so the shared client is injected automatically."""
    signature = inspect.signature(method)
    known_paths = field_paths().get(method.__name__)
    # Tools written without a `fields` argument get one here.
    adds_fields = known_paths is not None and "fields" not in signature.parameters

    @functools.wraps(method)
    async def wrapper(**kwargs: Any) -> Any:
        client = get_client()
        try:
            fields = kwargs.pop("fields", None) if adds_fields else kwargs.get("fields")
            if fields and known_paths is not None:
                validate_field_paths(fields, known_paths)
            resolved = await resolve_params(client, kwargs)
            if "page_index" in resolved:
                validate_required_int(resolved["page_index"], "page_index", minimum=0)
            if "page_size" in resolved:
                validate_required_int(
                    resolved["page_size"],
                    "page_size",
                    minimum=1,
                    maximum=MAX_PAGE_SIZE,
                )
            result = await method(client, **resolved)
            return select_fields(result, fields) if adds_fields else result
        except UpstreamQueryError as exc:
            # Actionable upstream detail (e.g. a field renamed by a data
            # release) must reach the caller despite mask_error_details.
            raise ToolError(f"Open Targets API rejected the query: {exc}") from exc
        except ValidationError as exc:
            # Bad input is the caller's to correct, so it needs to say what.
            raise ToolError(str(exc)) from exc
        except NetworkError as exc:
            # Transport failures are transient; say so instead of a masked error.
            raise ToolError(f"Open Targets API unreachable: {exc}; retry later") from exc

    hints = get_type_hints(method)
    if adds_fields:
        hints["fields"] = Optional[List[str]]
    descriptions = {
        name: _PARAM_DESCRIPTION_OVERRIDES.get(
            (method.__name__, name), _PARAM_DESCRIPTIONS.get(name)
        )
        for name in hints
    }
    # A new dict: functools.wraps shares the method's own __annotations__.
    wrapper.__annotations__ = {
        name: Annotated[hint, Field(description=descriptions[name])]
        if descriptions.get(name)
        else hint
        for name, hint in hints.items()
    }
    params = list(signature.parameters.values())[1:]
    if adds_fields:
        params.append(
            inspect.Parameter(
                "fields",
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                default=None,
                annotation=wrapper.__annotations__["fields"],
            )
        )
    wrapper.__signature__ = signature.replace(parameters=params)  # type: ignore[attr-defined]

    # Preserve the original method docstring for tooling and auto-generated metadata.
    wrapper.__doc__ = inspect.getdoc(method)

    return wrapper


def register_all_api_methods() -> None:
    """Register every coroutine defined on the API mixins as FastMCP tools."""
    api_instances = (
        _target_api,
        _disease_api,
        _drug_api,
        _evidence_api,
        _search_api,
        _variant_api,
        _study_api,
        _meta_api,
        _graphql_api,
        _workflow_api,
    )

    for api in api_instances:
        for name in dir(api):
            if name.startswith("_"):
                continue
            method = getattr(api, name)
            if not inspect.iscoroutinefunction(method):
                continue
            wrapper = _make_tool_wrapper(method)
            description = _extract_tool_description(method)
            tool_decorator = mcp.tool(
                name=name,
                description=description,
                annotations={"readOnlyHint": True},
            )
            tool_decorator(wrapper)
            logger.debug("Registered tool: %s", name)


register_all_api_methods()


# ---------------------------------------------------------------------------
# Discovery endpoint for HTTP/SSE transports
# ---------------------------------------------------------------------------


@mcp.custom_route("/.well-known/mcp.json", methods=["GET"], include_in_schema=False)
async def discovery_endpoint(request: Request) -> JSONResponse:
    """Expose MCP discovery metadata for HTTP/SSE clients."""

    base_url = str(request.base_url).rstrip("/")
    sse_path = fastmcp.settings.sse_path.lstrip("/")
    message_path = fastmcp.settings.message_path.lstrip("/")
    http_path = fastmcp.settings.streamable_http_path.lstrip("/")

    transports: dict[str, dict[str, str]] = {
        "sse": {
            "url": f"{base_url}/{sse_path}",
            "messageUrl": f"{base_url}/{message_path}",
        }
    }

    transports["http"] = {
        "url": f"{base_url}/{http_path}",
    }

    discovery = {
        "protocolVersion": mcp_types.LATEST_PROTOCOL_VERSION,
        "server": {
            "name": mcp.name,
            "version": mcp.version,
            "instructions": mcp.instructions,
        },
        "capabilities": mcp_types.ServerCapabilities(
            tools=mcp_types.ToolsCapability(listChanged=True)
        ).model_dump(mode="json"),
        "transports": transports,
    }

    return JSONResponse(discovery)


@mcp.custom_route("/", methods=["GET"], include_in_schema=False)
async def root_health(_: Request) -> JSONResponse:
    """Simple health check endpoint."""

    return JSONResponse({"status": "ok"})


@mcp.custom_route(fastmcp.settings.sse_path, methods=["POST"], include_in_schema=False)
async def sse_message_fallback(_: Request) -> Response:
    """Gracefully handle clients that POST to the SSE endpoint."""

    return Response(status_code=204)


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------
def _build_arg_parser(settings: ServerSettings) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Open Targets MCP Server",
        epilog=(
            "Environment overrides: MCP_TRANSPORT, FASTMCP_SERVER_HOST, "
            "FASTMCP_SERVER_PORT, OPEN_TARGETS_API_URL, "
            "OPEN_TARGETS_RATE_LIMIT_ENABLED, OPEN_TARGETS_RATE_LIMIT_RPS, "
            "OPEN_TARGETS_RATE_LIMIT_BURST"
        ),
    )
    parser.add_argument(
        "--version",
        action="store_true",
        help="Print package version and exit",
    )
    parser.add_argument(
        "--list-tools",
        action="store_true",
        help="List available tools and exit",
    )
    parser.add_argument(
        "--transport",
        choices=["stdio", "sse", "http"],
        default=settings.mcp_transport,
        help="Transport protocol to expose (stdio, sse, or http)",
    )
    parser.add_argument(
        "--host",
        default=settings.fastmcp_server_host,
        help="Host for the HTTP and SSE transports (default: 127.0.0.1; use 0.0.0.0 to accept remote connections)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=settings.fastmcp_server_port,
        help="Port for the HTTP and SSE transports (default: 8000)",
    )
    parser.add_argument(
        "--api",
        default=str(settings.open_targets_api_url),
        help="Open Targets GraphQL endpoint URL",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable verbose (DEBUG level) logging",
    )
    parser.add_argument(
        "--rate-limiting",
        action="store_true",
        default=settings.open_targets_rate_limit_enabled,
        help="Enable global rate limiting with default/custom settings",
    )
    parser.add_argument(
        "--rate-limit-rps",
        type=float,
        default=settings.open_targets_rate_limit_rps,
        help="Enable global rate limiting with this max requests/second (0 disables)",
    )
    parser.add_argument(
        "--rate-limit-burst",
        type=int,
        default=settings.open_targets_rate_limit_burst,
        help="Burst capacity used when rate limiting is enabled",
    )
    return parser


def _handle_immediate_cli_flags(args: argparse.Namespace) -> bool:
    if args.version:
        print(f"opentargets-mcp {__version__}")
        return True

    if args.list_tools:
        tools = anyio.run(_collect_tools)
        _print_tool_list(tools)
        return True

    return False


async def _collect_tools() -> list[Any] | dict[str, Any]:
    return await mcp.list_tools()


def _print_tool_list(tools: list[Any] | dict[str, Any]) -> None:
    if isinstance(tools, dict):
        entries = sorted(tools.items(), key=lambda item: item[0])
    else:
        entries = sorted(((tool.name, tool) for tool in tools), key=lambda item: item[0])

    for name, tool in entries:
        description = (tool.description or "").strip().splitlines()
        first_line = description[0] if description else "No description available"
        print(f"{name}: {first_line}")


def _validate_cli_args(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
) -> None:
    if args.port < 1:
        parser.error("--port must be >= 1")
    if args.port > 65535:
        parser.error("--port must be <= 65535")
    if args.rate_limit_burst < 1:
        parser.error("--rate-limit-burst must be >= 1")
    if args.rate_limit_rps < 0:
        parser.error("--rate-limit-rps must be >= 0")


def _apply_cli_configuration(
    args: argparse.Namespace,
    settings: ServerSettings,
) -> None:
    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    if args.api:
        os.environ["OPEN_TARGETS_API_URL"] = args.api

    if args.rate_limiting and args.rate_limit_rps == 0:
        # Sensible defaults when enable-only mode is requested.
        args.rate_limit_rps = 3.0
        if args.rate_limit_burst == settings.open_targets_rate_limit_burst:
            args.rate_limit_burst = 100

    if args.transport in {"sse", "http"}:
        os.environ["FASTMCP_SERVER_HOST"] = args.host
        os.environ["FASTMCP_SERVER_PORT"] = str(args.port)
        fastmcp.settings.host = args.host
        fastmcp.settings.port = args.port
        logger.info(
            "Configured %s host=%s port=%s",
            args.transport.upper(),
            args.host,
            args.port,
        )


def _log_cli_startup(args: argparse.Namespace) -> None:
    logger.info(
        "Starting Open Targets MCP server (transport=%s, host=%s, port=%s)",
        args.transport,
        args.host,
        args.port,
    )

    api_url = os.getenv("OPEN_TARGETS_API_URL")
    if api_url is not None:
        logger.info("Using Open Targets API URL: %s", api_url)
    else:
        logger.info("Using default Open Targets API URL")


def _configure_rate_limiting(args: argparse.Namespace) -> None:
    if args.rate_limit_rps > 0:
        from fastmcp.server.middleware.rate_limiting import RateLimitingMiddleware

        mcp.add_middleware(
            RateLimitingMiddleware(
                max_requests_per_second=args.rate_limit_rps,
                burst_capacity=args.rate_limit_burst,
                global_limit=True,
            )
        )
        logger.info(
            "Enabled global rate limiting: %.2f req/s (burst=%s)",
            args.rate_limit_rps,
            args.rate_limit_burst,
        )


def _run_transport(args: argparse.Namespace) -> None:
    try:
        if args.transport == "http":

            async def run_http():
                await mcp.run_http_async(host=args.host, port=args.port)

            anyio.run(run_http)
        else:
            mcp.run(transport=args.transport)
    except KeyboardInterrupt:  # pragma: no cover - user interaction
        logger.info("Server interrupted by user")
    except Exception:  # pragma: no cover - unexpected runtime failure
        logger.exception("Server encountered an unrecoverable error")
        raise


def main() -> None:
    # Loaded here, not on import, so importing the server has no side effects.
    load_dotenv()
    settings = ServerSettings()
    parser = _build_arg_parser(settings)
    args = parser.parse_args()

    if _handle_immediate_cli_flags(args):
        return

    _validate_cli_args(parser, args)
    _apply_cli_configuration(args, settings)
    _log_cli_startup(args)
    _configure_rate_limiting(args)
    _run_transport(args)


if __name__ == "__main__":  # pragma: no cover
    main()
