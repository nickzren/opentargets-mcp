"""Contract tests for clinical-candidate warning flags and pagination.

Two defects motivated these:
  * `drugWarnings` was not selected by several queries, so the derived
    `blackBoxWarning` / `hasBeenWithdrawn` flags were emitted as `False` for
    drugs that genuinely carry warnings (e.g. panitumumab).
  * `promote_clinical_candidates` overwrote the upstream total with the page
    length and always sliced from the start, so callers could not tell a page
    from a complete answer.

Since Open Targets 26.12 upstream pages both lists: `drugWarnings` arrives as
`{count, rows}`, and clinical candidates are ordered and paged by the API.
"""

import pytest
from fastmcp import Client

import opentargets_mcp.server as server_module
from opentargets_mcp.tools.disease import DiseaseApi
from opentargets_mcp.tools.target import TargetApi
from opentargets_mcp.utils import add_legacy_drug_fields, promote_clinical_candidates

from .conftest import REPO_ROOT

BOXED = {"warningType": "Black Box Warning", "toxicityClass": "dermatological toxicity"}
WITHDRAWN = {"warningType": "Withdrawn", "toxicityClass": "cardiotoxicity"}


def _warnings(*rows, count=None):
    return {"count": len(rows) if count is None else count, "rows": list(rows)}


# ---------------------------------------------------------------------------
# Warning flags: explicit expected values, not just cross-tool agreement
# ---------------------------------------------------------------------------


def test_boxed_warning_sets_only_black_box_flag():
    drug = add_legacy_drug_fields({"id": "CHEMBL1", "drugWarnings": _warnings(BOXED)})
    assert drug["blackBoxWarning"] is True
    assert drug["hasBeenWithdrawn"] is False


def test_withdrawal_sets_only_withdrawn_flag():
    drug = add_legacy_drug_fields({"id": "CHEMBL1", "drugWarnings": _warnings(WITHDRAWN)})
    assert drug["hasBeenWithdrawn"] is True
    assert drug["blackBoxWarning"] is False


def test_both_warning_kinds_set_both_flags():
    drug = add_legacy_drug_fields(
        {"id": "CHEMBL1", "drugWarnings": _warnings(BOXED, WITHDRAWN)}
    )
    assert drug["blackBoxWarning"] is True
    assert drug["hasBeenWithdrawn"] is True


def test_empty_warning_page_sets_both_flags_false():
    """A complete, empty page is real evidence of no warnings."""
    drug = add_legacy_drug_fields({"id": "CHEMBL1", "drugWarnings": _warnings()})
    assert drug["blackBoxWarning"] is False
    assert drug["hasBeenWithdrawn"] is False


def test_partial_warning_page_can_confirm_but_not_rule_out():
    """Rows beyond the fetched page could hold the warning that is missing here."""
    drug = add_legacy_drug_fields(
        {"id": "CHEMBL1", "drugWarnings": _warnings(BOXED, count=30)}
    )
    assert drug["blackBoxWarning"] is True
    assert "hasBeenWithdrawn" not in drug


def test_phase_4_alone_is_not_approval():
    """Upstream reports approval as its own stage; a Phase 4 trial does not imply it."""
    assert add_legacy_drug_fields({"maximumClinicalStage": "PHASE_4"})["isApproved"] is False
    assert add_legacy_drug_fields({"maximumClinicalStage": "APPROVAL"})["isApproved"] is True


def test_absent_warnings_leave_flags_unknown():
    """Never fetched is not the same as none exist."""
    drug = add_legacy_drug_fields({"id": "CHEMBL1"})
    assert "blackBoxWarning" not in drug
    assert "hasBeenWithdrawn" not in drug


def test_null_warnings_leave_flags_unknown():
    drug = add_legacy_drug_fields({"id": "CHEMBL1", "drugWarnings": None})
    assert "blackBoxWarning" not in drug
    assert "hasBeenWithdrawn" not in drug


