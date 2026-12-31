import json
import subprocess
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from engram import ingest
from engram.local_index import LocalRepository


async def test_local_mcp_reads_reviewed_git_snapshot_over_stdio(tmp_path, monkeypatch):
    repo = tmp_path / "checkout"
    repo.mkdir()

    def git(*args):
        return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL).decode().strip()

    git("init")
    (repo / "worker.py").write_text("from .model import count\n\ndef summarize():\n    return count()\n", encoding="utf-8")
    (repo / "model.py").write_text("def count():\n    return 17\n", encoding="utf-8")
    git("add", "worker.py", "model.py")
    git("-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-m", "synthetic fixture")
    revision = git("rev-parse", "HEAD")
    manifest = tmp_path / "index.json"
    monkeypatch.setattr(ingest, "_scan", lambda *_: True)
    ingest.dry_run(repo, revision, manifest, sys.executable, include_source_identifiers=True)
    config = tmp_path / "engram.json"
    config.write_text(json.dumps({"repositories": [
        {"name": "sample", "checkout": "checkout", "manifest": "index.json"},
    ]}), encoding="utf-8")
    (repo / "worker.py").write_text("def summarize():\n    return 'dirty edit'\n", encoding="utf-8")

    command = StdioServerParameters(command=sys.executable, args=[
        "-c", "from engram.cli import app; app()", "mcp-local", "--config", str(config),
    ])
    async with stdio_client(command) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            inspected = await session.list_tools()
            assert {tool.name for tool in inspected.tools} == {
                "list_repositories", "get_status", "search_code", "fetch_source", "get_related_symbols",
            }
            assert all(tool.annotations and tool.annotations.readOnlyHint for tool in inspected.tools)

            async def tool(name, args=None):
                result = await session.call_tool(name, args)
                assert not result.isError, result
                return result.structuredContent

            assert (await tool("list_repositories"))["repositories"] == [{"repository": "sample", "revision": revision}]
            assert (await tool("get_status"))["repositories"][0]["freshness"] == "current"
            exact = await tool("search_code", {"query": "summarize", "repository": "sample"})
            assert exact["status"] == "verified_direct_match"
            natural = await tool("search_code", {"query": "return count from a worker"})
            assert natural["status"] == "potentially_related"
            assert (await tool("search_code", {"query": "quasarunmatched"}))["results"] == []
            args = {"repository": "sample", "symbol_id": exact["results"][0]["symbol_id"]}
            fetched = await tool("fetch_source", args)
            assert (fetched["revision"], fetched["path"], fetched["start_line"], fetched["end_line"]) == (
                revision, "worker.py", 3, 4,
            )
            assert fetched["source"] == "def summarize():\n    return count()\n"
            assert (await tool("fetch_source", {**args, "start_line": 4}))["source"] == "    return count()\n"
            related = await tool("get_related_symbols", args)
            assert related["structural"][0]["target"] == {"scope": "file", "path": "model.py"}
            assert related["unresolved"][0]["reference"] == "count"
            assert (await session.call_tool("fetch_source", {**args, "start_line": 1})).isError
            assert (await session.call_tool("fetch_source", {**args, "repository": "unknown"})).isError

    corrupted = json.loads(manifest.read_bytes())
    next(file for file in corrupted["files"] if file["path"] == "worker.py")["sha256"] = "0" * 64
    manifest.write_text(json.dumps(corrupted), encoding="utf-8")
    index = LocalRepository("sample", repo, manifest)
    with pytest.raises(ValueError, match="differs from the review manifest"):
        index.source(index.symbols[args["symbol_id"]])
