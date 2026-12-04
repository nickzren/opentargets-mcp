# src/opentargets_mcp/tools/target/safety.py
"""
Defines API methods and MCP tools related to target safety and tractability.
"""
from typing import Any, Dict
from ...queries import OpenTargetsClient

class TargetSafetyApi:
    """
    Contains methods to query target safety, tractability, and chemical probes.
    """
    async def get_target_safety_information(self, client: OpenTargetsClient, ensembl_id: str) -> Dict[str, Any]:
        """Retrieve documented safety liabilities for a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "safetyLiabilities": [{"event": str, "eventId": str, "effects": [{"direction": str, "dosing": str}], "datasource": str}, ...]}}`.
        """
        graphql_query = """
        query TargetSafety($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                safetyLiabilities {
                    event
                    eventId
                    effects {
                        direction
                        dosing
                    }
                    datasource
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_tractability(self, client: OpenTargetsClient, ensembl_id: str) -> Dict[str, Any]:
        """Return tractability assessments across modalities for a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "tractability": [{"modality": str, "value": float, "label": str}, ...]}}`.
        """
        graphql_query = """
        query TargetTractability($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                tractability {
                    modality
                    value
                    label
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_chemical_probes(self, client: OpenTargetsClient, ensembl_id: str) -> Dict[str, Any]:
        """List available chemical probes and their quality metrics.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "chemicalProbes": [{"id": str, "isHighQuality": bool, "probesDrugsScore": float, ...}], ...}}`.
        """
        graphql_query = """
        query TargetChemicalProbes($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                chemicalProbes {
                    id
                    control
                    drugId
                    isHighQuality
                    mechanismOfAction
                    origin
                    probesDrugsScore
                    scoreInCells
                    scoreInOrganisms
                    targetFromSourceId
                    urls { niceName, url }
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_prioritization(self, client: OpenTargetsClient, ensembl_id: str) -> Dict[str, Any]:
        """Return target prioritisation scores compiled across data sources.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "prioritisation": {"items": [{"key": str, "value": str}, ...]}}}`.
        """
        graphql_query = """
        query TargetPrioritisation($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                prioritisation {
                    items {
                        key
                        value
                    }
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})
