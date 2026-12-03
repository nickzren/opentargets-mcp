# tests/test_graphql_tools.py
import pytest
from graphql import build_schema, introspection_from_schema

import opentargets_mcp.tools.graphql as graphql_module
from opentargets_mcp.exceptions import ValidationError
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.graphql import GraphqlApi
from .conftest import TEST_TARGET_ID_BRAF, TEST_TARGET_ID_EGFR


@pytest.mark.asyncio
class TestGraphqlTools:
    graphql_api = GraphqlApi()

    async def test_graphql_schema(self, client: OpenTargetsClient):
        graphql_module._schema_cache.clear()
        overview = await self.graphql_api.graphql_schema(client)
        assert "type Query" in overview
        assert "type Target {" not in overview
        # The whole schema is about 225 KB; the overview must stay a small fraction of it.
        assert len(overview.encode()) < 30_000

        types = await self.graphql_api.graphql_schema(client, type_names=["Target", "Page"])
        assert "type Target {" in types
        assert "input Page {" in types
        assert "approvedSymbol" in types

    async def test_graphql_query(self, client: OpenTargetsClient):
        query_string = """
        query TargetInfo($ensemblId: String!) {
          target(ensemblId: $ensemblId) {
            id
            approvedSymbol
          }
        }
        """
        result = await self.graphql_api.graphql_query(
            client,
            query_string=query_string,
            variables={"ensemblId": TEST_TARGET_ID_EGFR},
        )
        assert result is not None
        assert result["status"] == "success"
        target = result["result"].get("target")
        assert target is not None
        assert target.get("approvedSymbol") == "EGFR"

    async def test_graphql_batch_query(self, client: OpenTargetsClient):
        query_string = """
        query TargetInfo($ensemblId: String!) {
          target(ensemblId: $ensemblId) {
            id
            approvedSymbol
          }
        }
        """
        result = await self.graphql_api.graphql_batch_query(
            client=client,
            query_string=query_string,
            variables_list=[
                {"ensemblId": TEST_TARGET_ID_EGFR},
                {"ensemblId": TEST_TARGET_ID_BRAF},
            ],
            key_field="ensemblId",
        )
        assert result["status"] in {"success", "warning"}
        assert result["summary"]["total"] == 2
        assert result["summary"]["failed"] == 0
        assert result["summary"]["successful"] == 2
        assert len(result["results"]) == 2
        assert {item["key"] for item in result["results"]} == {
            TEST_TARGET_ID_EGFR,
            TEST_TARGET_ID_BRAF,
        }

    async def test_graphql_query_rejects_mutation(self, client: OpenTargetsClient):
        with pytest.raises(ValidationError):
            await self.graphql_api.graphql_query(
                client,
                query_string="mutation { fakeMutation }",
            )


_SDL = '''
"""Root."""
type Query {
  target(id: String!, page: Page): Target
}

"""A gene."""
type Target {
  id: String!
  kind: Kind
}

input Page {
  index: Int!
}

enum Kind {
  A
  B
}
'''


class _SchemaClient:
    base_url = "https://schema.test/graphql"

    def __init__(self):
        self.calls = 0

    async def _query(self, _query_string):
        self.calls += 1
        return introspection_from_schema(build_schema(_SDL))


@pytest.fixture
def schema_client():
    graphql_module._schema_cache.clear()
    return _SchemaClient()


@pytest.mark.asyncio
async def test_graphql_schema_overview_is_the_query_type_and_type_names(schema_client):
    overview = await GraphqlApi().graphql_schema(schema_client)

    assert overview.startswith('"""Root."""\ntype Query {')
    assert "# Objects: Target\n" in overview
    assert "# Inputs: Page\n" in overview
    assert overview.endswith("# Enums: Kind")
    # Other types are named, not defined; built-in and introspection types are left out.
    assert "type Target {" not in overview
    assert "Scalars" not in overview
    assert "__Schema" not in overview


@pytest.mark.asyncio
async def test_graphql_schema_defines_requested_types_once_in_order(schema_client):
    result = await GraphqlApi().graphql_schema(
        schema_client, type_names=["Kind", "Target", "Kind"]
    )

    assert result == (
        "enum Kind {\n  A\n  B\n}\n\n"
        '"""A gene."""\ntype Target {\n  id: String!\n  kind: Kind\n}'
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "type_names, message",
    [
        (["target"], "Unknown schema type 'target': did you mean Target"),
        (["Zzzzzz"], "Unknown schema type 'Zzzzzz': call graphql_schema without type_names"),
    ],
)
async def test_graphql_schema_rejects_unknown_types_with_a_hint(
    schema_client, type_names, message
):
    with pytest.raises(ValidationError, match=message):
        await GraphqlApi().graphql_schema(schema_client, type_names=type_names)


@pytest.mark.asyncio
async def test_graphql_schema_introspects_once_per_endpoint(schema_client):
    api = GraphqlApi()
    await api.graphql_schema(schema_client)
    await api.graphql_schema(schema_client, type_names=["Target"])
    assert schema_client.calls == 1
