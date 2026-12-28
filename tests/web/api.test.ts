import assert from "node:assert/strict";
import test from "node:test";
import { NextRequest } from "next/server";
import { POST } from "../../apps/web/app/api/[action]/route";

const workspace = "00000000-0000-0000-0000-000000000001";
const source = "00000000-0000-0000-0000-000000000002";
const revision = "a".repeat(40);

test("authenticated API uses active revision and never claims behavior or queries inaccessible sources", async () => {
  process.env.ENGRAM_INSTANCE_ID = "test-instance";
  process.env.NEXT_PUBLIC_SUPABASE_URL = "https://supabase.example";
  process.env.SUPABASE_PUBLISHABLE_KEY = "test-publishable-key";
  const originalFetch = globalThis.fetch;
  const calls: URL[] = [];
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    calls.push(url);
    assert.equal(new Headers(init?.headers).get("authorization"), "Bearer user-token");
    let data: unknown;
    if (url.pathname === "/auth/v1/user") data = { id: "00000000-0000-0000-0000-000000000003", identities: [{ provider: "github" }] };
    else if (url.pathname === "/rest/v1/workspaces") data = [{ id: workspace }];
    else if (url.pathname === "/rest/v1/sources") data = url.searchParams.get("id") === `eq.${source}` ? [{
        id: source, repository: "owner/repo", repository_url: "https://github.com/owner/repo",
        active_revision: revision, index_state: "complete",
      }] : [];
    else if (url.pathname === "/rest/v1/symbols") data = url.searchParams.get("name") === "eq.missing" ? [] : [{
        id: "00000000-0000-0000-0000-000000000004", name: "connect", kind: "function",
        path: "src/a.py", start_line: 2, end_line: 4, description: "opens a connection",
      }];
    else throw new Error(`Unexpected request: ${url.pathname}`);
    return new Response(JSON.stringify(data), { status: 200, headers: { "content-type": "application/json" } });
  };
  try {
    const request = new NextRequest("http://localhost/api/search", {
      method: "POST",
      headers: { Authorization: "Bearer user-token", "Content-Type": "application/json" },
      body: JSON.stringify({ workspace_id: workspace, source_id: source, query: "connection" }),
    });
    const response = await POST(request, { params: Promise.resolve({ action: "search" }) });
    const body = await response.json();
    assert.equal(response.status, 200);
    assert.equal(body.status, "RELATED_ONLY");
    assert.deepEqual(body.direct_matches, []);
    assert.equal(body.related_leads[0].source_url, `https://github.com/owner/repo/blob/${revision}/src/a.py#L2-L4`);
    const symbols = calls.find(call => call.pathname === "/rest/v1/symbols");
    assert.equal(symbols?.searchParams.get("workspace_id"), `eq.${workspace}`);
    assert.equal(symbols?.searchParams.get("source_id"), `eq.${source}`);
    assert.equal(symbols?.searchParams.get("revision"), `eq.${revision}`);

    const missing = new NextRequest("http://localhost/api/find_symbol", {
      method: "POST", headers: { Authorization: "Bearer user-token", "Content-Type": "application/json" },
      body: JSON.stringify({ workspace_id: workspace, source_id: source, name: "missing" }),
    });
    const missingResponse = await POST(missing, { params: Promise.resolve({ action: "find_symbol" }) });
    assert.equal((await missingResponse.json()).status, "NO_MATCH");

    const symbolsBefore = calls.filter(call => call.pathname === "/rest/v1/symbols").length;
    const guessed = new NextRequest("http://localhost/api/search", {
      method: "POST", headers: { Authorization: "Bearer user-token", "Content-Type": "application/json" },
      body: JSON.stringify({ workspace_id: workspace, source_id: "00000000-0000-0000-0000-000000000099", query: "connection" }),
    });
    const denied = await POST(guessed, { params: Promise.resolve({ action: "search" }) });
    assert.equal(denied.status, 403);
    assert.equal((await denied.json()).status, "NOT_AUTHORIZED");
    assert.equal(calls.filter(call => call.pathname === "/rest/v1/symbols").length, symbolsBefore);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("valid Supabase user without a verified GitHub identity cannot query workspace data", async () => {
  const originalFetch = globalThis.fetch;
  globalThis.fetch = async (input) => {
    const url = new URL(input instanceof Request ? input.url : String(input));
    assert.equal(url.pathname, "/auth/v1/user");
    return Response.json({
      id: "00000000-0000-0000-0000-000000000003",
      identities: [{ provider: "google" }],
      user_metadata: { provider: "github" },
    });
  };
  try {
    const request = new NextRequest("http://localhost/api/sources", {
      method: "POST",
      headers: { Authorization: "Bearer user-token", "Content-Type": "application/json" },
      body: JSON.stringify({ workspace_id: workspace }),
    });
    const response = await POST(request, { params: Promise.resolve({ action: "sources" }) });
    assert.equal(response.status, 403);
    assert.equal((await response.json()).reason, "A verified GitHub identity is required.");
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("missing bearer token is rejected before database access", async () => {
  process.env.ENGRAM_INSTANCE_ID = "test-instance";
  process.env.NEXT_PUBLIC_SUPABASE_URL = "https://supabase.example";
  process.env.SUPABASE_PUBLISHABLE_KEY = "test-publishable-key";
  const request = new NextRequest("http://localhost/api/status", { method: "POST" });
  const response = await POST(request, { params: Promise.resolve({ action: "status" }) });
  assert.equal(response.status, 401);
  assert.equal((await response.json()).status, "NOT_AUTHORIZED");
});
