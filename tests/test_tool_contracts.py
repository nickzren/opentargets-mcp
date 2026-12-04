"""Live contracts every data tool keeps, checked tool by tool.

A test that only finds a key in the response passes on empty or truncated
data. These check what an agent relies on instead:

* every key a tool returns is a valid `fields` path for it;
* a paged tool returns the page asked for, distinct pages and a stable total;
* an unknown entity is answered with null, not an error;
* a default response is populated: no root is empty, and an entity keeps its ID.

The size of each default response is recorded per data release. A live size far
from the recorded one is reported as a warning, not a failure: upstream adds and
drops data, and size budgets are enforced on fixed fixtures. Refresh the recorded
sizes after an Open Targets data release with
`uv run python -m tests.test_tool_contracts`; the diff shows which tools grew.
"""

import asyncio
import inspect
import json
import pathlib
import warnings

import pytest

from opentargets_mcp.exceptions import ValidationError
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools import StudyApi
from opentargets_mcp.utils import field_paths

from .test_field_paths import _key_paths, _tools

SIZES = pathlib.Path(__file__).parent / "fixtures" / "response_sizes.json"
TOOLS = dict(_tools())

BRAF, MELANOMA, VEMURAFENIB = "ENSG00000157764", "MONDO_0005105", "CHEMBL1229517"
VARIANT, STUDY = "1_154453788_C_T", "GCST90002357"
ARGUMENTS = {
    "ensembl_id": BRAF,
    "efo_id": MELANOMA,
    "chembl_id": VEMURAFENIB,
    "variant_id": VARIANT,
    "study_id": STUDY,
    "entity_id": BRAF,
    "disease_ids": [MELANOMA],
    "ensembl_ids": [BRAF, "ENSG00000146648"],
    "efo_ids": [MELANOMA, "MONDO_0004979"],
    "chembl_ids": [VEMURAFENIB, "CHEMBL25"],
    "query_terms": ["BRAF", "melanoma"],
    "query_string": "BRAF",
}
# Arguments a tool needs beyond its required ones to give a meaningful answer.
EXTRA = {"get_credible_sets": {"variant_ids": [VARIANT]}}
# This tool pages only in compact form; its default response is the full one.
PAGING_EXTRA = {"get_target_pathways_and_go_terms": {"compact": True}}
UNKNOWN = {
    "ensembl_id": "ENSG00000000000",
    "efo_id": "MONDO_9999999",
    "chembl_id": "CHEMBL999999999",
    "variant_id": "1_1_A_T",
    "study_id": "GCST99999999",
    "credible_set_id": "0" * 32,
    "entity_id": "ENSG00000000000",
}
_credible_set_id = None


async def _arguments(client, name):
    global _credible_set_id
    kwargs = dict(EXTRA.get(name, {}))
    for parameter in list(inspect.signature(TOOLS[name]).parameters.values())[1:]:
        if parameter.default is not inspect.Parameter.empty or parameter.name in kwargs:
            continue
        if parameter.name == "credible_set_id":
            if _credible_set_id is None:
                sets = await StudyApi().get_study_credible_sets(client, STUDY, page_size=1)
                _credible_set_id = sets["study"]["credibleSets"]["rows"][0]["credibleSetId"]
            kwargs[parameter.name] = _credible_set_id
        else:
            kwargs[parameter.name] = ARGUMENTS[parameter.name]
    return kwargs


def _first_page(value):
    """Return the shallowest `{count, rows}` or `{total, hits}` object in a response."""
    queue = [value]
    while queue:
        item = queue.pop(0)
        if isinstance(item, dict):
            for total, rows in (("count", "rows"), ("total", "hits")):
                if isinstance(item.get(rows), list) and total in item:
                    return item[total], item[rows]
            queue.extend(item.values())
        elif isinstance(item, list):
            queue.extend(item)
    return None


def _usual_size(recorded):
    """Room for a release to add or drop data, not for a response to change character."""
    return recorded // 4, max(2 * recorded, recorded + 20_000)


# The fields that identify an entity; credible sets have no `id`.
IDENTITY = ("id", "credibleSetId")


def _has_value(value):
    """True when a response subtree holds at least one value, however deep."""
    if isinstance(value, dict):
        return any(_has_value(item) for item in value.values())
    if isinstance(value, list):
        return any(_has_value(item) for item in value)
    return value is not None


def _check_populated(name, result):
    """Fail when a response for a well-known entity has lost its content.

    An empty nested list is a legitimate answer; an entity without its ID, or a
    root with no value anywhere below it, is not.
    """
    assert result, f"{name} returned nothing for a well-known entity"
    for root, value in result.items():
        assert _has_value(value), f"{name} returned an empty `{root}` for a well-known entity"
        rows = value if isinstance(value, list) else [value]
        for key in IDENTITY:
            if f"{root}.{key}" in field_paths()[name]:
                assert all(isinstance(row, dict) and row.get(key) for row in rows), (
                    f"{name} returned `{root}` without its {key}"
                )


