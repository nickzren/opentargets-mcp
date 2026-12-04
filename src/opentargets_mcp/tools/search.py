# src/opentargets_mcp/tools/search.py
"""
Defines API methods and MCP tools related to general search functionalities
across multiple entity types in Open Targets.
"""
from typing import Any, Dict, List, Optional
import logging
from ..exceptions import ValidationError
from ..queries import OpenTargetsClient
from ..utils import MAX_PAGE_SIZE, filter_none_values, validate_required_int

logger = logging.getLogger(__name__)

try:
    from thefuzz import process as fuzzy_process
except ImportError:
    fuzzy_process = None


class SearchApi:
    """
    Contains methods for searching entities with intelligent resolution,
    autocomplete, and other search-related functionalities.
    """

    def __init__(self):
        self.fuzzy_process = fuzzy_process
        if not self.fuzzy_process:
            logger.warning(
                "'thefuzz' library not found. Suggestions will not work. Please install it with 'pip install thefuzz python-Levenshtein'."
            )

    async def _search_direct(
        self,
        client: OpenTargetsClient,
        query_string: str,
        entity_names: Optional[List[str]],
        page_index: int,
        page_size: int,
    ) -> Dict[str, Any]:
        """A private helper method for a direct, simple search."""
        graphql_query = """
        query SearchEntities($queryString: String!, $entityNames: [EntityType!], $pageIndex: Int!, $pageSize: Int!) {
            search(
                queryString: $queryString,
                entityNames: $entityNames,
                page: {index: $pageIndex, size: $pageSize}
            ) {
                total
                hits {
                    id
                    entity
                    name
                    description
                    score
                    highlights
                    object {
                        __typename
                        ... on Target { id, approvedSymbol, approvedName, biotype }
                        ... on Disease { id, name, description, therapeuticAreas { id, name } }
                        ... on Drug { id, name, drugType, maximumClinicalStage }
                        ... on Variant { id: variantId, chromosome, position, rsIds }
                        ... on Study { id, studyType, traitFromSource }
                    }
                }
            }
        }
        """
        variables = {
            "queryString": query_string,
            "entityNames": (
                entity_names
                if entity_names
                else ["target", "disease", "drug", "variant", "study"]
            ),
            "pageIndex": page_index,
            "pageSize": page_size,
        }
        return await client._query(graphql_query, variables)

    @staticmethod
    def _attach_search_triples(payload: Dict[str, Any]) -> Dict[str, Any]:
        """Attach a compact `{id, entity, name}` list for easy downstream use."""
        search = payload.get("search")
        if not isinstance(search, dict):
            return payload

        hits = search.get("hits") or []
        triples = []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            triples.append(
                {
                    "id": hit.get("id"),
                    "entity": hit.get("entity"),
                    "name": hit.get("name"),
                }
            )

        search["triples"] = triples
        return payload

    async def search_entities(
        self,
        client: OpenTargetsClient,
        query_string: str,
        entity_names: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 10,
    ) -> Dict[str, Any]:
        """Search Open Targets entities and resolve synonyms to canonical IDs.

        **Parameters**
        - `client` (`OpenTargetsClient`): Configured GraphQL client.
        - `query_string` (`str`): Free-text term such as `"BRAF"` or `"melanoma"`.
        - `entity_names` (`Optional[List[str]]`): Restrict the search to `["target"]`, `["disease"]`, `["drug"]`, or any combination; defaults to all.
        - `page_index` (`int`): Zero-based page to return; use for pagination in large result sets.
        - `page_size` (`int`): Number of hits per page (1–20 recommended; hard limit 100).

        **Returns**
        - `Dict[str, Any]`: Response structured as `{"search": {"total": int, "hits": [...], "triples": [{"id": str, "entity": str, "name": str}, ...]}}`.
        """
        direct_results = await self._search_direct(
            client, query_string, entity_names, page_index, page_size
        )
        return self._attach_search_triples(direct_results)

    async def search_suggestions(
        self,
        client: OpenTargetsClient,
        query_prefix: str,
        entity_names: Optional[List[str]] = None,
        max_suggestions: int = 10,
    ) -> Dict[str, Any]:
        """Return autocomplete suggestions for partially typed queries.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client used to fetch candidate hits.
        - `query_prefix` (`str`): Partial term with at least three characters.
        - `entity_names` (`Optional[List[str]]`): Limit suggestions to specific entity types; defaults to all.
        - `max_suggestions` (`int`): Maximum number of entries to return (default 10).

        **Returns**
        - `Dict[str, Any]`: Either `{"suggestions": [{"label": str, "score": int, "id": str, "entity": str}, ...]}` or an error dictionary when fuzzy matching is unavailable.
        """
        if not self.fuzzy_process:
            return {"error": "'thefuzz' library is required for suggestions."}

        if len(query_prefix) < 3:
            return {
                "suggestions": [],
                "message": "Query prefix must be at least 3 characters long.",
            }

        candidates_result = await self._search_direct(
            client,
            query_string=query_prefix,
            entity_names=entity_names,
            page_index=0,
            page_size=50,
        )

        if not candidates_result or not candidates_result.get("search", {}).get("hits"):
            return {"suggestions": []}

        choices = {}
        for hit in candidates_result["search"]["hits"]:
            name = hit.get("name")
            symbol = (hit.get("object") or {}).get("approvedSymbol")
            if name and name not in choices:
                choices[name] = {"id": hit["id"], "entity": hit["entity"]}
            if symbol and symbol not in choices:
                choices[symbol] = {"id": hit["id"], "entity": hit["entity"]}

        extracted_suggestions = self.fuzzy_process.extractBests(
            query_prefix, choices.keys(), score_cutoff=70, limit=max_suggestions
        )

        suggestions = [
            {
                "label": suggestion[0],
                "score": suggestion[1],
                "id": choices[suggestion[0]]["id"],
                "entity": choices[suggestion[0]]["entity"],
            }
            for suggestion in extracted_suggestions
        ]

        return {"suggestions": suggestions}

    async def get_similar_targets(
        self,
        client: OpenTargetsClient,
        entity_id: str,
        threshold: Optional[float] = 0.5,
        size: int = 10,
        entity_names: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Identify targets, diseases, or drugs with similar association profiles to the seed target.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `entity_id` (`str`): Ensembl gene identifier (`"ENSG..."`) for the reference target.
        - `threshold` (`Optional[float]`): Minimum similarity score (0–1) to include; defaults to `0.5`.
        - `size` (`int`): Maximum number of similar entities to return (default 10, at most 500).
        - `entity_names` (`Optional[List[str]]`): Restrict results to `["target"]`, `["disease"]`, `["drug"]`, or a combination; defaults to the API's mix of all three.

        **Returns**
        - `Dict[str, Any]`: GraphQL payload `{"target": {"id": str, "approvedSymbol": str, "similarEntities": {"count": int, "rows": [{"score": float, "object": {"__typename": str, "id": str, ...}}]}}}`.
        """
        validated_size = validate_required_int(size, "size", maximum=MAX_PAGE_SIZE)
        if threshold is not None and (
            not isinstance(threshold, (int, float)) or not 0 <= threshold <= 1
        ):
            raise ValidationError("threshold must be between 0 and 1 when provided.")

        graphql_query_target = """
        query SimilarTargets($entityId: String!, $threshold: Float, $size: Int!, $entityNames: [String!]) {
            target(ensemblId: $entityId) {
                id
                approvedSymbol
                similarEntities(
                    threshold: $threshold, entityNames: $entityNames, page: {index: 0, size: $size}
                ) {
                    count
                    rows {
                        score
                        object {
                            __typename
                            ... on Target { id, approvedSymbol, approvedName }
                            ... on Disease { id, name }
                            ... on Drug { id, name, drugType, maximumClinicalStage }
                        }
                    }
                }
            }
        }
        """
        return await client._query(
            graphql_query_target,
            {
                "entityId": entity_id,
                "threshold": threshold,
                "size": validated_size,
                "entityNames": entity_names,
            },
        )

    async def search_facets(
        self,
        client: OpenTargetsClient,
        query_string: Optional[str] = None,
        category_id: Optional[str] = None,
        entity_names: Optional[List[str]] = None,
        page_index: int = 0,
        page_size: int = 20,
    ) -> Dict[str, Any]:
        """Return facet counts to help filter search results.

        **Parameters**
        - `client` (`OpenTargetsClient`): GraphQL client.
        - `query_string` (`Optional[str]`): Free-text term; defaults to `"*"` (all records) when omitted.
        - `category_id` (`Optional[str]`): Restrict facets to one category, e.g. `"GO:BP"`, `"Reactome"`, `"ChEMBL Target Class"`, `"Disease"` (see `categories` in the response for the full list).
        - `entity_names` (`Optional[List[str]]`): Limit the facet calculation to `"target"` and/or `"disease"`, the only entity types with facets; defaults to both.
        - `page_index` (`int`): Zero-based index for paging facet hits.
        - `page_size` (`int`): Number of facet hits to return (default 20; capped by API).

        **Returns**
        - `Dict[str, Any]`: Response `{"facets": {"total": int, "categories": [{"name": str, "total": int}, ...], "hits": [...]}}`.
          Each hit's `entityIds` can hold very many IDs (about 1,500 targets for GO:0006915 apoptotic process), so keep `page_size` small.
        """
        if not query_string:
            query_string = "*"

        graphql_query = """
        query SearchFacets(
            $queryString: String!, $categoryId: String, $entityNames: [FacetEntity!], $pageIndex: Int!, $pageSize: Int!
        ) {
            facets(
                queryString: $queryString, category: $categoryId, entityNames: $entityNames, page: {index: $pageIndex, size: $pageSize}
            ) {
                total
                categories { name, total }
                hits { id, label, category, score, entityIds, datasourceId, highlights }
            }
        }
        """
        variables = filter_none_values(
            {
                "queryString": query_string,
                "categoryId": category_id,
                "entityNames": entity_names or ["target", "disease"],
                "pageIndex": page_index,
                "pageSize": page_size,
            }
        )
        return await client._query(graphql_query, variables)
