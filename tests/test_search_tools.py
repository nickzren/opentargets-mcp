# tests/test_search_tools.py
import pytest
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.search import SearchApi
from .conftest import (
    TEST_DISEASE_ID_ASTHMA,
    TEST_DRUG_ID_VEMURAFENIB,
    TEST_TARGET_ID_BRAF,
    TEST_TARGET_ID_EGFR,
)

@pytest.mark.asyncio
class TestSearchTools:
    """Tests for general Search tools, including intelligent resolution and autocomplete features."""
    search_api = SearchApi()

    async def test_search_entities_target(self, client: OpenTargetsClient):
        result = await self.search_api.search_entities(client, "BRAF", entity_names=["target"], page_size=1)
        assert result is not None
        assert "search" in result
        hits = result["search"]["hits"]
        assert hits, "BRAF is a known-positive fixture; empty hits is a failure"
        assert hits[0]["entity"] == "target"
        assert hits[0]["id"] == TEST_TARGET_ID_BRAF

    async def test_search_entities_disease(self, client: OpenTargetsClient):
        result = await self.search_api.search_entities(client, "asthma", entity_names=["disease"], page_size=1)
        assert result is not None
        assert "search" in result
        hits = result["search"]["hits"]
        assert hits, "asthma is a known-positive fixture; empty hits is a failure"
        assert hits[0]["entity"] == "disease"
        assert hits[0]["id"] == TEST_DISEASE_ID_ASTHMA

    async def test_search_entities_drug(self, client: OpenTargetsClient):
        result = await self.search_api.search_entities(client, "vemurafenib", entity_names=["drug"], page_size=1)
        assert result is not None
        assert "search" in result
        hits = result["search"]["hits"]
        assert hits, "vemurafenib is a known-positive fixture; empty hits is a failure"
        assert hits[0]["entity"] == "drug"
        assert hits[0]["id"] == TEST_DRUG_ID_VEMURAFENIB

    async def test_search_entities_multiple(self, client: OpenTargetsClient):
        result = await self.search_api.search_entities(client, "cancer", entity_names=["target", "disease"], page_size=2)
        assert result is not None
        assert "search" in result
        hits = result["search"]["hits"]
        assert hits, "cancer is a known-positive fixture; empty hits is a failure"
        assert {hit["entity"] for hit in hits} <= {"target", "disease"}

    async def test_search_entity_resolver(self, client: OpenTargetsClient):
        """
        Tests that searching for a synonym ("ERBB1") correctly resolves to the
        canonical entity ("EGFR") and returns its data.
        """
        result = await self.search_api.search_entities(
            client,
            "ERBB1", # A known synonym for EGFR
            entity_names=["target"]
        )
        assert result is not None
        assert "search" in result
        hits = result.get("search", {}).get("hits", [])
        assert len(hits) > 0
        # Check that the resolver returned the canonical entity (EGFR)
        assert hits[0].get("object", {}).get("id") == TEST_TARGET_ID_EGFR
        assert hits[0].get("object", {}).get("approvedSymbol") == "EGFR"

    async def test_search_suggestions(self, client: OpenTargetsClient):
        if not self.search_api.fuzzy_process:
            pytest.skip("'thefuzz' library not installed, skipping suggestion test.")

        result = await self.search_api.search_suggestions(
            client,
            "vemur",
            entity_names=["drug"]
        )
        assert result is not None
        assert "suggestions" in result
        suggestions = result.get("suggestions", [])
        assert len(suggestions) > 0
        assert "vemurafenib" in suggestions[0].get("label", "").lower()
        assert suggestions[0].get("entity") == "drug"

    async def test_get_similar_targets(self, client: OpenTargetsClient):
        result = await self.search_api.get_similar_targets(client, TEST_TARGET_ID_BRAF, size=1)
        assert result is not None
        assert "target" in result
        if result.get("target"):
            assert "similarEntities" in result["target"]

    async def test_get_similar_targets_non_target_entities(self, client: OpenTargetsClient):
        result = await self.search_api.get_similar_targets(
            client, TEST_TARGET_ID_BRAF, size=3, entity_names=["disease", "drug"]
        )
        objects = [row["object"] for row in result["target"]["similarEntities"]["rows"]]
        assert objects, "BRAF has known similar diseases and drugs"
        assert all(obj["__typename"] in {"Disease", "Drug"} for obj in objects)
        assert all(obj.get("id") and obj.get("name") for obj in objects)

    async def test_search_entities_keeps_direct_results(self, client: OpenTargetsClient):
        """mapIds used to swap this page for a TORIPALIMAB-only search (total 1)."""
        result = await self.search_api.search_entities(client, "PD-1", page_size=5)
        assert result["search"]["total"] > 1
        assert "ENSG00000188389" in [hit["id"] for hit in result["search"]["hits"]]

    async def test_search_facets(self, client: OpenTargetsClient):
        result = await self.search_api.search_facets(client, query_string="cancer", page_size=1)
        assert result is not None
        assert "facets" in result
        if result.get("facets"):
            assert "categories" in result["facets"]
            assert "hits" in result["facets"]

    async def test_search_entities_variant(self, client: OpenTargetsClient):
        result = await self.search_api.search_entities(client, "rs699", entity_names=["variant"], page_size=1)
        assert result is not None
        assert "search" in result
        if result.get("search") and result["search"].get("hits"):
            assert result["search"]["hits"][0]["entity"] == "variant"
            obj = result["search"]["hits"][0].get("object", {})
            assert "chromosome" in obj or "position" in obj

    async def test_search_entities_study(self, client: OpenTargetsClient):
        result = await self.search_api.search_entities(client, "asthma", entity_names=["study"], page_size=1)
        assert result is not None
        assert "search" in result
        if result.get("search") and result["search"].get("hits"):
            assert result["search"]["hits"][0]["entity"] == "study"
            obj = result["search"]["hits"][0].get("object", {})
            assert "studyType" in obj or "traitFromSource" in obj


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "entity_names, sent", [(None, ["target", "disease"]), (["disease"], ["disease"])]
)
async def test_search_facets_defaults_to_the_entities_that_have_facets(entity_names, sent):
    """Upstream rejects any facet entity other than target and disease."""
    captured = {}

    class _RecordingClient:
        async def _query(self, _query, variables=None):
            captured.update(variables or {})
            return {"facets": {"total": 0, "categories": [], "hits": []}}

    await SearchApi().search_facets(_RecordingClient(), "BRAF", entity_names=entity_names)
    assert captured["entityNames"] == sent


@pytest.mark.asyncio
async def test_search_suggestions_keeps_hits_whose_object_is_null():
    """The schema allows `object: null`; such a hit still has a name and an ID."""

    class _HitsClient:
        async def _query(self, *_args, **_kwargs):
            return {
                "search": {
                    "hits": [
                        {"id": "MONDO_0005105", "entity": "disease", "name": "melanoma", "object": None},
                        {
                            "id": "ENSG00000258839",
                            "entity": "target",
                            "name": "melanocortin 1 receptor",
                            "object": {"approvedSymbol": "MC1R"},
                        },
                    ]
                }
            }

    result = await SearchApi().search_suggestions(_HitsClient(), "melan")

    by_label = {item["label"]: item["id"] for item in result["suggestions"]}
    assert by_label["melanoma"] == "MONDO_0005105"
    assert by_label["melanocortin 1 receptor"] == "ENSG00000258839"
