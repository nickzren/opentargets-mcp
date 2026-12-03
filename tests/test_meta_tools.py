# tests/test_meta_tools.py
import pytest
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.meta import MetaApi
from .conftest import (
    TEST_DISEASE_ID_ASTHMA,
    TEST_DISEASE_ID_MELANOMA,
    TEST_DRUG_ID_OSIMERTINIB,
    TEST_DRUG_ID_VEMURAFENIB,
    TEST_TARGET_ID_BRAF,
    TEST_TARGET_ID_EGFR,
)

@pytest.mark.asyncio
class TestMetaTools:
    """Tests for metadata and utility tools."""
    meta_api = MetaApi()

    async def test_get_api_metadata(self, client: OpenTargetsClient):
        result = await self.meta_api.get_api_metadata(client)
        assert result is not None
        assert "meta" in result
        meta = result["meta"]
        assert meta["name"]
        assert set(meta["apiVersion"]) == {"year", "month", "revision"}
        data = meta["dataVersion"]
        # 26.12 is the first release served by the API these tools are written for.
        assert (int(data["year"]), int(data["month"])) >= (26, 12)

    async def test_get_association_datasources(self, client: OpenTargetsClient):
        result = await self.meta_api.get_association_datasources(client)
        assert result is not None
        assert "associationDatasources" in result
        if result.get("associationDatasources"):
            assert isinstance(result["associationDatasources"], list)
            if result["associationDatasources"]:
                assert "datasource" in result["associationDatasources"][0]
                assert "datatype" in result["associationDatasources"][0]

    async def test_get_interaction_resources(self, client: OpenTargetsClient):
        result = await self.meta_api.get_interaction_resources(client)
        assert result is not None
        assert "interactionResources" in result

    async def test_map_ids(self, client: OpenTargetsClient):
        query_terms = ["BRAF", "melanoma", "vemurafenib"]
        result = await self.meta_api.map_ids(client, query_terms)
        assert result is not None
        assert "mapIds" in result
        if result.get("mapIds"):
            assert "mappings" in result["mapIds"]
            assert "total" in result["mapIds"]

    async def test_map_ids_variant(self, client: OpenTargetsClient):
        query_terms = ["rs699"]
        result = await self.meta_api.map_ids(client, query_terms, entity_names=["variant"])
        assert result is not None
        assert "mapIds" in result
        if result.get("mapIds", {}).get("mappings"):
            hits = result["mapIds"]["mappings"][0].get("hits", [])
            if hits:
                assert hits[0].get("entity") == "variant"

    async def test_map_ids_study(self, client: OpenTargetsClient):
        query_terms = ["asthma"]
        result = await self.meta_api.map_ids(client, query_terms, entity_names=["study"])
        assert result is not None
        assert "mapIds" in result
        if result.get("mapIds", {}).get("mappings"):
            hits = result["mapIds"]["mappings"][0].get("hits", [])
            if hits:
                assert hits[0].get("entity") == "study"

    async def test_get_targets_batch(self, client: OpenTargetsClient):
        result = await self.meta_api.get_targets_batch(client, [TEST_TARGET_ID_BRAF, TEST_TARGET_ID_EGFR])
        assert result is not None
        assert "targets" in result
        returned_ids = {t["id"] for t in result["targets"] if isinstance(t, dict)}
        assert returned_ids == {TEST_TARGET_ID_BRAF, TEST_TARGET_ID_EGFR}

    async def test_get_diseases_batch(self, client: OpenTargetsClient):
        result = await self.meta_api.get_diseases_batch(client, [TEST_DISEASE_ID_ASTHMA, TEST_DISEASE_ID_MELANOMA])
        assert result is not None
        assert "diseases" in result
        returned_ids = {d["id"] for d in result["diseases"] if isinstance(d, dict)}
        assert returned_ids == {TEST_DISEASE_ID_ASTHMA, TEST_DISEASE_ID_MELANOMA}

    async def test_get_drugs_batch(self, client: OpenTargetsClient):
        result = await self.meta_api.get_drugs_batch(client, [TEST_DRUG_ID_VEMURAFENIB, TEST_DRUG_ID_OSIMERTINIB])
        assert result is not None
        assert "drugs" in result
        returned_ids = {drug["id"] for drug in result["drugs"] if isinstance(drug, dict)}
        assert returned_ids == {TEST_DRUG_ID_VEMURAFENIB, TEST_DRUG_ID_OSIMERTINIB}

    async def test_batch_returns_more_than_one_default_page(self, client: OpenTargetsClient):
        """Upstream pages at 10 by default; a batch must return every requested ID."""
        from opentargets_mcp.tools.disease import DiseaseApi

        associated = await DiseaseApi().get_disease_associated_targets(
            client, TEST_DISEASE_ID_ASTHMA, page_size=15
        )
        ids = [row["target"]["id"] for row in associated["disease"]["associatedTargets"]["rows"]]
        result = await self.meta_api.get_targets_batch(client, ids)
        assert {target["id"] for target in result["targets"]} == set(ids)
        assert len(ids) == 15


class _PageClient:
    def __init__(self, root):
        self.root = root
        self.variables = {}

    async def _query(self, _query, variables=None):
        self.variables = variables or {}
        return {self.root: {"rows": [{"id": "A"}, {"id": "B"}]}}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "tool, root",
    [
        (MetaApi().get_targets_batch, "targets"),
        (MetaApi().get_diseases_batch, "diseases"),
        (MetaApi().get_drugs_batch, "drugs"),
    ],
)
async def test_batch_tools_size_the_page_to_the_ids_and_return_a_list(tool, root):
    client = _PageClient(root)
    result = await tool(client, [f"ID{n}" for n in range(37)])
    assert client.variables["size"] == 37
    assert [row["id"] for row in result[root]] == ["A", "B"]
