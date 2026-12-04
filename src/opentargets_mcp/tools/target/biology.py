# src/opentargets_mcp/tools/target/biology.py
"""
Defines API methods and MCP tools related to a target's biology.
"""
import statistics
from typing import Any, Dict, List, Optional
from ...exceptions import ValidationError
from ...queries import OpenTargetsClient
from ...utils import select_fields

# Chronos gene effect: 0 means not essential, -1 is the median of pan-essential genes.
PAN_ESSENTIAL_GENE_EFFECT = -1


def _tissue_keys(row: Dict[str, Any]) -> set[str]:
    return {str(row[key]).casefold() for key in ("tissueId", "tissueName") if row.get(key)}


def _summarise_depmap(
    essentiality: Dict[str, Any],
    tissues: Optional[List[str]],
    include_screens: bool,
) -> None:
    """Add per-tissue gene-effect statistics in place, dropping screens unless asked for."""
    rows = [row for row in essentiality.get("rows") or [] if isinstance(row, dict)]
    if tissues:
        wanted = {tissue.casefold() for tissue in tissues}
        known = set().union(*(_tissue_keys(row) for row in rows))
        unknown = [tissue for tissue in tissues if tissue.casefold() not in known]
        if unknown:
            # A tissue without a name is listed by its ID, so every entry can be passed back.
            available = sorted(
                str(row.get("tissueName") or row.get("tissueId"))
                for row in rows
                if _tissue_keys(row)
            )
            if available:
                detail = f"This target has screens in: {', '.join(available)}"
            elif rows:
                detail = "This target's screens have no tissue label; omit `tissues` to retrieve them."
            else:
                detail = "This target has no DepMap screens."
            raise ValidationError(f"Unknown tissue: {', '.join(unknown)}. {detail}")
        rows = [row for row in rows if _tissue_keys(row) & wanted]

    for row in rows:
        screens = row.get("screens") or []
        effects = sorted(
            screen["geneEffect"]
            for screen in screens
            if isinstance(screen, dict) and screen.get("geneEffect") is not None
        )
        row["screenCount"] = len(screens)
        # The statistics below describe only the screens that have a score.
        row["scoredScreenCount"] = len(effects)
        row["screensAtOrBelowMinus1"] = sum(
            1 for effect in effects if effect <= PAN_ESSENTIAL_GENE_EFFECT
        )
        row["minGeneEffect"] = round(effects[0], 3) if effects else None
        row["medianGeneEffect"] = round(statistics.median(effects), 3) if effects else None
        row["maxGeneEffect"] = round(effects[-1], 3) if effects else None
        if not include_screens:
            row.pop("screens", None)

    essentiality["rows"] = rows
    for total in ("screenCount", "scoredScreenCount", "screensAtOrBelowMinus1"):
        essentiality[total] = sum(row[total] for row in rows)


