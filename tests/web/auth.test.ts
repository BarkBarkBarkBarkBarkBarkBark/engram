import assert from "node:assert/strict";
import test from "node:test";
import { NextRequest } from "next/server";
import { GET, POST } from "../../apps/web/app/auth/[action]/route";

const origin = "https://engram.example";
const context = (action: string) => ({ params: Promise.resolve({ action }) });

test("GitHub sign-in sets a private PKCE cookie and redirects to the configured Supabase project", async () => {
  process.env.NEXT_PUBLIC_SUPABASE_URL = "https://project.supabase.co";
  process.env.SUPABASE_PUBLISHABLE_KEY = "test-publishable-key";
  const response = await POST(new NextRequest(`${origin}/auth/github`, {
    method: "POST",
    headers: { origin },
  }), context("github"));
  assert.equal(response.status, 303);
  assert.equal(response.headers.get("cache-control"), "no-store");
  const location = new URL(response.headers.get("location") ?? "");
  assert.equal(location.origin, "https://project.supabase.co");
  assert.equal(location.pathname, "/auth/v1/authorize");
  assert.equal(location.searchParams.get("provider"), "github");
  assert.equal(location.searchParams.get("redirect_to"), `${origin}/auth/callback`);
  assert.equal(location.searchParams.get("code_challenge_method"), "s256");
  assert.match(location.searchParams.get("code_challenge") ?? "", /^[A-Za-z0-9_-]{43}$/);
  const cookie = response.headers.get("set-cookie") ?? "";
  assert.match(cookie, /code-verifier=/);
  assert.match(cookie, /;\s*HttpOnly/i);
  assert.match(cookie, /;\s*Secure/i);
  assert.match(cookie, /;\s*SameSite=Lax/i);
});

test("cross-origin sign-in and sign-out are rejected", async () => {
  for (const action of ["github", "signout"]) {
    const response = await POST(new NextRequest(`${origin}/auth/${action}`, {
      method: "POST",
      headers: { origin: "https://other.example" },
    }), context(action));
    assert.equal(response.status, 403);
    assert.equal(response.headers.get("set-cookie"), null);
  }
});

test("OAuth uses the browser-facing Host when Next normalizes the loopback URL", async () => {
  const response = await POST(new NextRequest("http://localhost:3000/auth/github", {
    method: "POST",
    headers: { host: "127.0.0.1:3000", origin: "http://127.0.0.1:3000" },
  }), context("github"));
  assert.equal(response.status, 303);
  const location = new URL(response.headers.get("location") ?? "");
  assert.equal(location.searchParams.get("redirect_to"), "http://127.0.0.1:3000/auth/callback");
});

test("OAuth callback errors return to Engram without propagating a caller-supplied redirect", async () => {
  const response = await GET(new NextRequest(`${origin}/auth/callback?error=denied&next=https://other.example`), context("callback"));
  assert.equal(response.status, 303);
  assert.equal(response.headers.get("location"), "/?auth=failed");
  assert.equal(response.headers.get("cache-control"), "no-store");
});
