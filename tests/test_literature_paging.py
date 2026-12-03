"""Offline paging tests for the literature occurrence tools.

Upstream pages by `page: {index, size}`; walking the pages must reach every
row exactly once and report the upstream total throughout.
"""

import pytest

from opentargets_mcp.tools.disease import DiseaseApi
from opentargets_mcp.tools.drug import DrugApi
from opentargets_mcp.tools.target import TargetApi

PMIDS = [str(pmid) for pmid in range(1, 31)]

TOOLS = [
    (TargetApi().get_target_literature_occurrences, "target", "ENSG00000157764"),
    (DiseaseApi().get_disease_literature_occurrences, "disease", "MONDO_0005105"),
    (DrugApi().get_drug_literature_occurrences, "drug", "CHEMBL1229517"),
]


class _PagedClient:
    def __init__(self, entity_key):
        self.entity_key = entity_key
        self.variables = []

    async def _query(self, _query, variables=None):
        self.variables.append(variables or {})
        start = variables["pageIndex"] * variables["pageSize"]
        return {
            self.entity_key: {
                "literatureOcurrences": {
                    "count": len(PMIDS),
                    "rows": [
                        {"pmid": pmid}
                        for pmid in PMIDS[start : start + variables["pageSize"]]
                    ],
                }
            }
        }


@pytest.mark.asyncio
@pytest.mark.parametrize("tool, entity_key, entity_id", TOOLS)
@pytest.mark.parametrize("size_kwargs, page_size", [({}, 25), ({"page_size": 7}, 7)])
async def test_literature_page_traversal_sees_every_row_once(
    tool, entity_key, entity_id, size_kwargs, page_size
):
    client = _PagedClient(entity_key)
    seen = []
    page_index = 0
    while True:
        result = await tool(client, entity_id, page_index=page_index, **size_kwargs)
        literature = result[entity_key]["literatureOcurrences"]
        assert literature["count"] == len(PMIDS)
        if not literature["rows"]:
            break
        seen.extend(row["pmid"] for row in literature["rows"])
        page_index += 1

    assert seen == PMIDS
    assert all(variables["pageSize"] == page_size for variables in client.variables)
