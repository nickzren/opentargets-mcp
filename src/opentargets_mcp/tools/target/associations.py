# src/opentargets_mcp/tools/target/associations.py
"""
Defines API methods and MCP tools related to a target's associations.
"""
from typing import Any, Dict, List, Optional
from ...queries import OpenTargetsClient
from ...utils import (
    build_literature_variables,
    promote_clinical_candidates,
    select_fields,
)

class TargetAssociationsApi:
    """
    Contains methods to query a target's associations with diseases, drugs, etc.
    """
    async def get_target_associated_diseases(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        fields: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 10
    ) -> Dict[str, Any]:
        """List diseases linked to a target with association scores.

        **When to use**
        - Prioritise therapeutic opportunities for a gene
        - Display paginated association tables with datatype breakdowns
        - Provide context prior to drilling into evidence-level data

        **When not to use**
        - Looking for drug information (use `get_target_known_drugs`)
        - Surfacing literature occurrences (use `get_target_literature_occurrences`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Number of disease rows per page (default 10).

        **Returns**
        - `Dict[str, Any]`: `{"target": {"associatedDiseases": {"count": int, "rows": [{"disease": {...}, "score": float, "datatypeScores": [...]}, ...]}}}`.

        **Errors**
        - Propagates GraphQL/network exceptions.

        **Example**
        ```python
        assoc_api = TargetAssociationsApi()
        diseases = await assoc_api.get_target_associated_diseases(client, "ENSG00000157764", page_size=5)
        print(diseases["target"]["associatedDiseases"]["rows"][0]["disease"]["name"])
        ```
        """
        graphql_query = """
        query TargetAssociatedDiseases($ensemblId: String!, $pageIndex: Int!, $pageSize: Int!) {
            target(ensemblId: $ensemblId) {
                associatedDiseases(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows {
                        disease { id, name, description, therapeuticAreas { id, name } }
                        score
                        datatypeScores { id, score }
                    }
                }
            }
        }
        """
        result = await client._query(graphql_query, {"ensemblId": ensembl_id, "pageIndex": page_index, "pageSize": page_size})
        return select_fields(result, fields)

    async def get_target_known_drugs(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        fields: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 10,
        compact: bool = False,
    ) -> Dict[str, Any]:
        """Return compounds with known activity on the target, ordered by clinical stage, then clinical report count (a display heuristic, not an evidence ranking). `clinicalReportCount` counts report records, not unique trials; use `graphql_query` for full reports. Each row lists every disease the drug is tested in, so one page can exceed 80 KB; pass `compact=True` for a `diseaseCount` instead.

        **When to use**
        - Inventory approved or investigational drugs acting on a gene
        - Provide clinical phase and approval status in conversational replies
        - Follow up by exploring disease context for each drug–target pair

        **When not to use**
        - Finding targets for a given drug (use drug association tools)
        - Listing diseases without drug context (use `get_target_associated_diseases`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Rows per page (default 10).
        - `compact` (`bool`): Replace each row's `diseases` list with `diseaseCount` and omit `disease` and the drug `description` (default False).

        **Returns**
        - `Dict[str, Any]` (`count` is the upstream total, which may exceed `len(rows)`): `{"target": {"knownDrugs": {"count": int, "rows": [{"drug": {...}, "maxClinicalStage": str, "diseases": [...], "clinicalReportCount": int, "phase": int, "status": str, "disease": {...}}, ...]}}}`.
          Upstream orders rows by stage (PHASE_4, APPROVAL, PHASE_3 down to
          PHASE_1, with WITHDRAWAL last), then clinical report count.
          `phase`, `status` (the first clinical report's `trialOverallStatus`)
          and `disease` are derived for backwards compatibility.
          `clinicalReportCount` replaces the report list; use `graphql_query`
          for full clinical reports. `mechanismOfAction` is no longer present on these rows;
          use `get_drug_info` for a drug's mechanisms.

        **Errors**
        - GraphQL/network exceptions are raised by the client.

        **Example**
        ```python
        assoc_api = TargetAssociationsApi()
        known = await assoc_api.get_target_known_drugs(client, "ENSG00000157764")
        print(known["target"]["knownDrugs"]["rows"][0]["drug"]["name"])
        ```
        """
        graphql_query = """
        query TargetKnownDrugs($ensemblId: String!, $pageIndex: Int!, $pageSize: Int!, $full: Boolean!) {
            target(ensemblId: $ensemblId) {
                drugAndClinicalCandidates(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows {
                        id
                        maxClinicalStage
                        drug {
                            id
                            name
                            drugType
                            maximumClinicalStage
                            description @include(if: $full)
                            drugWarnings(page: {index: 0, size: 20}) {
                                count
                                rows {
                                    warningType
                                    toxicityClass
                                }
                            }
                        }
                        diseases {
                            diseaseFromSource @include(if: $full)
                            disease {
                                id
                                name @include(if: $full)
                            }
                        }
                        clinicalReports {
                            trialOverallStatus
                        }
                    }
                }
            }
        }
        """
        result = await client._query(
            graphql_query,
            {
                "ensemblId": ensembl_id,
                "pageIndex": page_index,
                "pageSize": page_size,
                "full": not compact,
            },
        )
        if compact:
            candidates = (result.get("target") or {}).get("drugAndClinicalCandidates") or {}
            for row in candidates.get("rows") or []:
                diseases = row.pop("diseases", None)
                if isinstance(diseases, list):
                    row["diseaseCount"] = len(diseases)
        promote_clinical_candidates(result.get("target"))
        return select_fields(result, fields)

    async def get_target_literature_occurrences(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        additional_entity_ids: Optional[List[str]] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        start_month: Optional[int] = None,
        end_month: Optional[int] = None,
        page_index: int = 0,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        """Return literature co-occurrence records for a target.

        **When to use**
        - Surface PubMed/Europe PMC references that mention the target
        - Filter by additional entity IDs to find co-mentions (e.g., gene + disease)
        - Provide publication timelines with optional year/month filters

        **When not to use**
        - Retrieving association scores or evidence records (use dedicated tools)
        - Performing full-text search; this operates on curated co-occurrence data

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.
        - `additional_entity_ids` (`Optional[List[str]]`): Optional list of additional entity IDs to co-filter on.
        - `start_year` / `end_year` (`Optional[int]`): Restrict results by publication year.
        - `start_month` / `end_month` (`Optional[int]`): Additional month-level filtering.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Publications per page (default 25).

        **Returns**
        - `Dict[str, Any]`: Response `{"target": {"literatureOcurrences": {"count": int, "stats": {"earliestPubDate": int}, "rows": [{"pmid": str, "pmcid": str, "publicationDate": str}, ...]}}}`.

        **Errors**
        - GraphQL/network exceptions surface via the client.

        **Example**
        ```python
        assoc_api = TargetAssociationsApi()
        papers = await assoc_api.get_target_literature_occurrences(
            client, "ENSG00000157764", additional_entity_ids=["MONDO_0005300"]
        )
        print(papers["target"]["literatureOcurrences"]["rows"][0]["pmid"])
        ```
        """

        graphql_query = """
        query TargetLiteratureOcurrences(
            $ensemblId: String!,
            $additionalIds: [String!],
            $startYear: Int,
            $startMonth: Int,
            $endYear: Int,
            $endMonth: Int,
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            target(ensemblId: $ensemblId) {
                literatureOcurrences(
                    additionalIds: $additionalIds,
                    startYear: $startYear,
                    startMonth: $startMonth,
                    endYear: $endYear,
                    endMonth: $endMonth,
                    page: {index: $pageIndex, size: $pageSize}
                ) {
                    count
                    stats { earliestPubDate }
                    rows {
                        pmid
                        pmcid
                        publicationDate
                    }
                }
            }
        }
        """

        return await client._query(
            graphql_query,
            build_literature_variables(
                "ensemblId",
                ensembl_id,
                additional_entity_ids=additional_entity_ids,
                start_year=start_year,
                start_month=start_month,
                end_year=end_year,
                end_month=end_month,
                page_index=page_index,
                page_size=page_size,
            ),
        )
