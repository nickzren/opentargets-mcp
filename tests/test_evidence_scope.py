"""Offline contract tests for evidence scope.

Since Open Targets 26.12 the generic `evidences` query always includes rows
annotated on descendant diseases and no longer takes `enableIndirect`; only
the per-datasource `evidenceViews` do. So the general tool is indirect, and
the biomarker tool reads the Cancer Biomarkers view, where direct-only is
still the default. Both re-key the result to the `target` envelope.
"""

import pytest

from opentargets_mcp.tools.evidence import EvidenceApi

BRAF = "ENSG00000157764"
MELANOMA = "MONDO_0005105"


class _RecordingClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def _query(self, query, variables=None):
        self.calls.append((query, variables or {}))
        return self.response


def _biomarker_views(rows, count):
    return {
        "disease": {"evidenceViews": {"cancerBiomarkers": {"count": count, "rows": rows}}}
    }


@pytest.mark.asyncio
async def test_evidence_is_indirect_and_keeps_target_envelope():
    row = {"id": "ev1", "datasourceId": "eva", "disease": {"id": "MONDO_0005012"}}
    client = _RecordingClient(
        {"disease": {"evidences": {"count": 19128, "rows": [row]}}}
    )

    result = await EvidenceApi().get_target_disease_evidence(
        client, BRAF, MELANOMA, page_index=2, page_size=5
    )

    query, variables = client.calls[0]
    assert "disease(efoId: $efoId)" in query
    assert "enableIndirect" not in query
    assert variables["pageIndex"] == 2
    assert variables["pageSize"] == 5
    assert result == {"target": {"evidences": {"count": 19128, "rows": [row]}}}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "datasource_ids, sent", [(None, []), (["eva", "crispr"], ["eva", "crispr"])]
)
async def test_evidence_always_sends_a_datasource_list(datasource_ids, sent):
    """Upstream rejects a null `datasourceIds`; an empty list means every source."""
    client = _RecordingClient({"disease": {"evidences": {"count": 0, "rows": []}}})
    await EvidenceApi().get_target_disease_evidence(
        client, BRAF, MELANOMA, datasource_ids=datasource_ids
    )
    assert client.calls[0][1]["datasourceIds"] == sent


@pytest.mark.asyncio
@pytest.mark.parametrize("kwargs, sent", [({}, False), ({"enable_indirect": True}, True)])
async def test_biomarkers_default_to_direct_and_send_the_scope(kwargs, sent):
    row = {"id": "ev1", "biomarkerName": "BRAF V600E", "diseaseId": MELANOMA}
    client = _RecordingClient(_biomarker_views([row], count=29))

    result = await EvidenceApi().get_target_disease_biomarkers(
        client, BRAF, MELANOMA, **kwargs
    )

    query, variables = client.calls[0]
    assert "evidenceViews(ensemblIds: [$ensemblId], enableIndirect: $enableIndirect)" in query
    assert variables["enableIndirect"] is sent
    assert result == {"target": {"evidences": {"count": 29, "rows": [row]}}}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method", ["get_target_disease_evidence", "get_target_disease_biomarkers"]
)
async def test_evidence_tools_return_null_target_for_unknown_disease(method):
    result = await getattr(EvidenceApi(), method)(
        _RecordingClient({"disease": None}), BRAF, "MONDO_9999999"
    )
    assert result == {"target": None}
