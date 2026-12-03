# tests/test_evidence_tools.py
import pytest
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.evidence import EvidenceApi
from .conftest import TEST_TARGET_ID_BRAF, TEST_DISEASE_ID_MELANOMA

@pytest.mark.asyncio
class TestEvidenceTools:
    """Tests for tools related to Evidence."""
    evidence_api = EvidenceApi()

    async def test_get_target_disease_evidence(self, client: OpenTargetsClient):
        result = await self.evidence_api.get_target_disease_evidence(
            client,
            TEST_TARGET_ID_BRAF,
            TEST_DISEASE_ID_MELANOMA,
            datasource_ids=["cancer_gene_census"],
            page_size=50,
        )
        evidences = result["target"]["evidences"]
        assert evidences["count"] == len(evidences["rows"]) > 1
        assert {row["datasourceId"] for row in evidences["rows"]} == {"cancer_gene_census"}
        annotated_on = {row["disease"]["id"] for row in evidences["rows"]}
        assert annotated_on - {TEST_DISEASE_ID_MELANOMA}, "evidence includes descendant diseases"

    async def test_get_target_disease_evidence_pages(self, client: OpenTargetsClient):
        pages = [
            await self.evidence_api.get_target_disease_evidence(
                client, TEST_TARGET_ID_BRAF, TEST_DISEASE_ID_MELANOMA, page_index=index, page_size=3
            )
            for index in (0, 1)
        ]
        ids = [{row["id"] for row in page["target"]["evidences"]["rows"]} for page in pages]
        assert len(ids[0]) == len(ids[1]) == 3 and not ids[0] & ids[1]
        assert pages[0]["target"]["evidences"]["count"] > 6

    async def test_get_target_disease_biomarkers(self, client: OpenTargetsClient):
        direct = await self.evidence_api.get_target_disease_biomarkers(
            client, TEST_TARGET_ID_BRAF, TEST_DISEASE_ID_MELANOMA, page_size=1
        )
        indirect = await self.evidence_api.get_target_disease_biomarkers(
            client, TEST_TARGET_ID_BRAF, TEST_DISEASE_ID_MELANOMA, page_size=1, enable_indirect=True
        )
        direct_count = direct["target"]["evidences"]["count"]
        indirect_evidences = indirect["target"]["evidences"]
        # BRAF biomarkers are annotated on melanoma subtypes, not on melanoma itself.
        assert indirect_evidences["count"] > direct_count
        assert indirect_evidences["rows"][0]["biomarkerName"]
