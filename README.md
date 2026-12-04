# Open Targets MCP Server

[![CI](https://img.shields.io/github/actions/workflow/status/nickzren/opentargets-mcp/ci.yml?label=CI)](https://github.com/nickzren/opentargets-mcp/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/opentargets-mcp)](https://pypi.org/project/opentargets-mcp/)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Registry](https://img.shields.io/badge/MCP-Registry-blue)](https://registry.modelcontextprotocol.io/v0/servers?search=nickzren/opentargets&version=latest)
[![License: MIT](https://img.shields.io/github/license/nickzren/opentargets-mcp)](https://github.com/nickzren/opentargets-mcp/blob/main/LICENSE)

A read-only MCP server for exploring targets, diseases, drugs and genetic evidence through the [Open Targets Platform](https://platform.opentargets.org/). Use names or IDs, retrieve supporting evidence, and explore drug-repurposing candidates. No Open Targets API key required.

<!-- mcp-name: io.github.nickzren/opentargets -->

## Install

Requires [uv](https://docs.astral.sh/uv/getting-started/installation/).

**Claude Code**
```bash
claude mcp add opentargets -- uvx opentargets-mcp
```

**Claude Desktop and Cursor**: add this to `claude_desktop_config.json` (Settings → Developer → Edit Config) or `~/.cursor/mcp.json`, then restart:
```json
{
  "mcpServers": {
    "opentargets": {
      "command": "uvx",
      "args": ["opentargets-mcp"]
    }
  }
}
```

**VS Code**
```bash
code --add-mcp '{"name":"opentargets","command":"uvx","args":["opentargets-mcp"]}'
```

**Codex**
```bash
codex mcp add opentargets -- uvx opentargets-mcp
```

Any other stdio MCP client works the same way: command `uvx`, argument `opentargets-mcp`.

Tips:
- If the client reports `spawn uvx ENOENT`, use the full path from `which uvx`.
- Use `opentargets-mcp@latest` as the argument to pick up new releases.
- On Apple Silicon, a `cryptography` build error can indicate uv picked an Intel (Rosetta) Python. `uv python find` is a first clue; cached tool environments and desktop clients may use a different interpreter.

## What you can ask

- "Which drugs target EGFR, and how far along are they?"
- "Which genes are most strongly associated with asthma?"
- "Show the evidence linking BRAF to melanoma."
- "Suggest drug repurposing candidates for type 2 diabetes."

Use names or IDs: gene symbols, disease and drug names, rsIDs, or Ensembl, MONDO and ChEMBL IDs. If a name matches several entities, the tool lists the candidates so you can pick one.

## Tools

65 tools. Run `uvx opentargets-mcp --list-tools` for the full list.

| Area | Examples |
|---|---|
| Targets | `get_target_info`, `get_target_known_drugs` |
| Diseases | `get_disease_info`, `get_disease_associated_targets` |
| Drugs | `get_drug_info`, `get_drug_adverse_events` |
| Evidence | `get_target_disease_evidence` |
| Variants and studies | `get_variant_info`, `get_credible_sets` |
| Search and lookup | `search_entities`, `map_ids` |
| Workflow | `get_drug_repurposing_candidates` |
| Raw GraphQL | `graphql_query`, `graphql_schema` |

Every data tool except `search_suggestions` accepts `fields` (dot-paths such as `["target.approvedSymbol"]`) to return only what you need; a path the tool cannot return is rejected with the valid ones. For anything the curated tools don't cover, use `graphql_query`; `graphql_schema` lists the schema's types, and returns the definitions of the ones you name.

Evidence results include datasource IDs and PubMed references where available. Use `get_api_metadata` to record the Open Targets API and data release with your analysis. `clinicalReportCount` counts report records, not unique trials; use `graphql_query` for full reports.

Paged results come back as `{count, rows}`; `count` is the total, so check it before concluding something is absent. Target–disease evidence includes rows annotated on descendant diseases, and each row names the disease it was annotated on. Credible set IDs change between Open Targets releases.

Three tools can return more than an agent can read for a well-studied entity: `get_target_known_drugs`, `get_drug_info` and `get_target_pathways_and_go_terms`. Pass `compact=True` for totals, with a count or one page in place of each long list.

## How it works

```mermaid
flowchart LR
    A(["AI agent<br/>Claude · Codex · VS Code · Cursor"])

    subgraph S["opentargets-mcp"]
        direction TB
        S1["1. Resolve names to IDs"]
        S2["2. Run read-only queries"]
        S3["3. Return structured JSON"]
        S1 --> S2 --> S3
    end

    subgraph O["Open Targets Platform"]
        direction TB
        API["GraphQL API"]
        DB[("ChEMBL · GWAS Catalog<br/>ClinVar · Europe PMC · more")]
        API --- DB
    end

    A <-->|MCP| S
    S <-->|GraphQL| O

    classDef client fill:#e8f0fe,stroke:#4285f4,color:#1f2328
    classDef step fill:#ffffff,stroke:#34a853,color:#1f2328
    classDef data fill:#ffffff,stroke:#f9ab00,color:#1f2328
    class A client
    class S1,S2,S3 step
    class API,DB data
    style S fill:#e6f4ea,stroke:#34a853,color:#1f2328
    style O fill:#fef7e0,stroke:#f9ab00,color:#1f2328
```

Ask in plain language; the server turns names into Open Targets IDs, runs read-only queries and returns structured results. No API key needed.

## Configuration

The defaults work for local use. To change them, set environment variables or pass flags (`uvx opentargets-mcp --help`):

| Variable | Flag | Default |
|---|---|---|
| `MCP_TRANSPORT` | `--transport` | `stdio` (also `http`, `sse`) |
| `FASTMCP_SERVER_HOST` | `--host` | `127.0.0.1`; the Docker image sets `0.0.0.0` |
| `FASTMCP_SERVER_PORT` | `--port` | `8000` |
| `OPEN_TARGETS_API_URL` | `--api` | `https://api.platform.opentargets.org/graphql` |
| `OPEN_TARGETS_RATE_LIMIT_RPS` | `--rate-limit-rps` | `0` (off); limits incoming MCP requests |
| `OPEN_TARGETS_RATE_LIMIT_BURST` | `--rate-limit-burst` | `20` |

Proxies are read from `HTTPS_PROXY`, `HTTP_PROXY` and `NO_PROXY`.

## Self-host

From source:
```bash
git clone https://github.com/nickzren/opentargets-mcp
cd opentargets-mcp
uv run opentargets-mcp
```

With Docker (HTTP on port 8000), from the clone:
```bash
docker compose up -d --build
```
Connect your MCP client to `http://localhost:8000/mcp`.

## Development

```bash
uv sync --extra dev
uv run ruff check src tests
uv run pytest -m "not live"   # offline
uv run pytest -m live         # calls the Open Targets API
```

Example scripts are in [`examples/`](https://github.com/nickzren/opentargets-mcp/tree/main/examples).

## Upgrading to 0.9

- **HTTP and SSE listen on `127.0.0.1` by default**, not on every network interface, because the server has no authentication. To accept connections from other machines, pass `--host 0.0.0.0` or set `FASTMCP_SERVER_HOST=0.0.0.0`. The Docker image and `docker compose` already do, so they are unchanged.
- **DepMap essentiality**: `get_target_depmap_essentiality` now returns a summary, one row per tissue: the number of cell lines screened, how many of those have a score, how many score at or below -1, and the min, median and max gene effect. The full response was about 327 KB for any gene, too large for an agent to read. To get the individual cell-line screens, pass `include_screens=True`, ideally with `tissues`:

  ```python
  # 0.8: every screen in every tissue
  await api.get_target_depmap_essentiality(client, "ENSG00000157764")
  # 0.9: the same rows, each with its `screens`
  await api.get_target_depmap_essentiality(client, "ENSG00000157764", include_screens=True)
  # 0.9: one tissue's screens
  await api.get_target_depmap_essentiality(
      client, "ENSG00000157764", tissues=["skin of body"], include_screens=True
  )
  ```

- **`fields`**: every data tool except `search_suggestions` now accepts it (61 of the 65 tools; the other three take a raw GraphQL query), and paths are checked. A path the tool can never return is an error that names the closest valid path; before, it returned empty objects. A valid path is accepted even when the result is empty.
- **Compact responses**: `get_target_known_drugs`, `get_drug_info` and `get_target_pathways_and_go_terms` take a new `compact` argument. It is off by default in 0.9, so existing calls are unchanged, and is planned to become the default in 1.0.
- **`.env`**: the file is read when the command-line server starts, not when `opentargets_mcp.server` is imported. Code that imports the module and relied on that calls `dotenv.load_dotenv()` first.

## Upgrading to 0.8

0.8 moves to the GraphQL API that Open Targets introduced with the 26.12 release; the previous API is switched off on 1 February 2027. If you set `OPEN_TARGETS_API_URL` to the old `/api/v4/graphql` address, remove it.

- **Paging**: `cursor` is gone. Evidence, literature and disease known-drug tools take `page_index` and `page_size`.
- **Lists became pages**: drug warnings, pharmacogenomics, mouse phenotypes, DepMap essentiality and similar entities return `{count, rows}`. `get_drug_linked_diseases` is paged too (10 rows by default), and similar-entity `size` is capped at 500.
- **Credible sets**: `study_locus_id` is now `credible_set_id`, and fields follow the new names (`credibleSetId`, `leadVariant`, `fineMappingMethod`, `logBayesFactor`). `get_credible_sets` takes credible set IDs, one study or one variant; filtering by region is no longer possible.
- **Evidence scope**: `get_target_disease_evidence` no longer takes `enable_indirect`, because the API always includes descendant diseases. `get_target_disease_biomarkers` keeps it and reads the Cancer Biomarkers datasource: rows are that datasource's flat fields (`diseaseId`, `biomarkerGeneticVariations`, `drugName` and so on), and `filteredCount`, `unfilteredCount` and `upstreamCount` are gone because `count` is now exact.
- **Moved or renamed fields**: `adverseEvents.criticalValue` is `adverseEvents.stats.criticalValue`, and `adverseEvents` is `null` for a drug with no pharmacovigilance data. Literature `earliestPubYear` and `filteredCount` are replaced by `stats.earliestPubDate`. Expression `specificity_score` and `distribution_score` are `specificityScore` and `distributionScore`. Variant intervals carry the biosample name under `biosample`, and transcript consequences no longer have SIFT or PolyPhen predictions.
- **Approval**: `isApproved` is true only at clinical stage `APPROVAL`; a Phase 4 trial no longer counts.
- **Schema**: `graphql_schema` returns the root `Query` type and the names of every other type (about 13 KB); pass `type_names` for full definitions. The whole schema grew to about 225 KB and is no longer returned in one piece.
- **Removed**: `get_gene_ontology_terms`, `get_disease_otar_projects` and `get_target_tep`, whose data the API no longer serves.

## License

[MIT](https://github.com/nickzren/opentargets-mcp/blob/main/LICENSE)
