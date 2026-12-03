# tests/test_study_tools.py
import pytest
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.study import StudyApi
from .conftest import TEST_DISEASE_ID_ASTHMA, TEST_STUDY_ID, TEST_VARIANT_ID_1


@pytest.mark.asyncio
class TestStudyTools:
    """Tests for tools related to Studies."""

    study_api = StudyApi()

    async def test_get_study_info(self, client: OpenTargetsClient):
        result = await self.study_api.get_study_info(client, TEST_STUDY_ID)
        assert result is not None
        assert "study" in result
        assert result["study"] is not None
        assert result["study"]["id"] == TEST_STUDY_ID
        assert "studyType" in result["study"]
        assert "traitFromSource" in result["study"]

    async def test_get_studies_by_disease(self, client: OpenTargetsClient):
        result = await self.study_api.get_studies_by_disease(
            client, [TEST_DISEASE_ID_ASTHMA], page_size=1
        )
        assert result is not None
        assert "studies" in result
        if result.get("studies"):
            assert "count" in result["studies"]
            assert "rows" in result["studies"]

    async def test_get_study_credible_sets(self, client: OpenTargetsClient):
        result = await self.study_api.get_study_credible_sets(
            client, TEST_STUDY_ID, page_size=1
        )
        assert result is not None
        assert "study" in result
        assert result["study"] is not None
        assert "credibleSets" in result["study"]

    async def test_get_credible_set_by_id(self, client: OpenTargetsClient):
        seed = await self.study_api.get_study_credible_sets(
            client, TEST_STUDY_ID, page_size=1
        )
        rows = seed.get("study", {}).get("credibleSets", {}).get("rows", [])
        if not rows:
            pytest.skip("No credible sets returned for the fixture study ID.")

        credible_set_id = rows[0]["credibleSetId"]
        result = await self.study_api.get_credible_set_by_id(client, credible_set_id)
        assert result["credibleSet"]["credibleSetId"] == credible_set_id
        assert result["credibleSet"]["leadVariant"]["id"]

        by_ids = await self.study_api.get_credible_sets(client, credible_set_ids=[credible_set_id])
        assert [row["credibleSetId"] for row in by_ids["credibleSets"]["rows"]] == [credible_set_id]

    async def test_get_credible_set_colocalisation(self, client: OpenTargetsClient):
        # First get a valid credible set ID
        result = await self.study_api.get_credible_sets(
            client, variant_ids=[TEST_VARIANT_ID_1], study_types=["gwas"], page_size=1
        )
        rows = result["credibleSets"]["rows"]
        assert rows and rows[0]["studyType"] == "gwas"
        coloc_result = await self.study_api.get_credible_set_colocalisation(
            client, rows[0]["credibleSetId"], page_size=5
        )
        assert coloc_result["credibleSet"]["credibleSetId"] == rows[0]["credibleSetId"]
        assert "count" in coloc_result["credibleSet"]["colocalisation"]

    async def test_get_credible_sets(self, client: OpenTargetsClient):
        result = await self.study_api.get_credible_sets(
            client,
            study_ids=[TEST_STUDY_ID],
            page_size=2,
        )
        assert result is not None
        assert "credibleSets" in result
        if result.get("credibleSets"):
            assert "count" in result["credibleSets"]
            assert "rows" in result["credibleSets"]
            assert result["credibleSets"]["count"] > 0
            for row in result["credibleSets"]["rows"]:
                assert row["studyId"] == TEST_STUDY_ID


class _CredibleSetClient:
    def __init__(self):
        self.variables = None

    async def _query(self, _query, variables=None):
        self.variables = variables
        page = {"count": 1, "rows": [{"credibleSetId": "CS1"}]}
        if variables["byIds"]:
            return {"credibleSets": page}
        return {"study" if variables["byStudy"] else "variant": {"credibleSets": page}}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs, flag",
    [
        ({"credible_set_ids": ["CS1", "CS2"]}, "byIds"),
        ({"study_ids": ["GCST1"]}, "byStudy"),
        ({"variant_ids": ["1_2_A_T"], "study_types": ["eqtl"]}, "byVariant"),
    ],
)
async def test_credible_sets_dispatches_one_selector_and_keeps_the_envelope(kwargs, flag):
    client = _CredibleSetClient()
    result = await StudyApi().get_credible_sets(client, **kwargs)
    flags = {name: client.variables[name] for name in ("byIds", "byStudy", "byVariant")}
    assert flags == {name: name == flag for name in flags}
    assert result == {"credibleSets": {"count": 1, "rows": [{"credibleSetId": "CS1"}]}}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "kwargs, message",
    [
        ({}, "exactly one"),
        ({"credible_set_ids": ["CS1"], "study_ids": ["GCST1"]}, "exactly one"),
        ({"study_ids": ["GCST1", "GCST2"]}, "one ID per call"),
        ({"variant_ids": ["1_2_A_T", "1_3_A_T"]}, "one ID per call"),
        ({"study_ids": ["GCST1"], "study_types": ["gwas"]}, "study_types"),
        ({"variant_ids": ["1_2_A_T"], "regions": ["1:1-2"]}, "regions"),
    ],
)
async def test_credible_sets_rejects_filters_upstream_cannot_apply(kwargs, message):
    from opentargets_mcp.exceptions import ValidationError

    class _UnusedClient:
        async def _query(self, *_args, **_kwargs):  # pragma: no cover - must not run
            raise AssertionError("query should not be issued for rejected arguments")

    with pytest.raises(ValidationError, match=message):
        await StudyApi().get_credible_sets(_UnusedClient(), **kwargs)


@pytest.mark.asyncio
async def test_credible_sets_returns_null_for_an_unknown_study():
    class _NullClient:
        async def _query(self, *_args, **_kwargs):
            return {"study": None}

    result = await StudyApi().get_credible_sets(_NullClient(), study_ids=["GCST0"])
    assert result == {"credibleSets": None}
