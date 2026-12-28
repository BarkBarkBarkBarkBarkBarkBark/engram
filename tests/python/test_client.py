import json
import sys
from pathlib import Path

import httpx
import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.memory import create_connected_server_and_client_session

from engram.client import Connection, EngramClient
from engram.mcp_server import create_server


@pytest.mark.parametrize(
    "url",
    ["http://example.com", "https://user:pass@example.com", "https://example.com/path", "https://example.com?token=secret"],
)
def test_rejects_unsafe_endpoint(url):
    with pytest.raises(ValueError):
        Connection(url, "personal", "workspace", "source")


async def test_real_mcp_client_uses_only_selected_scope(monkeypatch):
    seen = []

    def handle(request):
        seen.append(request)
        return httpx.Response(200, json={
            "instance_id": "personal",
            "status": "RELATED_ONLY",
            "direct_matches": [],
            "related_leads": [{"id": "symbol-1"}],
        })

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "engram.client.httpx.AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs),
    )
    connection = Connection("https://engram.example", "personal", "workspace-1", "source-1")
    server = create_server(EngramClient(connection, "test-token"))
    async with create_connected_server_and_client_session(server) as session:
        tools = await session.list_tools()
        assert {tool.name for tool in tools.tools} == {
            "list_sources", "index_status", "search", "find_symbol", "fetch_source"
        }
        result = await session.call_tool("search", {"query": "buffer", "limit": 3})
        assert not result.isError
        assert json.loads(result.content[0].text)["status"] == "RELATED_ONLY"

    assert len(seen) == 1
    assert seen[0].url.path == "/api/search"
    assert dict(seen[0].url.params) == {}
    assert json.loads(seen[0].content) == {
        "workspace_id": "workspace-1", "source_id": "source-1", "query": "buffer", "limit": 3
    }
    assert seen[0].headers["authorization"] == "Bearer test-token"


async def test_rejects_response_from_wrong_instance(monkeypatch):
    real_client = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"instance_id": "other"}))
    monkeypatch.setattr(
        "engram.client.httpx.AsyncClient",
        lambda **kwargs: real_client(transport=transport, **kwargs),
    )
    client = EngramClient(Connection("https://engram.example", "personal", "w", "s"), "test-token")
    with pytest.raises(RuntimeError, match="identity"):
        await client.request("status")


async def test_does_not_follow_redirects(monkeypatch):
    requests = []

    def handle(request):
        requests.append(request)
        return httpx.Response(302, headers={"location": "https://other.example"}, json={"instance_id": "personal"})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "engram.client.httpx.AsyncClient",
        lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs),
    )
    client = EngramClient(Connection("https://engram.example", "personal", "w", "s"), "test-token")
    with pytest.raises(RuntimeError, match="redirect"):
        await client.request("status")
    assert len(requests) == 1


async def test_mcp_stdio_transport_with_real_client():
    fixture = Path(__file__).with_name("mcp_fixture_server.py")
    async with stdio_client(StdioServerParameters(command=sys.executable, args=[str(fixture)])) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            result = await session.call_tool("search", {"query": "example"})
            assert json.loads(result.content[0].text) == {
                "instance_id": "fixture", "status": "INCOMPLETE", "action": "search",
                "params": {"query": "example", "limit": 5},
            }