class TargetBiologyApi:
    """
    Contains methods to query a target's biological attributes.
    """

    async def get_target_expression(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        fields: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        """Return baseline expression measurements for a target across biosamples.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.
        - `page_index` (`int`): Zero-based page index.
        - `page_size` (`int`): Rows per page; a target can have >1000 rows.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "baselineExpression": {"count": int, "rows": [{"datasourceId": str, "tissueBiosample": {...}, "median": float, ...}, ...]}}}`.
        """
        graphql_query = """
        query TargetExpression($ensemblId: String!, $pageIndex: Int!, $pageSize: Int!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                baselineExpression(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows {
                        datasourceId
                        datatypeId
                        unit
                        median
                        min
                        max
                        q1
                        q3
                        specificityScore
                        distributionScore
                        tissueBiosample { biosampleId, biosampleName }
                        celltypeBiosample { biosampleId, biosampleName }
                    }
                }
            }
        }
        """
        result = await client._query(
            graphql_query,
            {"ensemblId": ensembl_id, "pageIndex": page_index, "pageSize": page_size},
        )
        return select_fields(result, fields)

    async def get_target_pathways_and_go_terms(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        page_index: int = 0,
        page_size: int = 10,
        compact: bool = False,
    ) -> Dict[str, Any]:
        """List pathway memberships and Gene Ontology annotations for a target. A well-studied gene has hundreds of GO annotations (about 100 KB), many repeating one term with different evidence; pass `compact=True` for the unique GO terms and the pathways, one page at a time with totals.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `page_index` (`int`): With `compact=True`, zero-based page of each list; otherwise ignored.
        - `page_size` (`int`): With `compact=True`, rows per page of each list (default 10); otherwise ignored.
        - `compact` (`bool`): Return unique GO terms and pathways as pages (default False).

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "pathways": [{"pathway": str, "pathwayId": str, "topLevelTerm": str}, ...], "geneOntology": [{"aspect": str, "geneProduct": str, "evidence": str, "source": str, "term": {"id": str, "name": str}}, ...]}}`, every entry, unpaged.
          With `compact=True`: `"pathways": {"count": int, "rows": [...]}` and `"geneOntology": {"count": int, "annotationCount": int, "rows": [{"aspect": str, "term": {"id": str, "name": str}}, ...]}`.
          `count` is the number of unique terms, which is what `rows` pages through, and `annotationCount` the number of annotations behind them.
        """
        graphql_query = """
        query TargetPathwaysAndGOTerms($ensemblId: String!, $full: Boolean!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                pathways {
                    pathway
                    pathwayId
                    topLevelTerm
                }
                geneOntology {
                    aspect
                    geneProduct @include(if: $full)
                    evidence @include(if: $full)
                    source @include(if: $full)
                    term {
                         id
                         name: label
                    }
                }
            }
        }
        """
        result = await client._query(
            graphql_query, {"ensemblId": ensembl_id, "full": not compact}
        )
        target = result.get("target")
        if compact and isinstance(target, dict):
            start = page_index * page_size
            pathways = target.get("pathways") or []
            annotations = target.get("geneOntology") or []
            # One term is annotated many times, with different evidence and sources.
            unique: Dict[Any, Any] = {}
            for annotation in annotations:
                term_id = (annotation.get("term") or {}).get("id")
                if term_id:
                    unique.setdefault((annotation.get("aspect"), term_id), annotation)
            terms = list(unique.values())
            target["pathways"] = {
                "count": len(pathways),
                "rows": pathways[start : start + page_size],
            }
            target["geneOntology"] = {
                "count": len(terms),
                "annotationCount": len(annotations),
                "rows": terms[start : start + page_size],
            }
        return result

    async def get_target_homologues(
        self, client: OpenTargetsClient, ensembl_id: str
    ) -> Dict[str, Any]:
        """Retrieve cross-species homologues for a target gene.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "homologues": [{"speciesId": str, "targetGeneSymbol": str, "homologyType": str, ...}, ...]}}`.
        """
        graphql_query = """
        query TargetHomologues($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                homologues {
                    speciesId
                    speciesName
                    targetGeneId
                    targetGeneSymbol
                    homologyType
                    queryPercentageIdentity
                    targetPercentageIdentity
                    isHighConfidence
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_subcellular_locations(
        self, client: OpenTargetsClient, ensembl_id: str
    ) -> Dict[str, Any]:
        """Return subcellular localisation annotations for a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "subcellularLocations": [{"location": str, "source": str, "termSL": str, "labelSL": str, "targetModifier": Optional[str]}, ...]}}`.
          `targetModifier` names the protein form a location applies to (e.g. a
          cleavage product or isoform); it is `null` when no qualifier is supplied.
        """
        graphql_query = """
        query TargetSubcellularLocations($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                subcellularLocations {
                    location
                    source
                    termSL
                    labelSL
                    targetModifier
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_genetic_constraint(
        self, client: OpenTargetsClient, ensembl_id: str
    ) -> Dict[str, Any]:
        """Fetch genetic constraint metrics (gnomAD) for a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "geneticConstraint": [{"constraintType": str, "score": float, "exp": float, "obs": float, ...}, ...]}}`.
        """
        graphql_query = """
        query TargetConstraint($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                geneticConstraint {
                    constraintType
                    score
                    exp
                    obs
                    oe
                    oeLower
                    oeUpper
                    upperBin
                    upperBin6
                    upperRank
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_mouse_phenotypes(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        page_index: int = 0,
        page_size: int = 10,
    ) -> Dict[str, Any]:
        """Retrieve mouse knockout phenotypes associated with a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Phenotypes per page (default 10).

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "mousePhenotypes": {"count": int, "rows": [{"modelPhenotypeId": str, "modelPhenotypeLabel": str, "biologicalModels": [...], "modelPhenotypeClasses": [...]}, ...]}}}`.
        """
        graphql_query = """
        query TargetMousePhenotypes($ensemblId: String!, $pageIndex: Int!, $pageSize: Int!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                mousePhenotypes(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows {
                        modelPhenotypeId
                        modelPhenotypeLabel
                        biologicalModels {
                            id
                            allelicComposition
                            geneticBackground
                        }
                        modelPhenotypeClasses {
                            id
                            label
                        }
                    }
                }
            }
        }
        """
        return await client._query(
            graphql_query,
            {"ensemblId": ensembl_id, "pageIndex": page_index, "pageSize": page_size},
        )

    async def get_target_hallmarks(
        self, client: OpenTargetsClient, ensembl_id: str
    ) -> Dict[str, Any]:
        """Return cancer hallmark annotations associated with a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "hallmarks": {"attributes": [...], "cancerHallmarks": [...]}}}`.
        """
        graphql_query = """
        query TargetHallmarks($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                hallmarks {
                    attributes {
                        name
                        description
                        pmid
                    }
                    cancerHallmarks {
                        label
                        impact
                        description
                        pmid
                    }
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_depmap_essentiality(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        tissues: Optional[List[str]] = None,
        include_screens: bool = False,
    ) -> Dict[str, Any]:
        """Summarise DepMap CRISPR gene-effect scores for a target, one row per tissue: how many cell lines were screened, how many of those have a score, how many score at or below -1 (the median for pan-essential genes; 0 means no effect) and the min, median and max. Pass `include_screens=True`, ideally with `tissues`, for the individual cell-line screens; every tissue at once exceeds 300 KB.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `tissues` (`Optional[List[str]]`): Tissue names or IDs to keep, as returned in `tissueName`/`tissueId`; all tissues by default.
        - `include_screens` (`bool`): Also return each tissue's cell-line screens (default False).

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "isEssential": bool, "depMapEssentiality": {"count": int, "screenCount": int, "scoredScreenCount": int, "screensAtOrBelowMinus1": int, "rows": [{"tissueId": str, "tissueName": str, "screenCount": int, "scoredScreenCount": int, "screensAtOrBelowMinus1": int, "minGeneEffect": float, "medianGeneEffect": float, "maxGeneEffect": float}, ...]}}}`.
          `count` is the number of tissues with screens, whatever `tissues` keeps; the three totals cover the rows returned.
          `screensAtOrBelowMinus1` and the statistics are taken over the `scoredScreenCount` screens that have a gene effect, not all of `screenCount`.
          Statistics are rounded to 3 decimals and are `null` for a tissue with no gene-effect values.
          With `include_screens=True` each row also has `screens`: `[{"depmapId": str, "cellLineName": str, "geneEffect": float, "expression": float, "mutation": str, ...}]`.

        **Errors**
        - `ValidationError` for a tissue the target has no screens in, listing the available tissues.
        """
        graphql_query = """
        query TargetDepMapEssentiality($ensemblId: String!, $includeScreens: Boolean!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                isEssential
                depMapEssentiality(page: {index: 0, size: 500}) {
                    count
                    rows {
                        tissueId
                        tissueName
                        screens {
                            geneEffect
                            depmapId @include(if: $includeScreens)
                            cellLineName @include(if: $includeScreens)
                            diseaseCellLineId @include(if: $includeScreens)
                            diseaseFromSource @include(if: $includeScreens)
                            expression @include(if: $includeScreens)
                            mutation @include(if: $includeScreens)
                        }
                    }
                }
            }
        }
        """
        result = await client._query(
            graphql_query, {"ensemblId": ensembl_id, "includeScreens": include_screens}
        )
        essentiality = (result.get("target") or {}).get("depMapEssentiality")
        if isinstance(essentiality, dict):
            _summarise_depmap(essentiality, tissues, include_screens)
        return result

    async def get_target_interactions(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        source_database: Optional[str] = None,
        score_threshold: Optional[float] = None,
        page_index: int = 0,
        page_size: int = 10,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve protein interaction partners for a target from curated databases.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `source_database` (`Optional[str]`): Limit to a specific interaction datasource.
        - `score_threshold` (`Optional[float]`): Minimum confidence score (0–1).
        - `page_index` (`int`): Page index for pagination.
        - `page_size` (`int`): Number of interaction rows per page (default 10).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "interactions": {"count": int, "rows": [{"intA": str, "targetB": {...}, "score": float, "sourceDatabase": str, ...}], "pageInfo": {...}}}}`.
        """
        graphql_query = """
        query TargetInteractions(
            $ensemblId: String!,
            $sourceDatabase: InteractionSourceDatabase,
            $scoreThreshold: Float,
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                interactions(
                    sourceDatabase: $sourceDatabase,
                    scoreThreshold: $scoreThreshold,
                    page: {index: $pageIndex, size: $pageSize}
                ) {
                    count
                    rows {
                        intA
                        intB
                        score
                        sourceDatabase
                        targetA { id, approvedSymbol }
                        targetB { id, approvedSymbol }
                        evidences {
                            interactionIdentifier
                            interactionDetectionMethodShortName
                            hostOrganismScientificName
                            participantDetectionMethodA { miIdentifier, shortName }
                            participantDetectionMethodB { miIdentifier, shortName }
                        }
                    }
                }
            }
        }
        """
        variables: Dict[str, Any] = {
            "ensemblId": ensembl_id,
            "pageIndex": page_index,
            "pageSize": page_size,
        }
        if source_database is not None:
            variables["sourceDatabase"] = source_database
        if score_threshold is not None:
            variables["scoreThreshold"] = score_threshold
        result = await client._query(graphql_query, variables)
        return select_fields(result, fields)
