# src/opentargets_mcp/tools/drug/safety.py
"""
Defines API methods and MCP tools related to drug safety and pharmacovigilance.
"""
from typing import Any, Dict
from ...queries import OpenTargetsClient
from ...utils import add_legacy_drug_fields

class DrugSafetyApi:
    """
    Contains methods to query drug safety, warnings, and adverse events.
    """
    async def get_drug_adverse_events(
        self,
        client: OpenTargetsClient,
        chembl_id: str,
        page_index: int = 0,
        page_size: int = 10
    ) -> Dict[str, Any]:
        """Retrieve adverse event signals associated with a drug.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `chembl_id` (`str`): Drug identifier.
        - `page_index` (`int`): Zero-based adverse event page (default 0).
        - `page_size` (`int`): Number of events per page (default 10).

        **Returns**
        - `Dict[str, Any]`: `{"drug": {"id": str, "name": str, "adverseEvents": {"count": int, "stats": {"criticalValue": float}, "rows": [{"meddraCode": str, "name": str, "count": int, "logLR": float}, ...]}}}`; `adverseEvents` is `null` for a drug with no pharmacovigilance data.
        """
        graphql_query = """
        query DrugAdverseEvents($chemblId: String!, $pageIndex: Int!, $pageSize: Int!) {
            drug(chemblId: $chemblId) {
                id
                name
                adverseEvents(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    stats { criticalValue }
                    rows {
                        meddraCode
                        name
                        count
                        logLR
                    }
                }
            }
        }
        """
        return await client._query(graphql_query, {"chemblId": chembl_id, "pageIndex": page_index, "pageSize": page_size})

    async def get_drug_pharmacovigilance(self, client: OpenTargetsClient, chembl_id: str) -> Dict[str, Any]:
        """Summarise high-level pharmacovigilance data for a drug.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `chembl_id` (`str`): Drug identifier.

        **Returns**
        - `Dict[str, Any]`: `{"drug": {"id": str, "name": str, "isApproved": bool, "hasBeenWithdrawn": bool, "blackBoxWarning": bool, "adverseEvents": {...}}}`.
        """
        graphql_query = """
        query DrugPharmacovigilance($chemblId: String!) {
            drug(chemblId: $chemblId) {
                id
                name
                maximumClinicalStage
                drugWarnings(page: {index: 0, size: 50}) {
                    count
                    rows {
                        warningType
                        toxicityClass
                    }
                }
                adverseEvents(page: {index: 0, size: 20}) {
                     count
                     stats { criticalValue }
                     rows {
                         meddraCode,
                         name,
                         count,
                         logLR
                     }
                }
            }
        }
        """
        result = await client._query(graphql_query, {"chemblId": chembl_id})
        add_legacy_drug_fields(result.get("drug"))
        return result

    async def get_drug_pharmacogenomics(
        self,
        client: OpenTargetsClient,
        chembl_id: str,
        page_index: int = 0,
        page_size: int = 10,
    ) -> Dict[str, Any]:
        """Retrieve pharmacogenomics data linking genetic variants to drug response.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `chembl_id` (`str`): Drug identifier.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Number of rows per page (default 10).

        **Returns**
        - `Dict[str, Any]`: `{"drug": {"id": str, "name": str, "pharmacogenomics": {"count": int, "rows": [...]}}}`.
        """
        graphql_query = """
        query DrugPharmacogenomics($chemblId: String!, $pageIndex: Int!, $pageSize: Int!) {
            drug(chemblId: $chemblId) {
                id
                name
                pharmacogenomics(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows {
                        variantId
                        variantRsId
                        genotype
                        genotypeId
                        genotypeAnnotationText
                        phenotypeText
                        phenotypeFromSourceId
                        pgxCategory
                        evidenceLevel
                        datasourceId
                        studyId
                        literature
                        isDirectTarget
                        targetFromSourceId
                        target {
                            id
                            approvedSymbol
                        }
                        variantFunctionalConsequence {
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
            {"chemblId": chembl_id, "pageIndex": page_index, "pageSize": page_size},
        )

    async def get_drug_warnings(self, client: OpenTargetsClient, chembl_id: str) -> Dict[str, Any]:
        """Fetch detailed regulatory warnings, including withdrawals and boxed labels.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `chembl_id` (`str`): Drug identifier.

        **Returns**
        - `Dict[str, Any]`: `{"drug": {"id": str, "name": str, "hasBeenWithdrawn": bool, "blackBoxWarning": bool, "drugWarnings": {"count": int, "rows": [{"warningType": str, "description": str, "toxicityClass": str, "country": str, "year": int, "references": [...], ...}]}}}`.
        """
        graphql_query = """
        query DrugWarnings($chemblId: String!) {
            drug(chemblId: $chemblId) {
                id
                name
                maximumClinicalStage
                drugWarnings(page: {index: 0, size: 500}) {
                    count
                    rows {
                        warningType
                        description
                        toxicityClass
                        country
                        year
                        efoId
                        efoTerm
                        efoIdForWarningClass
                        references {
                            id
                            source
                            url
                        }
                        chemblIds
                    }
                }
            }
        }
        """
        result = await client._query(graphql_query, {"chemblId": chembl_id})
        add_legacy_drug_fields(result.get("drug"))
        return result
