# src/opentargets_mcp/tools/study.py
"""
Defines API methods and MCP tools related to 'Study' entities in Open Targets.
"""
from typing import Any, Dict, List, Optional
from ..exceptions import ValidationError
from ..queries import OpenTargetsClient
from ..utils import select_fields

class StudyApi:
    """
    Contains methods to query study-specific data from the Open Targets GraphQL API.
    """

    async def get_study_info(
        self,
        client: OpenTargetsClient,
        study_id: str,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve metadata and cohort details for a GWAS study.

        **When to use**
        - Confirm study attributes (trait, cohorts, publication) before analysing loci
        - Provide study summaries in conversational responses
        - Access LD population structure and QC fields for deeper analysis

        **When not to use**
        - Listing studies for a disease (use `get_studies_by_disease`)
        - Obtaining credible sets or loci (use `get_study_credible_sets`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `study_id` (`str`): Study identifier such as `"GCST90002357"`.
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"study": {"id": str, "studyType": str, "traitFromSource": str, "publicationTitle": str, "nSamples": int, ...}}`.

        **Errors**
        - GraphQL/network exceptions propagate via the client.

        **Example**
        ```python
        study_api = StudyApi()
        study = await study_api.get_study_info(client, "GCST90002357")
        print(study["study"]["traitFromSource"])
        ```
        """
        graphql_query = """
        query StudyInfo($studyId: String!) {
            study(studyId: $studyId) {
                id
                studyType
                projectId
                traitFromSource
                condition
                pubmedId
                publicationTitle
                publicationJournal
                publicationFirstAuthor
                publicationDate
                cohorts
                hasSumstats
                summarystatsLocation
                initialSampleSize
                nSamples
                nCases
                nControls
                analysisFlags
                qualityControls
                ldPopulationStructure {
                    ldPopulation
                    relativeSampleSize
                }
                discoverySamples {
                    ancestry
                    sampleSize
                }
                replicationSamples {
                    ancestry
                    sampleSize
                }
                sumstatQCValues: SumstatQCValues {
                    QCCheckName
                    QCCheckValue
                }
                target {
                    id
                    approvedSymbol
                }
                biosample {
                    biosampleId
                    biosampleName
                    description
                }
                diseases {
                    id
                    name
                    therapeuticAreas {
                        id
                        name
                    }
                }
                backgroundTraits {
                    id
                    name
                }
            }
        }
        """
        result = await client._query(graphql_query, {"studyId": study_id})
        return select_fields(result, fields)

    async def get_studies_by_disease(
        self,
        client: OpenTargetsClient,
        disease_ids: List[str],
        enable_indirect: bool = False,
        study_id: Optional[str] = None,
        page_index: int = 0,
        page_size: int = 10,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """List studies linked to one or more diseases.

        **When to use**
        - Find GWAS or other studies relevant to a disease programme
        - Filter by code-reported indirect associations (via `enable_indirect`)
        - Combine pagination with user prompts to explore multiple pages

        **When not to use**
        - Fetching detailed study metadata (use `get_study_info`)
        - Investigating credible sets or loci (use `get_study_credible_sets`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `disease_ids` (`List[str]`): One or more EFO/MONDO IDs.
        - `enable_indirect` (`bool`): Include indirectly associated studies (default `False`).
        - `study_id` (`Optional[str]`): Restrict to a specific study if provided.
        - `page_index` (`int`): Zero-based page index (default 0).
        - `page_size` (`int`): Number of study rows per page (default 10).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"studies": {"count": int, "rows": [{"id": str, "traitFromSource": str, "nSamples": int, ...}, ...]}}`.

        **Errors**
        - GraphQL/network exceptions bubble up from the client.

        **Example**
        ```python
        study_api = StudyApi()
        studies = await study_api.get_studies_by_disease(client, ["MONDO_0005300"], page_size=5)
        print([row["id"] for row in studies["studies"]["rows"]])
        ```
        """
        graphql_query = """
        query StudiesByDisease(
            $diseaseIds: [String!],
            $enableIndirect: Boolean!,
            $studyIds: [String!],
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            studies(
                diseaseIds: $diseaseIds,
                enableIndirect: $enableIndirect,
                studyIds: $studyIds,
                page: {index: $pageIndex, size: $pageSize}
            ) {
                count
                rows {
                    id
                    studyType
                    traitFromSource
                    pubmedId
                    publicationFirstAuthor
                    publicationDate
                    nSamples
                    nCases
                    nControls
                    cohorts
                    analysisFlags
                    diseases {
                        id
                        name
                    }
                    target {
                        id
                        approvedSymbol
                    }
                }
            }
        }
        """
        variables: Dict[str, Any] = {
            "diseaseIds": disease_ids,
            "enableIndirect": enable_indirect,
            "pageIndex": page_index,
            "pageSize": page_size,
        }
        if study_id is not None:
            variables["studyIds"] = [study_id]
        result = await client._query(graphql_query, variables)
        return select_fields(result, fields)

    async def get_study_credible_sets(
        self,
        client: OpenTargetsClient,
        study_id: str,
        page_index: int = 0,
        page_size: int = 10,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Retrieve fine-mapped credible sets for a study.

        **When to use**
        - Examine loci from fine-mapping analyses with posterior probabilities
        - Provide result tables that include variant-level annotations
        - Fetch high-confidence intervals before prioritising causal variants

        **When not to use**
        - Accessing a single locus by ID (use `get_credible_set_by_id`)
        - Reviewing study metadata alone (use `get_study_info`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `study_id` (`str`): Study identifier.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Number of credible set rows per page (default 10).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"study": {"id": str, "credibleSets": {"count": int, "rows": [{"credibleSetId": str, "confidence": int, "leadVariant": {...}, "locus": {...}}, ...]}}}`.
          `confidence` runs from 1 (PICS from a top hit) to 4 (SuSiE with in-sample LD); `logBayesFactor` is a natural log.
          Credible set IDs change between Open Targets releases.

        **Errors**
        - GraphQL/network exceptions propagate via the client.

        **Example**
        ```python
        study_api = StudyApi()
        credible = await study_api.get_study_credible_sets(client, "GCST90002357", page_size=3)
        print(credible["study"]["credibleSets"]["rows"][0]["credibleSetId"])
        ```
        """
        graphql_query = """
        query StudyCredibleSets($studyId: String!, $pageIndex: Int!, $pageSize: Int!) {
            study(studyId: $studyId) {
                id
                studyType
                traitFromSource
                credibleSets(page: {index: $pageIndex, size: $pageSize}) {
                    count
                    rows {
                        credibleSetId
                        studyId
                        chromosome
                        leadPosition
                        locusStart
                        locusEnd
                        logBayesFactor
                        fineMappingMethod
                        purityMeanR2
                        purityMinR2
                        leadBeta
                        leadStandardError
                        leadPValueMantissa
                        leadPValueExponent
                        leadEffectAlleleFrequency
                        confidence
                        leadVariant {
                            id: variantId
                            rsIds
                            referenceAllele
                            alternateAllele
                        }
                        locus(page: {index: 0, size: 5}) {
                            count
                            rows {
                                posteriorProbability
                                logBayesFactor
                                pValueMantissa
                                pValueExponent
                                reportedBeta
                                reportedStandardError
                                r2Overall
                                variant {
                                    id: variantId
                                    rsIds
                                }
                            }
                        }
                    }
                }
            }
        }
        """
        result = await client._query(
            graphql_query,
            {"studyId": study_id, "pageIndex": page_index, "pageSize": page_size},
        )
        return select_fields(result, fields)

    async def get_credible_set_by_id(self, client: OpenTargetsClient, credible_set_id: str) -> Dict[str, Any]:
        """Fetch detailed information for a specific credible set.

        **When to use**
        - Drill into a single credible set returned from pagination results
        - Examine locus-level variant posterior probabilities and L2G predictions
        - Present publication context and variant consequences for a locus

        **When not to use**
        - Listing multiple loci (use `get_study_credible_sets`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `credible_set_id` (`str`): `credibleSetId` from credible-set results, such as `"f238aa70f580318463983b7b351e6a39"`. IDs change between Open Targets releases.

        **Returns**
        - `Dict[str, Any]`: `{"credibleSet": {"credibleSetId": str, "studyId": str, "confidence": int, "leadVariant": {...}, "l2GPredictions": {...}, ...}}`; `{"credibleSet": null}` for an unknown ID.
          For a molecular QTL credible set the gene is `study.target`.

        **Errors**
        - GraphQL/network exceptions bubble up.

        **Example**
        ```python
        study_api = StudyApi()
        locus = await study_api.get_credible_set_by_id(client, "f238aa70f580318463983b7b351e6a39")
        print(locus["credibleSet"]["leadVariant"]["id"])
        ```
        """
        graphql_query = """
        query CredibleSetById($credibleSetId: String!) {
            credibleSet(credibleSetId: $credibleSetId) {
                credibleSetId
                studyId
                studyType
                chromosome
                leadPosition
                locusStart
                locusEnd
                logBayesFactor
                fineMappingMethod
                confidence
                purityMeanR2
                purityMinR2
                leadBeta
                leadStandardError
                leadPValueMantissa
                leadPValueExponent
                leadEffectAlleleFrequency
                isTransQtl
                study {
                    id
                    traitFromSource
                    pubmedId
                    publicationFirstAuthor
                    target {
                        id
                        approvedSymbol
                    }
                }
                leadVariant {
                    id: variantId
                    rsIds
                    referenceAllele
                    alternateAllele
                    mostSevereConsequence {
                        id
                        label
                    }
                }
                l2GPredictions(page: {index: 0, size: 10}) {
                    count
                    rows {
                        credibleSetId
                        score
                        shapBaseValue
                        target {
                            id
                            approvedSymbol
                        }
                        features {
                            name
                            value
                            shapValue
                        }
                    }
                }
            }
        }
        """
        return await client._query(graphql_query, {"credibleSetId": credible_set_id})

    async def get_credible_set_colocalisation(
        self,
        client: OpenTargetsClient,
        credible_set_id: str,
        page_index: int = 0,
        page_size: int = 10
    ) -> Dict[str, Any]:
        """Retrieve colocalisation results for a credible set.

        **When to use**
        - Identify GWAS-GWAS or GWAS-molQTL overlapping credible sets
        - Find shared causal variants between traits using COLOC or eCAVIAR methods
        - Prioritise causal genes by linking GWAS signals to eQTL/pQTL evidence

        **When not to use**
        - Fetching credible set metadata without colocalisation (use `get_credible_set_by_id`)
        - Listing all credible sets for a study (use `get_study_credible_sets`)

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `credible_set_id` (`str`): `credibleSetId` from credible-set results.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Number of colocalisation rows per page (default 10).

        **Returns**
        - `Dict[str, Any]`: `{"credibleSet": {"credibleSetId": str, "colocalisation": {"count": int, "rows": [{"colocalisationMethod": str, "h4": float, "otherCredibleSet": {...}}, ...]}}}`, across every study type.

        **Errors**
        - GraphQL/network exceptions bubble up.

        **Example**
        ```python
        study_api = StudyApi()
        coloc = await study_api.get_credible_set_colocalisation(client, "f238aa70f580318463983b7b351e6a39")
        for row in coloc["credibleSet"]["colocalisation"]["rows"]:
            print(row["colocalisationMethod"], row["h4"])
        ```
        """
        graphql_query = """
        query CredibleSetColocalisation($credibleSetId: String!, $pageIndex: Int!, $pageSize: Int!) {
            credibleSet(credibleSetId: $credibleSetId) {
                credibleSetId
                studyId
                studyType
                chromosome
                leadPosition
                leadVariant {
                    id: variantId
                    rsIds
                }
                study {
                    id
                    traitFromSource
                }
                colocalisation(
                    filter: {studyTypes: [gwas, eqtl, pqtl, sqtl, tuqtl, sceqtl, scpqtl, scsqtl, sctuqtl]},
                    page: {index: $pageIndex, size: $pageSize}
                ) {
                    count
                    rows {
                        credibleSetId
                        rightStudyType
                        chromosome
                        colocalisationMethod
                        numberColocalisingVariants
                        h3
                        h4
                        clpp
                        betaRatioSignAverage
                        otherCredibleSet {
                            credibleSetId
                            studyId
                            studyType
                            leadVariant {
                                id: variantId
                                rsIds
                            }
                            study {
                                id
                                traitFromSource
                                target {
                                    id
                                    approvedSymbol
                                }
                                biosample {
                                    biosampleId
                                    biosampleName
                                }
                            }
                        }
                    }
                }
            }
        }
        """
        return await client._query(graphql_query, {
            "credibleSetId": credible_set_id,
            "pageIndex": page_index,
            "pageSize": page_size
        })

    async def get_credible_sets(
        self,
        client: OpenTargetsClient,
        credible_set_ids: Optional[List[str]] = None,
        study_ids: Optional[List[str]] = None,
        variant_ids: Optional[List[str]] = None,
        study_types: Optional[List[str]] = None,
        regions: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 10,
        fields: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Look up credible sets by ID, or list them for one study or one variant.

        **When to use**
        - Fetch several credible sets by `credibleSetId` in one call
        - List the credible sets of one study, or those containing one variant
        - Filter a variant's credible sets by study type (gwas, eqtl, pqtl, sqtl, tuqtl, sceqtl)

        **When not to use**
        - Fetching a single credible set with its L2G predictions (use `get_credible_set_by_id`)
        - Positional searches: the Open Targets API no longer filters credible sets by region

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `credible_set_ids` (`Optional[List[str]]`): Credible set IDs to fetch.
        - `study_ids` (`Optional[List[str]]`): One study whose credible sets to list.
        - `variant_ids` (`Optional[List[str]]`): One variant whose credible sets to list.
        - `study_types` (`Optional[List[str]]`): With `variant_ids`, keep these study types (e.g., `["gwas", "eqtl"]`).
        - `regions` (`Optional[List[str]]`): No longer supported; raises `ValidationError` if set.
        - `page_index` (`int`): Zero-based page (default 0).
        - `page_size` (`int`): Number of rows per page (default 10).
        - `fields` (`Optional[List[str]]`): Optional dot-paths to filter the response payload.

        **Returns**
        - `Dict[str, Any]`: `{"credibleSets": {"count": int, "rows": [{"credibleSetId": str, "studyId": str, "leadVariant": {...}, ...}]}}`;
          `{"credibleSets": null}` for an unknown study or variant.

        **Errors**
        - `ValidationError` unless exactly one of `credible_set_ids`, `study_ids` (one ID) or
          `variant_ids` (one ID) is given, or if `study_types` is set without `variant_ids`:
          the Open Targets API offers no other credible-set filters.
        - GraphQL/network exceptions propagate.

        **Example**
        ```python
        study_api = StudyApi()
        # Find all eQTL credible sets for a variant
        results = await study_api.get_credible_sets(
            client,
            variant_ids=["1_154453788_C_T"],
            study_types=["eqtl"]
        )
        print(results["credibleSets"]["count"])
        ```
        """
        graphql_query = """
        query CredibleSets(
            $credibleSetIds: [String!]!,
            $studyId: String!,
            $variantId: String!,
            $studyTypes: [StudyType!],
            $byIds: Boolean!,
            $byStudy: Boolean!,
            $byVariant: Boolean!,
            $pageIndex: Int!,
            $pageSize: Int!
        ) {
            credibleSets(
                credibleSetIds: $credibleSetIds,
                page: {index: $pageIndex, size: $pageSize}
            ) @include(if: $byIds) {
                ...CredibleSetRows
            }
            study(studyId: $studyId) @include(if: $byStudy) {
                credibleSets(page: {index: $pageIndex, size: $pageSize}) {
                    ...CredibleSetRows
                }
            }
            variant(variantId: $variantId) @include(if: $byVariant) {
                credibleSets(
                    filter: {studyTypes: $studyTypes},
                    page: {index: $pageIndex, size: $pageSize}
                ) {
                    ...CredibleSetRows
                }
            }
        }

        fragment CredibleSetRows on CredibleSetPage {
            count
            rows {
                credibleSetId
                studyId
                studyType
                chromosome
                leadPosition
                locusStart
                locusEnd
                leadBeta
                leadPValueMantissa
                leadPValueExponent
                leadStandardError
                logBayesFactor
                fineMappingMethod
                confidence
                purityMeanR2
                purityMinR2
                leadEffectAlleleFrequency
                leadSampleSize
                qualityControls
                leadVariant {
                    id: variantId
                    rsIds
                    chromosome
                    position
                }
                study {
                    id
                    traitFromSource
                    studyType
                    pubmedId
                    publicationFirstAuthor
                    target {
                        id
                        approvedSymbol
                    }
                }
            }
        }
        """
        if regions:
            raise ValidationError(
                "regions is no longer supported: the Open Targets API does not filter "
                "credible sets by region. Pass variant_ids, study_ids or credible_set_ids."
            )
        selectors = {
            "credible_set_ids": credible_set_ids,
            "study_ids": study_ids,
            "variant_ids": variant_ids,
        }
        given = [name for name, ids in selectors.items() if ids]
        if len(given) != 1:
            raise ValidationError(
                "Pass exactly one of credible_set_ids, study_ids or variant_ids; "
                "the Open Targets API cannot combine them."
            )
        selector = given[0]
        if selector != "credible_set_ids" and len(selectors[selector]) != 1:
            raise ValidationError(
                f"{selector} takes one ID per call; the Open Targets API lists credible "
                "sets for a single study or variant."
            )
        if study_types and selector != "variant_ids":
            raise ValidationError("study_types only filters a variant's credible sets (variant_ids).")

        variables: Dict[str, Any] = {
            "credibleSetIds": credible_set_ids or [],
            "studyId": (study_ids or [""])[0],
            "variantId": (variant_ids or [""])[0],
            "studyTypes": study_types,
            "byIds": selector == "credible_set_ids",
            "byStudy": selector == "study_ids",
            "byVariant": selector == "variant_ids",
            "pageIndex": page_index,
            "pageSize": page_size,
        }
        result = await client._query(graphql_query, variables)
        if selector != "credible_set_ids":
            parent = result.get("study" if selector == "study_ids" else "variant")
            result = {"credibleSets": (parent or {}).get("credibleSets")}
        return select_fields(result, fields)