@pytest.mark.parametrize(
    "name, result",
    [
        ("get_target_tractability", {}),
        ("get_target_tractability", {"target": None}),
        ("get_target_tractability", {"target": {}}),
        ("get_target_tractability", {"target": {"tractability": []}}),
        ("get_target_tractability", {"target": {"id": None, "approvedSymbol": "BRAF"}}),
        ("get_target_known_drugs", {"target": {"knownDrugs": None}}),
        ("get_target_known_drugs", {"target": {"knownDrugs": {"rows": []}}}),
        ("get_targets_batch", {"targets": []}),
        ("get_targets_batch", {"targets": [{"id": "ENSG00000157764"}, {"approvedSymbol": "EGFR"}]}),
        ("get_targets_batch", {"targets": [{"id": "ENSG00000157764"}, None]}),
        ("get_credible_set_by_id", {"credibleSet": {"studyId": "GCST90002357"}}),
        ("get_credible_set_colocalisation", {"credibleSet": {"credibleSetId": None, "studyId": "x"}}),
    ],
)
def test_a_response_that_lost_its_content_is_not_populated(name, result):
    with pytest.raises(AssertionError):
        _check_populated(name, result)


@pytest.mark.parametrize(
    "name, result",
    [
        # Empty nested lists are legitimate answers.
        ("get_target_tractability", {"target": {"id": "ENSG00000157764", "tractability": []}}),
        ("get_target_known_drugs", {"target": {"knownDrugs": {"count": 0, "rows": []}}}),
        ("get_targets_batch", {"targets": [{"id": "ENSG00000157764", "synonyms": []}]}),
        ("get_credible_set_by_id", {"credibleSet": {"credibleSetId": "0" * 32, "locus": {"count": 0, "rows": []}}}),
    ],
)
def test_an_entity_with_empty_nested_lists_is_populated(name, result):
    _check_populated(name, result)


def test_every_tool_has_a_recorded_size():
    assert set(json.loads(SIZES.read_text())["sizes"]) == set(TOOLS)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", sorted(TOOLS))
async def test_live_default_response_is_populated_with_known_keys(client: OpenTargetsClient, name):
    result = await TOOLS[name](client, **await _arguments(client, name))

    _check_populated(name, result)
    unknown = sorted(set(_key_paths(result)) - field_paths()[name])
    assert not unknown, f"{name} returned keys that `fields` would reject: {unknown[:5]}"

    recorded = json.loads(SIZES.read_text())
    smallest, largest = _usual_size(recorded["sizes"][name])
    size = len(json.dumps(result))
    if not smallest <= size <= largest:
        warnings.warn(
            f"{name} returned {size:,} bytes; {recorded['sizes'][name]:,} were recorded for "
            f"Open Targets {recorded['release']}. Refresh tests/fixtures/response_sizes.json."
        )


PAGED = sorted(
    name for name, tool in TOOLS.items() if "page_size" in inspect.signature(tool).parameters
)


@pytest.mark.asyncio
@pytest.mark.parametrize("name", PAGED)
async def test_live_paging_returns_the_page_asked_for(client: OpenTargetsClient, name):
    kwargs = {**await _arguments(client, name), **PAGING_EXTRA.get(name, {})}
    pages = [
        _first_page(await TOOLS[name](client, **kwargs, page_index=index, page_size=2))
        for index in (0, 1)
    ]
    assert all(page is not None for page in pages), f"{name} returned no paged object"
    (total, first), (second_total, second) = pages

    assert total == second_total, "the total must not depend on the page"
    assert len(first) <= 2 and len(second) <= 2
    assert len(first) == min(total, 2)
    if total >= 4:
        assert len(second) == 2
        assert first != second, "page 1 repeats page 0"


SINGLE_ENTITY = sorted(
    name
    for name, tool in TOOLS.items()
    if [
        parameter.name
        for parameter in list(inspect.signature(tool).parameters.values())[1:]
        if parameter.default is inspect.Parameter.empty
    ]
    in [[key] for key in UNKNOWN]
)
# Rejected on purpose: the workflow cannot rank drugs for a disease that does not exist.
RAISES_FOR_UNKNOWN = {"get_drug_repurposing_candidates"}


@pytest.mark.asyncio
@pytest.mark.parametrize("name", SINGLE_ENTITY)
async def test_live_unknown_entity_is_null_not_an_error(client: OpenTargetsClient, name):
    (parameter,) = (
        p.name
        for p in list(inspect.signature(TOOLS[name]).parameters.values())[1:]
        if p.default is inspect.Parameter.empty
    )
    call = TOOLS[name](client, **{parameter: UNKNOWN[parameter]})

    if name in RAISES_FOR_UNKNOWN:
        with pytest.raises(ValidationError):
            await call
        return
    result = await call
    assert list(result.values()) == [None], f"{name} answered an unknown ID with {str(result)[:120]}"


async def _measure():
    client = OpenTargetsClient()
    try:
        meta = (
            await client._query("query { meta { dataVersion { year month } } }")
        )["meta"]["dataVersion"]
        sizes = {}
        for name in sorted(TOOLS):
            result = await TOOLS[name](client, **await _arguments(client, name))
            sizes[name] = len(json.dumps(result))
    finally:
        await client.close()
    return {"release": f"{meta['year']}.{meta['month']}", "sizes": sizes}


if __name__ == "__main__":
    SIZES.write_text(json.dumps(asyncio.run(_measure()), indent=2) + "\n")
