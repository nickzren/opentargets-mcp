"""Every `fields` path a tool can return, generated from the tools themselves.

`fields` paths are validated against `src/opentargets_mcp/field_paths.json`.
That file is not written by hand: each tool is run against a synthetic upstream
response built from its own query and the schema snapshot, and the keys of what
the tool returns are recorded. Renamed roots, aliases and derived fields are
therefore included without a separate declaration.

Regenerate after changing a tool's query or response with
`uv run python -m tests.test_field_paths`.
"""

import asyncio
import inspect
import itertools
import json
import pathlib
import re

import pytest
from fastmcp import Client
from graphql import (
    FieldNode,
    FragmentDefinitionNode,
    FragmentSpreadNode,
    InlineFragmentNode,
    OperationDefinitionNode,
    VariableNode,
    build_schema,
    get_named_type,
    is_enum_type,
    is_list_type,
    is_non_null_type,
    is_union_type,
    parse,
)

import opentargets_mcp
import opentargets_mcp.server as server_module
from opentargets_mcp.exceptions import ValidationError
from opentargets_mcp.tools import (
    DiseaseApi,
    DrugApi,
    EvidenceApi,
    MetaApi,
    SearchApi,
    StudyApi,
    TargetApi,
    VariantApi,
    WorkflowApi,
)
from opentargets_mcp.utils import field_paths, select_fields, validate_field_paths

SNAPSHOT = pathlib.Path(__file__).parent / "fixtures" / "schema.graphql"
OUTPUT = pathlib.Path(opentargets_mcp.__file__).parent / "field_paths.json"

# Tools whose response is not a fixed shape of named fields.
NO_FIELDS = {"graphql_query", "graphql_batch_query", "graphql_schema", "search_suggestions"}

ARGUMENTS = {
    "ensembl_id": "ENSG00000157764",
    "efo_id": "MONDO_0005105",
    "chembl_id": "CHEMBL25",
    "variant_id": "1_154453788_C_T",
    "study_id": "GCST90002357",
    "credible_set_id": "x",
    "entity_id": "ENSG00000157764",
    "disease_ids": ["MONDO_0005105"],
    "ensembl_ids": ["ENSG00000157764"],
    "efo_ids": ["MONDO_0005105"],
    "chembl_ids": ["CHEMBL25"],
    "query_terms": ["BRAF"],
    "query_string": "BRAF",
}
# Tools that need particular arguments to produce each of their response shapes.
ARGUMENT_SETS = {
    "get_credible_sets": [
        {"credible_set_ids": ["x"]},
        {"study_ids": ["GCST90002357"]},
        {"variant_ids": ["1_154453788_C_T"]},
    ],
    "get_drug_repurposing_candidates": [{"min_clinical_phase": 0}],
}
SCALARS = {"Int": 1, "Float": 1.0, "Boolean": True}
# Enough passes to pick every member of the largest union (search results: 5 entity types).
UNION_PICKS = 5


def _synthesize(schema, query, variables, pick):
    """Build a response for `query` with one value for every field it would return."""
    document = parse(query)
    fragments = {
        definition.name.value: definition
        for definition in document.definitions
        if isinstance(definition, FragmentDefinitionNode)
    }

    def value(type_, selection):
        if is_non_null_type(type_):
            return value(type_.of_type, selection)
        if is_list_type(type_):
            return [value(type_.of_type, selection)]
        if selection.selection_set:
            if is_union_type(type_):
                type_ = type_.types[pick % len(type_.types)]
            return fill(type_, selection.selection_set)
        if is_enum_type(type_):
            return next(iter(type_.values))
        return SCALARS.get(get_named_type(type_).name, "x")

    def included(selection):
        # graphql-core 3.3 gives None, not an empty tuple, for a field without directives.
        for directive in selection.directives or ():
            condition = directive.arguments[0].value
            flag = variables[condition.name.value] if isinstance(condition, VariableNode) else condition.value
            if flag != (directive.name.value == "include"):
                return False
        return True

    def fill(parent, selection_set):
        result = {}
        for selection in selection_set.selections:
            if not included(selection):
                continue
            if isinstance(selection, FieldNode):
                name = selection.name.value
                key = selection.alias.value if selection.alias else name
                result[key] = parent.name if name == "__typename" else value(parent.fields[name].type, selection)
            elif isinstance(selection, InlineFragmentNode):
                if selection.type_condition is None or selection.type_condition.name.value == parent.name:
                    result.update(fill(parent, selection.selection_set))
            elif isinstance(selection, FragmentSpreadNode):
                result.update(fill(parent, fragments[selection.name.value].selection_set))
        return result

    operation = next(
        definition
        for definition in document.definitions
        if isinstance(definition, OperationDefinitionNode)
    )
    return fill(schema.query_type, operation.selection_set)


class _SyntheticClient:
    base_url = "https://synthetic.test/graphql"

    def __init__(self, schema, pick):
        self.schema = schema
        self.pick = pick

    async def _query(self, query, variables=None):
        return _synthesize(self.schema, query, variables or {}, self.pick)


