# src/opentargets_mcp/tools/meta.py
"""
Defines API methods and MCP tools for metadata and utility functions in Open Targets.
"""
from typing import Any, Dict, List, Optional
from ..queries import OpenTargetsClient
from ..utils import add_legacy_drug_fields


async def _query_rows(
    client: OpenTargetsClient,
    graphql_query: str,
    root: str,
    ids_variable: str,
    ids: List[str],
) -> Dict[str, Any]:
    """Run a batch query sized to return every requested ID, as a plain list."""
    result = await client._query(
        graphql_query, {ids_variable: ids, "size": max(len(ids), 1)}
    )
    page = result.get(root)
    if isinstance(page, dict):
        result[root] = page.get("rows")
    return result


class MetaApi:
    """
    Contains methods for metadata and utility queries.
    """

    async def get_api_metadata(self, client: OpenTargetsClient) -> Dict[str, Any]:
        """Return Open Targets Platform release metadata.

        **Parameters**
        - `client` (`OpenTargetsClient`): Asynchronous GraphQL client configured for the Open Targets Platform.

        **Returns**
        - `Dict[str, Any]`: GraphQL payload shaped as `{"meta": {"name": str, "product": str, "apiVersion": {"year": str, "month": str, "revision": str}, "dataVersion": {"year": str, "month": str, "revision": str}}}`.
        """
        graphql_query = """
        query ApiMetadata {
            meta {
                name
                product
                apiVersion {
                    year
                    month
                    revision
                }
                dataVersion {
                    year
                    month
                    revision
                }
            }
        }
        """
        return await client._query(graphql_query)

    async def get_association_datasources(self, client: OpenTargetsClient) -> Dict[str, Any]:
        """List sources contributing target–disease association evidence.

        **Parameters**
        - `client` (`OpenTargetsClient`): Active GraphQL client session.

        **Returns**
        - `Dict[str, Any]`: Payload shaped as `{"associationDatasources": [{"datasource": str, "datatype": str}, ...]}`.
        """
        graphql_query = """
        query AssociationDatasources {
            associationDatasources {
                datasource
                datatype
            }
        }
        """
        return await client._query(graphql_query)

    async def get_interaction_resources(self, client: OpenTargetsClient) -> Dict[str, Any]:
        """Enumerate interaction databases integrated into Open Targets.

        **Parameters**
        - `client` (`OpenTargetsClient`): Active GraphQL transport.

        **Returns**
        - `Dict[str, Any]`: Structure `{"interactionResources": [{"sourceDatabase": str, "databaseVersion": str}, ...]}`.
        """
        graphql_query = """
        query InteractionResources {
            interactionResources {
                sourceDatabase
                databaseVersion
            }
        }
        """
        return await client._query(graphql_query)

    async def get_targets_batch(
        self,
        client: OpenTargetsClient,
        ensembl_ids: List[str],
    ) -> Dict[str, Any]:
        """Retrieve multiple targets in a single request.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_ids` (`List[str]`): List of Ensembl IDs (e.g., `["ENSG00000157764", "ENSG00000146648"]`).

        **Returns**
        - `Dict[str, Any]`: `{"targets": [{"id": str, "approvedSymbol": str, "approvedName": str, ...}, ...]}`.
        """
        graphql_query = """
        query TargetsBatch($ensemblIds: [String!]!, $size: Int!) {
            targets(ensemblIds: $ensemblIds, page: {index: 0, size: $size}) {
                rows {
                    id
                    approvedSymbol
                    approvedName
                    biotype
                    functionDescriptions
                    genomicLocation {
                        chromosome
                        start
                        end
                        strand
                    }
                    proteinIds {
                        id
                        source
                    }
                }
            }
        }
        """
        return await _query_rows(client, graphql_query, "targets", "ensemblIds", ensembl_ids)

    async def get_diseases_batch(
        self,
        client: OpenTargetsClient,
        efo_ids: List[str],
    ) -> Dict[str, Any]:
        """Retrieve multiple diseases in a single request.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `efo_ids` (`List[str]`): Disease IDs, mostly MONDO since EFO 3.88 (e.g., `["MONDO_0004979", "MONDO_0005105"]`).

        **Returns**
        - `Dict[str, Any]`: `{"diseases": [{"id": str, "name": str, "description": str, ...}, ...]}`.
        """
        graphql_query = """
        query DiseasesBatch($efoIds: [String!]!, $size: Int!) {
            diseases(efoIds: $efoIds, page: {index: 0, size: $size}) {
                rows {
                    id
                    name
                    description
                    therapeuticAreas {
                        id
                        name
                    }
                    synonyms {
                        relation
                        terms
                    }
                    dbXRefs
                }
            }
        }
        """
        return await _query_rows(client, graphql_query, "diseases", "efoIds", efo_ids)

    async def get_drugs_batch(
        self,
        client: OpenTargetsClient,
        chembl_ids: List[str],
    ) -> Dict[str, Any]:
        """Retrieve multiple drugs in a single request.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `chembl_ids` (`List[str]`): List of ChEMBL IDs (e.g., `["CHEMBL1201583", "CHEMBL3308093"]`).

        **Returns**
        - `Dict[str, Any]`: `{"drugs": [{"id": str, "name": str, "drugType": str, "drugWarnings": {"count": int, "rows": [...]}, ...}, ...]}`.
        """
        graphql_query = """
        query DrugsBatch($chemblIds: [String!]!, $size: Int!) {
            drugs(chemblIds: $chemblIds, page: {index: 0, size: $size}) {
                rows {
                    id
                    name
                    drugType
                    description
                    maximumClinicalStage
                    drugWarnings(page: {index: 0, size: 20}) {
                        count
                        rows {
                            warningType
                            toxicityClass
                        }
                    }
                    synonyms { label source }
                    tradeNames { label source }
                }
            }
        }
        """
        result = await _query_rows(client, graphql_query, "drugs", "chemblIds", chembl_ids)
        for drug in result.get("drugs") or []:
            add_legacy_drug_fields(drug)
        return result

    async def map_ids(
        self,
        client: OpenTargetsClient,
        query_terms: List[str],
        entity_names: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Map free-text terms to canonical Open Targets identifiers.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `query_terms` (`List[str]`): One or more free-text values such as `["BRAF", "melanoma", "rs12345"]`.
        - `entity_names` (`Optional[List[str]]`): Optional subset of entity types (`"target"`, `"disease"`, `"drug"`, `"variant"`, `"study"`) to consider; defaults to all five.

        **Returns**
        - `Dict[str, Any]`: GraphQL response `{"mapIds": {"total": int, "mappings": [...], "aggregations": {...}}}` where each mapping includes candidate hits with scores and entity metadata.
        """
        graphql_query = """
        query MapIds($queryTerms: [String!]!, $entityNames: [EntityType!]) {
            mapIds(queryTerms: $queryTerms, entityNames: $entityNames) {
                total
                mappings {
                    term
                    hits {
                        id
                        name
                        entity
                        category
                        multiplier
                        prefixes
                        score
                        object {
                            __typename
                            ... on Target {
                                id
                                approvedSymbol
                                approvedName
                            }
                            ... on Disease {
                                id
                                name
                                description
                            }
                            ... on Drug {
                                id
                                name
                                drugType
                            }
                            ... on Variant {
                                id: variantId
                                chromosome
                                position
                                rsIds
                            }
                            ... on Study {
                                id
                                studyType
                                traitFromSource
                            }
                        }
                    }
                }
                aggregations {
                    total
                    entities {
                        name
                        total
                        categories {
                            name
                            total
                        }
                    }
                }
            }
        }
        """
        variables = {
            "queryTerms": query_terms,
            "entityNames": entity_names if entity_names else ["target", "disease", "drug", "variant", "study"]
        }
        return await client._query(graphql_query, variables)