# ---------------------------------------------------------------------------
# Every query feeding the helper must select the warnings
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "module_path, query_name",
    [
        ("src/opentargets_mcp/tools/target/associations.py", "TargetKnownDrugs"),
        ("src/opentargets_mcp/tools/disease.py", "DiseaseKnownDrugs"),
        ("src/opentargets_mcp/tools/drug/associations.py", "DrugSimilarEntities"),
    ],
)
def test_query_selects_drug_warnings(module_path, query_name):
    source = (REPO_ROOT / module_path).read_text()
    assert f"query {query_name}" in source, f"{query_name} not found in {module_path}"
    body = source.split(f"query {query_name}", 1)[1].split('"""', 1)[0]
    assert "drugWarnings" in body, (
        f"{query_name} feeds add_legacy_drug_fields but does not select drugWarnings"
    )


# ---------------------------------------------------------------------------
# Pagination: upstream orders and pages; the total and the order are kept
# ---------------------------------------------------------------------------


def _candidates(row_ids, count):
    return {
        "drugAndClinicalCandidates": {
            "count": count,
            "rows": [
                {"id": row_id, "maxClinicalStage": "WITHDRAWAL", "drug": {"id": f"CHEMBL_{row_id}"}}
                for row_id in row_ids
            ],
        }
    }


def test_promote_preserves_upstream_total_and_order():
    parent = _candidates(["c", "a", "b"], count=82)
    promote_clinical_candidates(parent)
    assert parent["knownDrugs"]["count"] == 82
    assert [row["id"] for row in parent["knownDrugs"]["rows"]] == ["c", "a", "b"]
    assert "drugAndClinicalCandidates" not in parent


def test_withdrawal_keeps_legacy_phase_zero():
    parent = _candidates(["a"], count=1)
    promote_clinical_candidates(parent)
    assert parent["knownDrugs"]["rows"][0]["phase"] == 0


class _RecordingClient:
    def __init__(self, entity_key):
        self.entity_key = entity_key
        self.variables = {}

    async def _query(self, _query, variables=None):
        self.variables = variables or {}
        return {self.entity_key: _candidates(["d", "e", "f"], count=82)}


@pytest.mark.asyncio
async def test_target_known_drugs_asks_upstream_for_the_page():
    client = _RecordingClient("target")
    result = await TargetApi().get_target_known_drugs(
        client, "ENSG00000146648", page_index=1, page_size=3
    )
    assert client.variables["pageIndex"] == 1
    assert client.variables["pageSize"] == 3
    assert result["target"]["knownDrugs"]["count"] == 82
    assert [row["id"] for row in result["target"]["knownDrugs"]["rows"]] == ["d", "e", "f"]


@pytest.mark.asyncio
async def test_disease_known_drugs_asks_upstream_for_the_page():
    client = _RecordingClient("disease")
    result = await DiseaseApi().get_disease_known_drugs(
        client, "MONDO_0004979", page_index=2, page_size=3
    )
    assert client.variables["pageIndex"] == 2
    assert client.variables["pageSize"] == 3
    assert result["disease"]["knownDrugs"]["count"] == 82


# ---------------------------------------------------------------------------
# Removed disease controls must be rejected, not ignored
# ---------------------------------------------------------------------------


class _UnusedClient:
    async def _query(self, _query, variables=None):  # pragma: no cover - must not run
        raise AssertionError("query should not be issued for a rejected argument")


@pytest.mark.asyncio
async def test_rejected_control_reaches_mcp_client_with_useful_text(monkeypatch):
    monkeypatch.setattr(server_module, "get_client", lambda: _UnusedClient())

    async with Client(server_module.mcp) as mcp_client:
        result = await mcp_client.call_tool(
            "get_disease_known_drugs",
            {"efo_id": "MONDO_0004979", "free_text_query": "kinase"},
            raise_on_error=False,
        )

    assert result.is_error
    text = " ".join(
        block.text for block in result.content if getattr(block, "text", None)
    )
    assert "free_text_query" in text
