"""Contract tests for the opt-in `compact` responses.

Three tools return more than an agent can read for a well-studied entity:
target known drugs (each row lists every disease), the drug profile (hundreds
of indications) and pathways with GO terms (hundreds of annotations). With
`compact=True` they return totals with a count or one page in place of each
long list. The default response is unchanged.
"""

import json

import pytest

from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.drug import DrugApi
from opentargets_mcp.tools.target import TargetApi

from .conftest import TEST_TARGET_ID_EGFR

PEMBROLIZUMAB = "CHEMBL3137343"


class _Client:
    def __init__(self, response):
        self.response = response
        self.variables = None

    async def _query(self, _query, variables=None):
        self.variables = variables
        return json.loads(json.dumps(self.response))


def _known_drug_row(n, diseases):
    return {
        "id": f"row{n}",
        "maxClinicalStage": "PHASE_3",
        "drug": {
            "id": f"CHEMBL{n}",
            "name": f"DRUG {n}",
            "drugType": "Small molecule",
            "maximumClinicalStage": "APPROVAL",
            "drugWarnings": {"count": 0, "rows": []},
        },
        "diseases": [
            {"diseaseFromSource": f"Disease {d}", "disease": {"id": f"MONDO_{d:07d}", "name": f"disease {d}"}}
            for d in range(diseases)
        ],
        "clinicalReports": [{"trialOverallStatus": "COMPLETED"}],
    }


def _known_drugs(rows, count=99):
    return {"target": {"drugAndClinicalCandidates": {"count": count, "rows": rows}}}


def _go(aspect, term_id, evidence="IDA"):
    return {
        "aspect": aspect,
        "geneProduct": "P00533",
        "evidence": evidence,
        "source": "PMID:1",
        "term": {"id": term_id, "name": f"name of {term_id}"},
    }


def _annotations(pathways, annotations):
    return {
        "target": {
            "id": TEST_TARGET_ID_EGFR,
            "approvedSymbol": "EGFR",
            "pathways": pathways,
            "geneOntology": annotations,
        }
    }


# ---------------------------------------------------------------------------
# Target known drugs
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_known_drugs_default_is_unchanged():
    client = _Client(_known_drugs([_known_drug_row(1, diseases=3)]))

    result = await TargetApi().get_target_known_drugs(client, TEST_TARGET_ID_EGFR)

    assert client.variables["full"] is True
    row = result["target"]["knownDrugs"]["rows"][0]
    assert len(row["diseases"]) == 3
    assert row["disease"] == {"id": "MONDO_0000000", "name": "disease 0"}
    assert "diseaseCount" not in row


@pytest.mark.asyncio
async def test_known_drugs_compact_counts_diseases_instead_of_listing_them():
    client = _Client(_known_drugs([_known_drug_row(1, diseases=124), _known_drug_row(2, diseases=0)]))

    result = await TargetApi().get_target_known_drugs(client, TEST_TARGET_ID_EGFR, compact=True)

    assert client.variables["full"] is False
    known = result["target"]["knownDrugs"]
    assert known["count"] == 99
    first, second = known["rows"]
    assert (first["diseaseCount"], second["diseaseCount"]) == (124, 0)
    assert "diseases" not in first and "disease" not in first
    # The fields the count does not replace are still derived.
    assert (first["phase"], first["status"], first["clinicalReportCount"]) == (3, "COMPLETED", 1)
    assert first["drug"]["isApproved"] is True


@pytest.mark.asyncio
async def test_known_drugs_compact_page_stays_within_the_budget():
    """Ten rows the size of EGFR's: over 100 diseases each."""
    rows = [_known_drug_row(n, diseases=125) for n in range(10)]
    assert len(json.dumps(_known_drugs(rows))) > 100_000

    result = await TargetApi().get_target_known_drugs(
        _Client(_known_drugs(rows)), TEST_TARGET_ID_EGFR, compact=True
    )

    assert len(json.dumps(result)) < 10_000


# ---------------------------------------------------------------------------
# Drug profile
# ---------------------------------------------------------------------------


