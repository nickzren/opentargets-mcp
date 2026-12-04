# src/opentargets_mcp/tools/drug/identity.py
"""
Defines API methods and MCP tools related to a drug's identity and classification.
"""
from typing import Any, Dict, List, Optional
from ...queries import OpenTargetsClient
from ...utils import (
    add_legacy_drug_fields,
    linked_targets,
    select_fields,
)

class DrugIdentityApi:
    """
    Contains methods to query a drug's identity and cross-references.
    """
    async def get_drug_info(
        self,
        client: OpenTargetsClient,
        chembl_id: str,
        fields: Optional[List[str]] = None,
        compact: bool = False,
    ) -> Dict[str, Any]:
        """Fetch identity, indication, and mechanism data for a drug. Indication rows carry `clinicalReportCount`, which counts report records, not unique trials; use `graphql_query` for full reports. A widely tested drug has hundreds of indications (over 70 KB); pass `compact=True` for the 10 most advanced with the total, without synonyms and trade names.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client session.
        - `chembl_id` (`str`): Identifier such as `"CHEMBL1862"`.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.
        - `compact` (`bool`): Return 10 indications instead of up to 500, and omit `synonyms` and `tradeNames` (default False).

        **Returns**
        - `Dict[str, Any]`: `{ "drug": {"id": str, "name": str, "drugType": str, "isApproved": bool, "drugWarnings": {"count": int, "rows": [...]}, "mechanismsOfAction": {...}, "indications": {...}, "linkedTargets": {...}, ...} }`.
          Each mechanism's `curation` is `manual` (ChEMBL) or `electronic` (inferred upstream from trials and literature).
          `mechanismsOfAction` and `linkedTargets` are `null` when Open Targets records no mechanism for the drug.
          `indications.count` is the upstream total; `rows` holds the first 500, most advanced stage first
          (page through `get_drug_linked_diseases`). Indication rows carry `clinicalReportCount` instead of
          the report list; use `graphql_query` for full clinical reports.
        """
        graphql_query = """
        query DrugInfo($chemblId: String!, $indicationSize: Int!, $full: Boolean!) {
            drug(chemblId: $chemblId) {
                id
                name
                synonyms @include(if: $full) { label source }
                tradeNames @include(if: $full) { label source }
                drugType
                description
                maximumClinicalStage
                drugWarnings(page: {index: 0, size: 50}) {
                    count
                    rows {
                        warningType
                        toxicityClass
                    }
                }
                mechanismsOfAction {
                    rows {
                       mechanismOfAction
                       targetName
                       targets {
                           id
                           approvedSymbol
                           approvedName
                           biotype
                       }
                       actionType
                       curation
                       references {
                           source
                           ids
                           urls
                       }
                    }
                }
                indications(page: {index: 0, size: $indicationSize}) {
                    rows {
                        disease {
                            id
                            name
                            therapeuticAreas {id, name}
                        }
                        maxClinicalStage
                        clinicalReportCount
                    }
                    count
                }
            }
        }
        """
        result = await client._query(
            graphql_query,
            {
                "chemblId": chembl_id,
                "indicationSize": 10 if compact else 500,
                "full": not compact,
            },
        )
        drug = result.get("drug")
        if isinstance(drug, dict):
            add_legacy_drug_fields(drug)
            drug.setdefault(
                "linkedTargets", linked_targets(drug.get("mechanismsOfAction"))
            )
        return select_fields(result, fields)

    async def get_drug_cross_references(self, client: OpenTargetsClient, chembl_id: str) -> Dict[str, Any]:
        """Retrieve cross-database identifiers related to a drug.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `chembl_id` (`str`): Drug identifier.

        **Returns**
        - `Dict[str, Any]`: `{"drug": {"id": str, "name": str, "crossReferences": [{"source": str, "ids": [str, ...]}, ...], "parentMolecule": {...}, "childMolecules": [...]}}`.
        """
        graphql_query = """
        query DrugCrossReferences($chemblId: String!) {
            drug(chemblId: $chemblId) {
                id
                name
                synonyms { label source }
                crossReferences {
                    source
                    ids
                }
                parentMolecule {
                    id
                    name
                }
                childMolecules {
                    id
                    name
                    drugType
                }
            }
        }
        """
        return await client._query(graphql_query, {"chemblId": chembl_id})