def _key_paths(value, prefix=""):
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else key
            yield path
            yield from _key_paths(child, path)
    elif isinstance(value, list):
        for item in value:
            yield from _key_paths(item, prefix)


def _tools():
    for api in (
        TargetApi(),
        DiseaseApi(),
        DrugApi(),
        EvidenceApi(),
        SearchApi(),
        VariantApi(),
        StudyApi(),
        MetaApi(),
        WorkflowApi(),
    ):
        for name in dir(api):
            method = getattr(api, name)
            if (
                not name.startswith("_")
                and inspect.iscoroutinefunction(method)
                and name not in NO_FIELDS
            ):
                yield name, method


def _argument_sets(name, method):
    """Yield the calls that together exercise every response shape of a tool."""
    parameters = list(inspect.signature(method).parameters.values())[1:]
    required = {
        parameter.name: ARGUMENTS[parameter.name]
        for parameter in parameters
        if parameter.default is inspect.Parameter.empty
    }
    bases = [{**required, **extra} for extra in ARGUMENT_SETS.get(name, [{}])]
    yield from bases
    # A flag such as `compact` or `include_screens` changes which keys come back.
    for parameter in parameters:
        if isinstance(parameter.default, bool):
            yield {**bases[0], parameter.name: not parameter.default}


async def _generate():
    schema = build_schema(SNAPSHOT.read_text())
    result = {}
    for name, method in sorted(_tools()):
        paths = set()
        for kwargs, pick in itertools.product(_argument_sets(name, method), range(UNION_PICKS)):
            paths.update(_key_paths(await method(_SyntheticClient(schema, pick), **kwargs)))
        result[name] = sorted(paths)
    return result


def _render(paths_by_tool):
    lines = [f"  {json.dumps(tool)}: {json.dumps(paths)}" for tool, paths in paths_by_tool.items()]
    return "{\n" + ",\n".join(lines) + "\n}\n"


# ---------------------------------------------------------------------------
# The generated file
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_field_paths_file_matches_the_tools():
    assert OUTPUT.read_text() == _render(await _generate()), (
        "field_paths.json is stale: run `uv run python -m tests.test_field_paths`"
    )


@pytest.mark.asyncio
async def test_every_data_tool_accepts_fields_and_the_rest_do_not():
    async with Client(server_module.mcp) as mcp_client:
        tools = await mcp_client.list_tools()

    with_fields = {tool.name for tool in tools if "fields" in tool.inputSchema["properties"]}
    assert with_fields == {tool.name for tool in tools} - NO_FIELDS
    assert with_fields == set(field_paths())


def test_generated_paths_cover_renamed_roots_aliases_and_derived_fields():
    paths = field_paths()
    # Root re-keyed from `disease` to `target`.
    assert "target.evidences.rows.disease.id" in paths["get_target_disease_evidence"]
    # Renamed from drugAndClinicalCandidates, with derived row and drug fields.
    known_drugs = paths["get_target_known_drugs"]
    assert {
        "target.knownDrugs.rows.phase",
        "target.knownDrugs.rows.status",
        "target.knownDrugs.rows.clinicalReportCount",
        "target.knownDrugs.rows.drug.blackBoxWarning",
        # Only returned with compact=True, but still a valid path to ask for.
        "target.knownDrugs.rows.diseaseCount",
        "target.knownDrugs.rows.diseases.disease.name",
    } <= known_drugs
    assert "target.drugAndClinicalCandidates" not in known_drugs
    # `id` is an alias of the upstream `variantId`.
    assert "variant.id" in paths["get_variant_info"]
    assert "variant.variantId" not in paths["get_variant_info"]
    # A field inside one member of a union.
    assert "search.hits.object.approvedSymbol" in paths["search_entities"]
    assert "search.hits.object.rsIds" in paths["search_entities"]
    # Returned only with include_screens=True.
    assert "target.depMapEssentiality.rows.screens.cellLineName" in paths["get_target_depmap_essentiality"]
    # One selector of three.
    assert "credibleSets.rows.credibleSetId" in paths["get_credible_sets"]


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------

KNOWN = frozenset(
    {"target", "target.id", "target.approvedSymbol", "target.genomicLocation", "target.genomicLocation.start"}
)


@pytest.mark.parametrize(
    "fields",
    [
        ["target.approvedSymbol"],
        ["target"],
        ["target.genomicLocation"],
        ["target..id"],
    ],
)
def test_known_paths_and_their_parents_are_accepted(fields):
    validate_field_paths(fields, KNOWN)


@pytest.mark.parametrize("path", ["", "...", "."])
def test_a_path_that_names_nothing_is_rejected(path):
    """It would select nothing, which returns the whole response."""
    with pytest.raises(ValidationError, match=rf"Empty fields path '{re.escape(path)}': start from target$"):
        validate_field_paths(["target.id", path], KNOWN)


def test_a_path_below_a_leaf_says_the_leaf_has_no_subfields():
    with pytest.raises(ValidationError, match=r"'target.id.foo': target.id has no subfields$"):
        validate_field_paths(["target.id.foo"], KNOWN)


