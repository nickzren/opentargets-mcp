"""Shared argument descriptions applied by the tool wrapper."""

import inspect
import json
from typing import List, Optional

import pytest
from fastmcp import Client

import opentargets_mcp.server as server_module
from opentargets_mcp.queries import OpenTargetsClient
from opentargets_mcp.tools.meta import MetaApi

from .test_regressions import _FakeResponse, _FakeSession

DESCRIPTIONS = server_module._PARAM_DESCRIPTIONS
OVERRIDES = server_module._PARAM_DESCRIPTION_OVERRIDES


@pytest.mark.asyncio
async def test_every_shared_description_reaches_the_input_schema():
    async with Client(server_module.mcp) as mcp_client:
        tools = await mcp_client.list_tools()

    described = set()
    for tool in tools:
        for name, schema in tool.inputSchema["properties"].items():
            if (tool.name, name) in OVERRIDES:
                assert schema["description"] == OVERRIDES[(tool.name, name)]
            elif name in DESCRIPTIONS:
                assert schema["description"] == DESCRIPTIONS[name], (tool.name, name)
                described.add(name)

    assert described == set(DESCRIPTIONS)


@pytest.mark.asyncio
async def test_every_tool_argument_has_a_description():
    """Docstrings never reach an agent; the input schema is all it sees of an argument."""
    async with Client(server_module.mcp) as mcp_client:
        tools = await mcp_client.list_tools()

    undescribed = [
        f"{tool.name}.{name}"
        for tool in tools
        for name, schema in tool.inputSchema["properties"].items()
        if not schema.get("description")
    ]
    assert not undescribed


def test_wrapper_keeps_signature_and_leaves_method_annotations_alone():
    method = MetaApi().map_ids
    wrapper = server_module._make_tool_wrapper(method)

    # The wrapper drops `client` and adds `fields` to a tool written without it.
    assert list(inspect.signature(wrapper).parameters) == [
        *list(inspect.signature(method).parameters)[1:],
        "fields",
    ]
    assert method.__annotations__["entity_names"] == Optional[List[str]]
    assert "fields" not in method.__annotations__


@pytest.mark.asyncio
async def test_described_arguments_still_validate_and_pass_through(monkeypatch):
    client = OpenTargetsClient(max_retries=1)
    client.session = _FakeSession(
        [
            _FakeResponse(
                200,
                json.dumps(
                    {"data": {"disease": {"id": "MONDO_0005105", "name": "melanoma"}}}
                ),
            )
        ]
    )
    monkeypatch.setattr(server_module, "get_client", lambda: client)

    async with Client(server_module.mcp) as mcp_client:
        result = await mcp_client.call_tool(
            "get_disease_info",
            {"efo_id": "MONDO:0005105", "fields": ["disease.name"]},
        )

    assert result.structured_content == {"disease": {"name": "melanoma"}}
