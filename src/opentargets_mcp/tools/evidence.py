# src/opentargets_mcp/tools/evidence.py
"""
Defines API methods and MCP tools related to 'Evidence' linking targets and diseases.
"""
from typing import Any, Dict, List, Optional
from ..queries import OpenTargetsClient
from ..utils import select_fields

class EvidenceApi:
    """
    Contains methods to query evidence-specific data from the Open Targets GraphQL API.
    """

    async def get_target_disease_evidence(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        efo_id: str,
        datasource_ids: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 10,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve evidence strings linking a target to a disease. Evidence is indirect, like association scores: it includes rows annotated on descendant diseases, and each row's `disease` names the term it was annotated on.

        **When to use**
        - Audit the individual evidence components supporting a target–disease association
        - Filter results by datasource to focus on genetic, literature, or clinical sources
        - Implement paginated evidence views within conversational agents

        **When not to use**
        - Summarising association scores only (see target/disease association tools)
        - Exploring biomarkers specifically (use `get_target_disease_biomarkers`)
        - Direct-only evidence: upstream serves it per datasource only, through
          `disease.evidenceViews(enableIndirect: false)` (use `graphql_query`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client instance.
        - `ensembl_id` (`str`): Target identifier (`"ENSG..."`).
        - `efo_id` (`str`): Disease identifier (`"EFO..."`/`"MONDO..."`).
        - `datasource_ids` (`Optional[List[str]]`): Restrict to specific datasource IDs (e.g., `["eva", "crispr"]`); see `get_association_datasources`.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Evidence rows per page (default 10).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"evidences": {"count": int, "rows": [{"id": str, "score": float, "datasourceId": str, "datatypeId": str, "disease": {...}, ...}], ...}}}`.
          Each row's `disease` is the term the evidence was annotated on.
          `{"target": null}` when `efo_id` is not a known disease; an unknown `ensembl_id` returns an empty page (`count` 0).

        **Errors**
        - Propagates GraphQL and network exceptions from `OpenTargetsClient`; an unknown datasource ID is rejected upstream.

        **Example**
        ```python
        evidence_api = EvidenceApi()
        evidences = await evidence_api.get_target_disease_evidence(
            client, "ENSG00000157764", "MONDO_0005300", datasource_ids=["eva"], page_size=5
        )
        print(len(evidences["target"]["evidences"]["rows"]))
        ```
        """
        # Evidence is queried from the disease side and re-keyed under `target`.
        graphql_query = """
        query TargetDiseaseEvidences(
            $ensemblId: String!,
            $efoId: String!,
            $datasourceIds: [Datasource!]!,
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            disease(efoId: $efoId) {
                evidences(
                    ensemblIds: [$ensemblId],
                    datasourceIds: $datasourceIds,
                    page: {index: $pageIndex, size: $pageSize}
                ) {
                    count
                    rows {
                        id # Evidence ID
                        score # Evidence score
                        datasourceId
                        datatypeId
                        diseaseFromSource
                        targetFromSourceId
                        disease { id, name } # Disease context for this evidence
                        target { id, approvedSymbol } # Target context
                        literature # List of PMIDs
                    }
                }
            }
        }
        """
        variables = {
            "ensemblId": ensembl_id,
            "efoId": efo_id,
            "datasourceIds": datasource_ids or [],
            "pageIndex": page_index,
            "pageSize": page_size,
        }
        result = await client._query(graphql_query, variables)
        return select_fields({"target": result.get("disease")}, fields)

    async def get_target_disease_biomarkers(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        efo_id: str,
        page_index: int = 0,
        page_size: int = 10,
        fields: Optional[List[str]] = None,
        enable_indirect: bool = False,
    ) -> Dict[str, Any]:
        """List cancer biomarker evidence linking a target and disease. Disease-side association scores are indirect (they include descendant diseases); set `enable_indirect=True` to see the evidence behind them.

        **When to use**
        - Highlight biomarker candidates and the drug response they predict
        - Provide conversational answers about biomarkers associated with a therapeutic hypothesis
        - Explore biomarker metadata before diving into datasource-specific payloads

        **When not to use**
        - General evidence retrieval without biomarker focus (use `get_target_disease_evidence`)
        - Biomarkers outside the Cancer Biomarkers datasource (none are served upstream)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target Ensembl ID.
        - `efo_id` (`str`): Disease identifier.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Evidence rows per page (default 10).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.
        - `enable_indirect` (`bool`): Include evidence annotated on descendant diseases (default False).

        **Returns**
        - `Dict[str, Any]`: Response `{"target": {"evidences": {"count": int, "rows": [{"id": str, "score": float, "diseaseId": str, "diseaseName": str, "targetId": str, "biomarkerName": str, "biomarkerGeneticVariations": [...], "biomarkerGeneExpressions": [...], "drugName": str, "drugResponseName": str, "confidence": str, "literature": [...], ...}]}}}`. `count` is the upstream total. `{"target": null}` when `efo_id` is not a known disease; an unknown `ensembl_id` returns an empty page.

        **Errors**
        - GraphQL and transport errors propagate from `OpenTargetsClient`.

        **Example**
        ```python
        evidence_api = EvidenceApi()
        biomarker_rows = await evidence_api.get_target_disease_biomarkers(
            client, "ENSG00000157764", "MONDO_0005105", page_size=5, enable_indirect=True
        )
        print(biomarker_rows["target"]["evidences"]["rows"][0].get("biomarkerName"))
        ```
        """
        # The Cancer Biomarkers view is the only evidence query that can still
        # exclude descendant diseases; its page is re-keyed as `target.evidences`.
        graphql_query = """
        query TargetDiseaseBiomarkers(
            $ensemblId: String!,
            $efoId: String!,
            $enableIndirect: Boolean!,
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            disease(efoId: $efoId) {
                evidenceViews(ensemblIds: [$ensemblId], enableIndirect: $enableIndirect) {
                    cancerBiomarkers(page: {index: $pageIndex, size: $pageSize}) {
                        count
                        rows {
                            id
                            score
                            diseaseId
                            diseaseName
                            diseaseFromSource
                            targetId
                            targetApprovedSymbol
                            biomarkerName
                            biomarkerGeneticVariations {
                                id
                                name
                                functionalConsequenceId
                                functionalConsequenceLabel
                            }
                            biomarkerGeneExpressions {
                                id
                                name
                                label
                            }
                            drugId
                            drugName
                            drugFromSource
                            drugResponseId
                            drugResponseName
                            confidence
                            literature
                            urls { niceName, url }
                        }
                    }
                }
            }
        }
        """
        variables = {
            "ensemblId": ensembl_id,
            "efoId": efo_id,
            "enableIndirect": enable_indirect,
            "pageIndex": page_index,
            "pageSize": page_size,
        }
        result = await client._query(graphql_query, variables)
        disease = result.get("disease")
        if not isinstance(disease, dict):
            return select_fields({"target": None}, fields)
        views = disease.get("evidenceViews") or {}
        return select_fields(
            {"target": {"evidences": views.get("cancerBiomarkers")}}, fields
        )
