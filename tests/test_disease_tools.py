# tests/test_disease_tools.py
import pytest
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.disease import DiseaseApi
from .conftest import TEST_DISEASE_ID_ASTHMA, TEST_DISEASE_ID_MELANOMA

@pytest.mark.asyncio
class TestDiseaseTools:
    """Tests for tools related to Diseases."""
    disease_api = DiseaseApi()

    async def test_get_disease_info(self, client: OpenTargetsClient):
        result = await self.disease_api.get_disease_info(client, TEST_DISEASE_ID_ASTHMA)
        assert result is not None
        assert "disease" in result
        assert result["disease"] is not None
        assert result["disease"]["id"] == TEST_DISEASE_ID_ASTHMA

    async def test_get_disease_known_drugs(self, client: OpenTargetsClient):
        first = await self.disease_api.get_disease_known_drugs(client, TEST_DISEASE_ID_MELANOMA, page_size=3)
        second = await self.disease_api.get_disease_known_drugs(
            client, TEST_DISEASE_ID_MELANOMA, page_index=1, page_size=3
        )
        known = first["disease"]["knownDrugs"]
        assert known["count"] > 3, "melanoma has more known drugs than one page"
        assert len(known["rows"]) == 3
        first_ids = {row["id"] for row in known["rows"]}
        second_ids = {row["id"] for row in second["disease"]["knownDrugs"]["rows"]}
        assert len(second_ids) == 3 and not first_ids & second_ids
