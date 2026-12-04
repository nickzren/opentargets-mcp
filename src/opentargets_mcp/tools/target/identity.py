# src/opentargets_mcp/tools/target/identity.py
"""
Defines API methods and MCP tools related to a target's identity and classification.
"""
from typing import Any, Dict, List, Optional
from ...queries import OpenTargetsClient
from ...utils import select_fields

class TargetIdentityApi:
    """
    Contains methods to query a target's identity, classification, and cross-references.
    """
    async def get_target_info(
        self,
        client: OpenTargetsClient,
        ensembl_id: str,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve core identity details for a target gene.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier (`"ENSG..."`).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "approvedName": str, "biotype": str, "functionDescriptions": [...], "synonyms": [...], "genomicLocation": {...}, "proteinIds": [...]}}`.
        """
        graphql_query = """
        query TargetInfo($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                approvedName
                biotype
                functionDescriptions
                synonyms { label, source }
                genomicLocation { chromosome, start, end, strand }
                proteinIds { id, source }
            }
        }
        """
        result = await client._query(graphql_query, {"ensemblId": ensembl_id})
        return select_fields(result, fields)

    async def get_target_class(self, client: OpenTargetsClient, ensembl_id: str) -> Dict[str, Any]:
        """Return ChEMBL target class annotations for a gene.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "targetClass": [{"id": str, "label": str, "level": int}, ...]}}`.
        """
        graphql_query = """
        query TargetClass($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                targetClass {
                    id
                    label
                    level
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})

    async def get_target_alternative_genes(self, client: OpenTargetsClient, ensembl_id: str) -> Dict[str, Any]:
        """List alternate gene symbols and database cross-references for a target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `ensembl_id` (`str`): Target identifier.

        **Returns**
        - `Dict[str, Any]`: `{"target": {"id": str, "approvedSymbol": str, "alternativeGenes": [str, ...], "transcriptIds": [str, ...], "dbXrefs": [{"id": str, "source": str}, ...]}}`.
        """
        graphql_query = """
        query TargetAlternativeGenes($ensemblId: String!) {
            target(ensemblId: $ensemblId) {
                id
                approvedSymbol
                alternativeGenes
                transcriptIds
                dbXrefs {
                    id
                    source
                }
            }
        }
        """
        return await client._query(graphql_query, {"ensemblId": ensembl_id})