@pytest.mark.parametrize(
    "fields", [["target", "target.id"], ["target.id", "target"], ["target.id", "target", "target.id"]]
)
def test_a_parent_keeps_its_whole_subtree_whatever_the_order(fields):
    payload = {"target": {"id": "ENSG00000157764", "approvedSymbol": "BRAF"}, "other": 1}

    assert select_fields(payload, fields) == {"target": payload["target"]}


def test_sibling_paths_and_list_rows_are_projected():
    payload = {"target": {"id": "x", "rows": [{"a": 1, "b": 2}, {"a": 3, "b": 4}], "extra": True}}

    assert select_fields(payload, ["target.rows.a", "target.id"]) == {
        "target": {"id": "x", "rows": [{"a": 1}, {"a": 3}]}
    }


def test_a_misspelled_path_names_the_closest_one():
    with pytest.raises(ValidationError, match=r"'target.aprovedSymbol': did you mean target.approvedSymbol\?"):
        validate_field_paths(["target.id", "target.aprovedSymbol"], KNOWN)


def test_an_unrelated_path_lists_what_is_valid_at_that_level():
    with pytest.raises(ValidationError, match=r"'target.genomicLocation.zzz': valid here: target.genomicLocation.start$"):
        validate_field_paths(["target.genomicLocation.zzz"], KNOWN)
    with pytest.raises(ValidationError, match=r"'disease.id': valid here: target$"):
        validate_field_paths(["disease.id"], KNOWN)


class _CannedClient:
    def __init__(self, response):
        self.response = response
        self.queries = 0

    async def _query(self, _query, variables=None):
        self.queries += 1
        return self.response


async def _call(monkeypatch, tool, arguments, response):
    client = _CannedClient(response)
    monkeypatch.setattr(server_module, "get_client", lambda: client)
    async with Client(server_module.mcp) as mcp_client:
        result = await mcp_client.call_tool(tool, arguments, raise_on_error=False)
    return client, result


@pytest.mark.asyncio
async def test_fields_trims_a_tool_that_had_no_fields_argument(monkeypatch):
    response = {"target": {"id": "ENSG00000157764", "approvedSymbol": "BRAF", "tractability": [{"label": "x"}]}}

    _client, result = await _call(
        monkeypatch,
        "get_target_tractability",
        {"ensembl_id": "ENSG00000157764", "fields": ["target.approvedSymbol"]},
        response,
    )

    assert result.structured_content == {"target": {"approvedSymbol": "BRAF"}}


@pytest.mark.asyncio
async def test_an_unknown_path_is_rejected_before_any_request(monkeypatch):
    client, result = await _call(
        monkeypatch,
        "get_target_info",
        {"ensembl_id": "ENSG00000157764", "fields": ["target.aprovedSymbol"]},
        {"target": {"id": "ENSG00000157764"}},
    )

    assert result.is_error
    assert "did you mean target.approvedSymbol" in result.content[0].text
    assert client.queries == 0


@pytest.mark.asyncio
async def test_a_path_that_names_nothing_is_rejected_before_any_request(monkeypatch):
    client, result = await _call(
        monkeypatch,
        "get_target_info",
        {"ensembl_id": "ENSG00000157764", "fields": ["..."]},
        {"target": {"id": "ENSG00000157764"}},
    )

    assert result.is_error
    assert "Empty fields path '...'" in result.content[0].text
    assert client.queries == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["get_target_info", "get_target_tractability"])
async def test_a_parent_and_its_child_return_the_whole_parent(monkeypatch, tool):
    """Both for a tool with its own `fields` argument and for one given it by the server."""
    response = {"target": {"id": "ENSG00000157764", "approvedSymbol": "BRAF"}}

    _client, result = await _call(
        monkeypatch,
        tool,
        {"ensembl_id": "ENSG00000157764", "fields": ["target", "target.id"]},
        response,
    )

    assert result.structured_content == response


@pytest.mark.asyncio
async def test_a_valid_path_is_accepted_when_the_result_is_null_or_empty(monkeypatch):
    """A path is judged by the response shape, so a missing entity is not a bad path."""
    _client, result = await _call(
        monkeypatch,
        "get_target_known_drugs",
        {"ensembl_id": "ENSG00000000000", "fields": ["target.knownDrugs.rows.drug.blackBoxWarning"]},
        {"target": None},
    )
    assert not result.is_error
    assert result.structured_content == {"target": None}

    _client, result = await _call(
        monkeypatch,
        "get_target_known_drugs",
        {"ensembl_id": "ENSG00000157764", "fields": ["target.knownDrugs.rows.phase"]},
        {"target": {"drugAndClinicalCandidates": {"count": 0, "rows": []}}},
    )
    assert not result.is_error
    assert result.structured_content == {"target": {"knownDrugs": {"rows": []}}}


if __name__ == "__main__":
    OUTPUT.write_text(_render(asyncio.run(_generate())))
