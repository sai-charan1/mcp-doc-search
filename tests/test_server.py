import json
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from mcp_doc_search.server import build_server


def payload(result):
    return json.loads(result.content[0].text)


async def test_tools_are_registered(docs_root):
    names = {t.name for t in await build_server(str(docs_root)).list_tools()}
    assert names == {"list_documents", "search_documents", "read_document"}


async def test_search_adds_citation(docs_root):
    server = build_server(str(docs_root))
    data = payload(await server.call_tool("search_documents", {"query": "leave carried over", "top_k": 1}))
    assert data["results"][0]["citation"] == "leave-policy.txt#0"


async def test_errors_are_returned_not_raised(docs_root):
    server = build_server(str(docs_root))
    assert "error" in payload(await server.call_tool("search_documents", {"query": " "}))
    assert "error" in payload(await server.call_tool("read_document", {"path": "../x"}))


async def test_end_to_end_over_stdio(docs_root):
    params = StdioServerParameters(
        command=sys.executable, args=["-m", "mcp_doc_search.server", "--root", str(docs_root)]
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) == 3
            result = await session.call_tool("search_documents", {"query": "acknowledge alert", "top_k": 1})
            assert payload(result)["results"][0]["path"] == "incident-response.md"
