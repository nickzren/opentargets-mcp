# src/opentargets_mcp/tools/disease.py
"""
Defines API methods and MCP tools related to 'Disease' entities in Open Targets.
"""
from typing import Any, Dict, List, Optional
from ..queries import OpenTargetsClient
from ..utils import (
    MAX_PAGE_SIZE,
    build_literature_variables,
    filter_none_values,
    promote_clinical_candidates,
    select_fields,
    validate_required_int,
)

class DiseaseApi:
    """
    Contains methods to query disease-specific data from the Open Targets GraphQL API.
    """

    async def get_disease_info(
        self,
        client: OpenTargetsClient,
        efo_id: str,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve core metadata for an Open Targets disease entity.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client instance.
        - `efo_id` (`str`): Disease identifier such as `"MONDO_0005300"` or `"MONDO_0007254"`.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{ "disease": {"id": str, "name": str, "description": str, "synonyms": [...], "therapeuticAreas": [...], "dbXRefs": [...] } }`.
        """
        graphql_query = """
        query DiseaseInfo($efoId: String!) {
            disease(efoId: $efoId) {
                id
                name
                description
                synonyms { # DiseaseSynonym
                    relation
                    terms
                }
                therapeuticAreas { # OntologyTerm
                     id
                     name
                }
                dbXRefs # list of strings
                # Removed 'ontology' field as it's not directly on Disease type as structured before.
                # Ontology information is typically within therapeuticAreas or implied by EFO structure.
            }
        }
        """
        result = await client._query(graphql_query, {"efoId": efo_id})
        return select_fields(result, fields)

    async def get_disease_associated_targets(
        self,
        client: OpenTargetsClient,
        efo_id: str,
        fields: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 10
    ) -> Dict[str, Any]:
        """List targets associated with a disease, including evidence scores.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_id` (`str`): Disease identifier.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.
        - `page_index` (`int`): Zero-based page for pagination (default 0).
        - `page_size` (`int`): Number of associations per page (default 10).

        **Returns**
        - `Dict[str, Any]`: Payload `{"disease": {"id": str, "name": str, "associatedTargets": {"count": int, "rows": [{"target": {...}, "score": float, "datatypeScores": [...]}, ...]}}}`.
        """
        graphql_query = """
        query DiseaseAssociatedTargets($efoId: String!, $pageIndex: Int!, $pageSize: Int!) {
            disease(efoId: $efoId) {
                id
                name
                associatedTargets(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows { # TargetDiseaseAssociation
                        target { # Target
                            id
                            approvedSymbol
                            approvedName
                            biotype
                        }
                        score # Overall association score
                        datatypeScores { # AssociationScore
                            id # datasourceId
                            score
                        }
                    }
                }
            }
        }
        """
        result = await client._query(graphql_query, {"efoId": efo_id, "pageIndex": page_index, "pageSize": page_size})
        return select_fields(result, fields)

    async def get_disease_known_drugs(
        self,
        client: OpenTargetsClient,
        efo_id: str,
        page_index: int = 0,
        page_size: int = 10,
    ) -> Dict[str, Any]:
        """Retrieve drugs with investigational or approved indications for a disease, ordered by clinical stage, then clinical report count (a display heuristic, not an evidence ranking). `clinicalReportCount` counts report records, not unique trials; use `graphql_query` for full reports.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_id` (`str`): Disease identifier such as `"MONDO_0005105"`.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Drug rows per page (default 10).

        **Returns**
        - `Dict[str, Any]`: `{"disease": {"id": str, "name": str, "knownDrugs": {"count": int, "rows": [{"drug": {...}, "phase": int, "status": str, "clinicalReportCount": int, ...}]}}}`.
          `count` is the upstream total, which may exceed `len(rows)`.
          Upstream orders rows by stage (PHASE_4, APPROVAL, PHASE_3 down to
          PHASE_1, with WITHDRAWAL last), then clinical report count.
          `status` is the first clinical report's `trialOverallStatus`.
          `clinicalReportCount` replaces the report list; use `graphql_query`
          for full clinical reports.
        """
        graphql_query = """
        query DiseaseKnownDrugs($efoId: String!, $pageIndex: Int!, $pageSize: Int!) {
            disease(efoId: $efoId) {
                id
                name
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
                            drugWarnings(page: {index: 0, size: 20}) {
                                count
                                rows {
                                    warningType
                                    toxicityClass
                                }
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
            {"efoId": efo_id, "pageIndex": page_index, "pageSize": page_size},
        )
        promote_clinical_candidates(result.get("disease"))
        return result

    async def get_disease_ontology(
        self,
        client: OpenTargetsClient,
        efo_id: str,
    ) -> Dict[str, Any]:
        """Retrieve ontology structure for a disease including parents, children, and ancestors.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_id` (`str`): Disease identifier such as `"MONDO_0004979"`.

        **Returns**
        - `Dict[str, Any]`: `{"disease": {"id": str, "name": str, "parents": [...], "children": [...], "ancestors": [...], "descendants": [...], "therapeuticAreas": [...], "isTherapeuticArea": bool}}`.
        """
        graphql_query = """
        query DiseaseOntology($efoId: String!) {
            disease(efoId: $efoId) {
                id
                name
                description
                isTherapeuticArea
                parents {
                    id
                    name
                }
                children {
                    id
                    name
                }
                ancestors
                descendants
                therapeuticAreas {
                    id
                    name
                }
            }
        }
        """
        return await client._query(graphql_query, {"efoId": efo_id})

    async def get_disease_literature_occurrences(
        self,
        client: OpenTargetsClient,
        efo_id: str,
        additional_entity_ids: Optional[List[str]] = None,
        start_year: Optional[int] = None,
        start_month: Optional[int] = None,
        end_year: Optional[int] = None,
        end_month: Optional[int] = None,
        page_index: int = 0,
        page_size: int = 25,
    ) -> Dict[str, Any]:
        """Return literature co-occurrence records mentioning a disease.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_id` (`str`): Disease identifier.
        - `additional_entity_ids` (`Optional[List[str]]`): Co-filter on additional entities.
        - `start_year` / `end_year` (`Optional[int]`): Restrict by publication year.
        - `start_month` / `end_month` (`Optional[int]`): Optional month filters.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Publications per page (default 25).

        **Returns**
        - `Dict[str, Any]`: `{"disease": {"literatureOcurrences": {"count": int, "stats": {"earliestPubDate": int}, "rows": [{"pmid": str, "pmcid": str, "publicationDate": str}, ...]}}}`.
        """
        graphql_query = """
        query DiseaseLiteratureOcurrences(
            $efoId: String!,
            $additionalIds: [String!],
            $startYear: Int,
            $startMonth: Int,
            $endYear: Int,
            $endMonth: Int,
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            disease(efoId: $efoId) {
                id
                name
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
                "efoId",
                efo_id,
                additional_entity_ids=additional_entity_ids,
                start_year=start_year,
                start_month=start_month,
                end_year=end_year,
                end_month=end_month,
                page_index=page_index,
                page_size=page_size,
            ),
        )

    async def get_disease_similar_entities(
        self,
        client: OpenTargetsClient,
        efo_id: str,
        threshold: Optional[float] = 0.5,
        size: int = 10,
        entity_names: Optional[List[str]] = None,
        additional_entity_ids: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Find semantically similar diseases based on PubMed embeddings.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_id` (`str`): Disease identifier.
        - `threshold` (`Optional[float]`): Minimum similarity score (0-1), default 0.5.
        - `size` (`int`): Maximum similar diseases to return (default 10, at most 500).
        - `entity_names` (`Optional[List[str]]`): Entity types to include; defaults to `["disease"]`.
        - `additional_entity_ids` (`Optional[List[str]]`): Additional entity IDs for similarity context.

        **Returns**
        - `Dict[str, Any]`: `{"disease": {"id": str, "name": str, "similarEntities": {"count": int, "rows": [{"score": float, "object": {"__typename": str, "id": str, ...}}, ...]}}}`.
          Disease objects carry `name`, `description` and `therapeuticAreas`;
          Target objects `approvedSymbol`; Drug objects `name`, `drugType` and
          `maximumClinicalStage`.
        """
        graphql_query = """
        query DiseaseSimilarEntities(
            $efoId: String!,
            $threshold: Float,
            $size: Int!,
            $entityNames: [String!],
            $additionalIds: [String!]
        ) {
            disease(efoId: $efoId) {
                id
                name
                similarEntities(
                    threshold: $threshold,
                    entityNames: $entityNames,
                    additionalIds: $additionalIds,
                    page: {index: 0, size: $size}
                ) {
                    count
                    rows {
                        score
                        object {
                            __typename
                            ... on Disease {
                                id
                                name
                                description
                                therapeuticAreas {
                                    id
                                    name
                                }
                            }
                            ... on Target {
                                id
                                approvedSymbol
                            }
                            ... on Drug {
                                id
                                name
                                drugType
                                maximumClinicalStage
                            }
                        }
                    }
                }
            }
        }
        """
        validated_size = validate_required_int(size, "size", maximum=MAX_PAGE_SIZE)
        variables = {
            "efoId": efo_id,
            "threshold": threshold,
            "size": validated_size,
            "entityNames": entity_names or ["disease"],
            "additionalIds": additional_entity_ids,
        }
        return await client._query(graphql_query, filter_none_values(variables))

    async def get_disease_phenotypes(
        self,
        client: OpenTargetsClient,
        efo_id: str,
        page_index: int = 0,
        page_size: int = 10
    ) -> Dict[str, Any]:
        """Fetch HPO phenotype annotations linked to a disease.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_id` (`str`): Disease identifier.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Number of phenotype rows to retrieve (default 10).

        **Returns**
        - `Dict[str, Any]`: Structure `{"disease": {"id": str, "name": str, "phenotypes": {"count": int, "rows": [{"phenotypeHPO": {...}, "phenotypeEFO": {...}, "evidence": [...]}, ...]}}}`.
        """
        graphql_query = """
        query DiseasePhenotypes($efoId: String!, $pageIndex: Int!, $pageSize: Int!) {
            disease(efoId: $efoId) {
                id
                name
                phenotypes(page: {index: $pageIndex, size: $pageSize}) { # Paginated DiseasePhenotype
                    count
                    rows { # DiseasePhenotype
                        phenotypeHPO { # OntologyTerm (HPO)
                            id
                            name
                            description
                        }
                        phenotypeEFO { # OntologyTerm (EFO, if available)
                            id
                            name
                        }
                        evidence { # DiseasePhenotypeEvidence (Array)
                            aspect 
                            bioCuration 
                            diseaseFromSource
                            diseaseFromSourceId
                            evidenceType 
                            frequency # Corrected: Now a String, not an object
                            # modifiers # Assuming modifiers is also a String or list of Strings based on schema
                            # onset # Assuming onset is also a String or list of Strings based on schema
                            # If modifiers and onset are objects, they need specific subfields.
                            # For now, let's assume they are simple strings if the API returns them as such.
                            # If they are objects, the API error would guide further correction.
                            # Based on schema, DiseasePhenotypeEvidence has:
                            # frequency: String (e.g. "HP:0040283")
                            # modifiers: [OntologyTerm!] (so this should be modifiers { id name })
                            # onset: [OntologyTerm!] (so this should be onset { id name })
                            modifiers { id name } # Corrected based on schema
                            onset { id name }     # Corrected based on schema
                            qualifierNot 
                            references 
                            resource 
                            sex
                        }
                    }
                }
            }
        }
        """
        return await client._query(graphql_query, {"efoId": efo_id, "pageIndex": page_index, "pageSize": page_size})
