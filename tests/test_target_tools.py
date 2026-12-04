# tests/test_target_tools.py
import statistics

import pytest

from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.target import TargetApi
from .conftest import TEST_TARGET_ID_BRAF, TEST_TARGET_ID_EGFR

_DEPMAP_STATISTICS = (
    "screenCount",
    "scoredScreenCount",
    "screensAtOrBelowMinus1",
    "minGeneEffect",
    "medianGeneEffect",
    "maxGeneEffect",
)


def _tissue_key(row):
    return row["tissueId"] or row["tissueName"]


def _expected_depmap_statistics(screens):
    """Recompute a tissue's summary from its screens; a screen may have no score."""
    effects = sorted(s["geneEffect"] for s in screens if s["geneEffect"] is not None)
    return {
        "screenCount": len(screens),
        "scoredScreenCount": len(effects),
        "screensAtOrBelowMinus1": sum(1 for effect in effects if effect <= -1),
        "minGeneEffect": round(effects[0], 3) if effects else None,
        "medianGeneEffect": round(statistics.median(effects), 3) if effects else None,
        "maxGeneEffect": round(effects[-1], 3) if effects else None,
    }


@pytest.mark.asyncio
class TestTargetTools:
    """Tests for all tools related to Targets."""
    target_api = TargetApi()

    async def test_get_target_info(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_info(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert result["target"]["id"] == TEST_TARGET_ID_BRAF

    async def test_get_target_associated_diseases(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_associated_diseases(client, TEST_TARGET_ID_EGFR, page_size=1)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "associatedDiseases" in result["target"]
        if result["target"].get("associatedDiseases"):
            assert "rows" in result["target"]["associatedDiseases"]

    async def test_get_target_known_drugs(self, client: OpenTargetsClient):
        ensembl_id = TEST_TARGET_ID_EGFR
        page_size_param_for_function = 2
        result = await self.target_api.get_target_known_drugs(client, ensembl_id, page_size=page_size_param_for_function)
        assert result is not None, "API result should not be None"
        assert "target" in result, "Result should contain 'target' key"
        target_data = result.get("target")
        assert target_data is not None, "'target' data should not be None"
        assert "knownDrugs" in target_data, "'target' data should contain 'knownDrugs' key"

    async def test_known_drug_rows_carry_report_counts_and_status(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_known_drugs(
            client, TEST_TARGET_ID_EGFR, page_size=100
        )
        rows = result["target"]["knownDrugs"]["rows"]
        assert rows
        assert all(isinstance(row["clinicalReportCount"], int) for row in rows)
        assert not any("clinicalReports" in row or "urls" in row for row in rows)
        # status needs the first report's trialOverallStatus to stay selected.
        assert any(row.get("status") for row in rows)

    async def test_get_target_safety_information(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_safety_information(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "safetyLiabilities" in result["target"]

    async def test_get_target_tractability(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_tractability(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "tractability" in result["target"]

    async def test_get_target_expression(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_expression(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert result["target"]["id"] == TEST_TARGET_ID_BRAF
        assert result["target"]["baselineExpression"]["count"] > 0
        assert result["target"]["baselineExpression"]["rows"]

    async def test_get_target_genetic_constraint(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_genetic_constraint(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "geneticConstraint" in result["target"]

    async def test_get_target_mouse_phenotypes(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_mouse_phenotypes(client, TEST_TARGET_ID_BRAF, page_size=1)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "mousePhenotypes" in result["target"]

    async def test_get_target_pathways_and_go_terms(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_pathways_and_go_terms(client, TEST_TARGET_ID_BRAF, page_size=1)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "pathways" in result["target"]
        assert "geneOntology" in result["target"]

    async def test_get_target_interactions(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_interactions(client, TEST_TARGET_ID_BRAF, page_size=1)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "interactions" in result["target"]

    async def test_get_target_chemical_probes(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_chemical_probes(client, TEST_TARGET_ID_EGFR)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "chemicalProbes" in result["target"]

    async def test_get_target_literature_occurrences(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_literature_occurrences(client, TEST_TARGET_ID_BRAF, page_size=1)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "literatureOcurrences" in result["target"]

    async def test_get_target_prioritization(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_prioritization(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "prioritisation" in result["target"]

    async def test_get_target_depmap_essentiality(self, client: OpenTargetsClient):
        summary = await self.target_api.get_target_depmap_essentiality(client, TEST_TARGET_ID_BRAF)
        full = await self.target_api.get_target_depmap_essentiality(
            client, TEST_TARGET_ID_BRAF, include_screens=True
        )
        essentiality = summary["target"]["depMapEssentiality"]
        full_rows = full["target"]["depMapEssentiality"]["rows"]

        assert essentiality["count"] == len(essentiality["rows"]) > 1
        assert not any("screens" in row for row in essentiality["rows"])
        # Every tissue's statistics match a fresh calculation from its screens.
        expected = {_tissue_key(row): _expected_depmap_statistics(row["screens"]) for row in full_rows}
        assert {
            _tissue_key(row): {key: row[key] for key in _DEPMAP_STATISTICS}
            for row in essentiality["rows"]
        } == expected
        assert essentiality["screenCount"] == sum(len(row["screens"]) for row in full_rows) > 0

    async def test_get_target_depmap_essentiality_for_one_tissue(self, client: OpenTargetsClient):
        summary = await self.target_api.get_target_depmap_essentiality(client, TEST_TARGET_ID_BRAF)
        # A tissue is addressed by its ID, or by its name when it has no ID.
        tissue = max(
            (
                row
                for row in summary["target"]["depMapEssentiality"]["rows"]
                if _tissue_key(row) and row["screenCount"]
            ),
            key=lambda row: row["screenCount"],
        )

        result = await self.target_api.get_target_depmap_essentiality(
            client, TEST_TARGET_ID_BRAF, tissues=[_tissue_key(tissue).lower()], include_screens=True
        )

        essentiality = result["target"]["depMapEssentiality"]
        (row,) = essentiality["rows"]
        assert _tissue_key(row) == _tissue_key(tissue)
        assert essentiality["count"] > 1, "count stays the number of tissues with screens"
        assert len(row["screens"]) == row["screenCount"] == essentiality["screenCount"]
        assert {"cellLineName", "geneEffect", "depmapId"} <= set(row["screens"][0])
        assert {key: row[key] for key in _DEPMAP_STATISTICS} == _expected_depmap_statistics(
            row["screens"]
        )

    async def test_get_target_hallmarks(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_hallmarks(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "hallmarks" in result["target"]

    async def test_get_target_homologues(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_homologues(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "homologues" in result["target"]

    async def test_get_target_subcellular_locations(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_subcellular_locations(client, TEST_TARGET_ID_EGFR)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "subcellularLocations" in result["target"]

    async def test_get_target_alternative_genes(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_alternative_genes(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "alternativeGenes" in result["target"]
        assert "transcriptIds" in result["target"]

    async def test_get_target_class(self, client: OpenTargetsClient):
        result = await self.target_api.get_target_class(client, TEST_TARGET_ID_BRAF)
        assert result is not None
        assert "target" in result
        assert result["target"] is not None
        assert "targetClass" in result["target"]

    async def test_get_target_subcellular_locations_keeps_protein_form(
        self, client: OpenTargetsClient
    ):
        """MYRF localises differently by cleavage product; keep that qualifier."""
        result = await self.target_api.get_target_subcellular_locations(
            client, "ENSG00000124920"
        )
        locations = result["target"]["subcellularLocations"]
        assert locations
        modifiers = {
            loc["targetModifier"] for loc in locations if loc.get("targetModifier")
        }
        assert len(modifiers) > 1, (
            "MYRF distinguishes N- and C-terminal products; "
            f"got {modifiers or 'no modifiers'}"
        )