def _drug(indications, count):
    return {
        "drug": {
            "id": PEMBROLIZUMAB,
            "name": "PEMBROLIZUMAB",
            "maximumClinicalStage": "APPROVAL",
            "drugWarnings": {"count": 0, "rows": []},
            "mechanismsOfAction": {"rows": []},
            "indications": {
                "count": count,
                "rows": [
                    {
                        "disease": {
                            "id": f"MONDO_{n:07d}",
                            "name": f"a disease with a reasonably long name {n}",
                            "therapeuticAreas": [{"id": "MONDO_0045024", "name": "cancer or benign tumor"}],
                        },
                        "maxClinicalStage": "PHASE_2",
                        "clinicalReportCount": n,
                    }
                    for n in range(indications)
                ],
            },
        }
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("compact, size, full", [(False, 500, True), (True, 10, False)])
async def test_drug_info_asks_upstream_for_the_page_it_returns(compact, size, full):
    client = _Client(_drug(indications=10, count=236))

    result = await DrugApi().get_drug_info(client, PEMBROLIZUMAB, compact=compact)

    assert client.variables["indicationSize"] == size
    assert client.variables["full"] is full
    # The total survives, so ten rows are not mistaken for every indication.
    assert result["drug"]["indications"]["count"] == 236


@pytest.mark.asyncio
async def test_drug_info_compact_stays_within_the_budget():
    result = await DrugApi().get_drug_info(
        _Client(_drug(indications=10, count=236)), PEMBROLIZUMAB, compact=True
    )
    assert len(json.dumps(result)) < 10_000


# ---------------------------------------------------------------------------
# Pathways and GO terms
# ---------------------------------------------------------------------------

PATHWAYS = [
    {"pathway": f"Pathway {n}", "pathwayId": f"R-HSA-{n}", "topLevelTerm": "Signal Transduction"}
    for n in range(3)
]
ANNOTATIONS = [
    _go("P", "GO:1"),
    _go("F", "GO:2"),
    _go("P", "GO:1", evidence="IMP"),
    _go("C", "GO:3"),
    # The same term under another aspect is a different annotation target.
    _go("F", "GO:1"),
    {"aspect": "P", "geneProduct": "P00533", "evidence": "IEA", "source": "x", "term": None},
]


@pytest.mark.asyncio
async def test_go_terms_default_is_unchanged_and_ignores_paging():
    client = _Client(_annotations(PATHWAYS, ANNOTATIONS))

    result = await TargetApi().get_target_pathways_and_go_terms(
        client, TEST_TARGET_ID_EGFR, page_size=1
    )

    assert client.variables["full"] is True
    assert result["target"]["pathways"] == PATHWAYS
    assert result["target"]["geneOntology"] == ANNOTATIONS


@pytest.mark.asyncio
async def test_go_terms_compact_pages_unique_terms_and_keeps_both_totals():
    client = _Client(_annotations(PATHWAYS, ANNOTATIONS))

    result = await TargetApi().get_target_pathways_and_go_terms(
        client, TEST_TARGET_ID_EGFR, compact=True, page_size=2
    )

    assert client.variables["full"] is False
    target = result["target"]
    go = target["geneOntology"]
    # 6 annotations, 4 unique (aspect, term) pairs; the one without a term is not a term.
    assert (go["count"], go["annotationCount"]) == (4, 6)
    assert [(row["aspect"], row["term"]["id"]) for row in go["rows"]] == [("P", "GO:1"), ("F", "GO:2")]
    assert target["pathways"] == {"count": 3, "rows": PATHWAYS[:2]}


@pytest.mark.asyncio
async def test_go_terms_compact_pages_reach_every_term_once():
    seen = []
    for page_index in range(3):
        result = await TargetApi().get_target_pathways_and_go_terms(
            _Client(_annotations(PATHWAYS, ANNOTATIONS)),
            TEST_TARGET_ID_EGFR,
            compact=True,
            page_index=page_index,
            page_size=2,
        )
        seen += [(row["aspect"], row["term"]["id"]) for row in result["target"]["geneOntology"]["rows"]]

    assert seen == [("P", "GO:1"), ("F", "GO:2"), ("C", "GO:3"), ("F", "GO:1")]


@pytest.mark.asyncio
async def test_go_terms_compact_count_is_the_number_of_rows_paging_can_reach():
    """`count` follows the `{count, rows}` convention: one term annotated eleven times is one row."""
    annotations = [_go("P", "GO:1") for _ in range(11)]
    pages = [
        (
            await TargetApi().get_target_pathways_and_go_terms(
                _Client(_annotations(PATHWAYS, annotations)),
                TEST_TARGET_ID_EGFR,
                compact=True,
                page_index=page_index,
                page_size=1,
            )
        )["target"]["geneOntology"]
        for page_index in range(2)
    ]

    assert [(page["count"], page["annotationCount"]) for page in pages] == [(1, 11), (1, 11)]
    assert [len(page["rows"]) for page in pages] == [1, 0]


@pytest.mark.asyncio
async def test_go_terms_compact_keeps_an_unknown_target_null():
    result = await TargetApi().get_target_pathways_and_go_terms(
        _Client({"target": None}), "ENSG0", compact=True
    )
    assert result == {"target": None}


@pytest.mark.asyncio
async def test_go_terms_compact_default_page_stays_within_the_budget():
    """Sized like TP53: 827 annotations of 131 unique terms, 47 pathways."""
    annotations = [_go("P", f"GO:{n % 131:07d}") for n in range(827)]
    pathways = [
        {"pathway": f"A pathway with a fairly long descriptive name {n}", "pathwayId": f"R-HSA-{n}", "topLevelTerm": "Signal Transduction"}
        for n in range(47)
    ]
    full = _annotations(pathways, annotations)
    assert len(json.dumps(full)) > 100_000

    result = await TargetApi().get_target_pathways_and_go_terms(
        _Client(full), TEST_TARGET_ID_EGFR, compact=True
    )

    assert len(json.dumps(result)) < 10_000
    assert result["target"]["geneOntology"]["count"] == 131
    assert result["target"]["geneOntology"]["annotationCount"] == 827


# ---------------------------------------------------------------------------
# Live: the compact response agrees with the full one
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_live_known_drugs_compact_counts_match_the_full_rows(client: OpenTargetsClient):
    api = TargetApi()
    full = await api.get_target_known_drugs(client, TEST_TARGET_ID_EGFR, page_size=5)
    compact = await api.get_target_known_drugs(client, TEST_TARGET_ID_EGFR, page_size=5, compact=True)

    full_rows = full["target"]["knownDrugs"]["rows"]
    compact_rows = compact["target"]["knownDrugs"]["rows"]
    assert compact["target"]["knownDrugs"]["count"] == full["target"]["knownDrugs"]["count"]
    assert [row["id"] for row in compact_rows] == [row["id"] for row in full_rows]
    assert [row["diseaseCount"] for row in compact_rows] == [len(row["diseases"]) for row in full_rows]
    assert not any("diseases" in row for row in compact_rows)


@pytest.mark.asyncio
async def test_live_drug_info_compact_is_the_head_of_the_full_indications(client: OpenTargetsClient):
    api = DrugApi()
    full = (await api.get_drug_info(client, PEMBROLIZUMAB))["drug"]
    compact = (await api.get_drug_info(client, PEMBROLIZUMAB, compact=True))["drug"]

    assert compact["indications"]["count"] == full["indications"]["count"] > 10
    assert compact["indications"]["rows"] == full["indications"]["rows"][:10]
    assert "synonyms" in full and "synonyms" not in compact
    assert compact["mechanismsOfAction"] == full["mechanismsOfAction"]


@pytest.mark.asyncio
async def test_live_go_terms_compact_pages_cover_the_full_annotations(client: OpenTargetsClient):
    api = TargetApi()
    full = (await api.get_target_pathways_and_go_terms(client, TEST_TARGET_ID_EGFR))["target"]
    expected = {
        (annotation["aspect"], annotation["term"]["id"])
        for annotation in full["geneOntology"]
        if annotation.get("term")
    }

    seen, page_index = [], 0
    while True:
        target = (
            await api.get_target_pathways_and_go_terms(
                client, TEST_TARGET_ID_EGFR, compact=True, page_index=page_index, page_size=50
            )
        )["target"]
        rows = target["geneOntology"]["rows"]
        if not rows:
            break
        seen += [(row["aspect"], row["term"]["id"]) for row in rows]
        page_index += 1

    assert target["geneOntology"]["annotationCount"] == len(full["geneOntology"])
    assert target["geneOntology"]["count"] == len(expected) == len(seen)
    assert set(seen) == expected
    assert target["pathways"]["count"] == len(full["pathways"])
