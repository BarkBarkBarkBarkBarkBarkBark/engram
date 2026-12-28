import { createServerClient } from "@supabase/ssr";
import { metric } from "@vercel/functions";
import { type NextRequest, NextResponse } from "next/server";
import { hasGitHubIdentity } from "../../../lib/github-identity";

const noStore = { "Cache-Control": "no-store", "Referrer-Policy": "no-referrer" };

function redirect(location: string) {
  return new NextResponse(null, { status: 303, headers: { ...noStore, Location: location } });
}

function sessionResponse(email: string | null, status = 200) {
  return NextResponse.json({ email }, { status, headers: noStore });
}

function createAuth(request: NextRequest) {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.SUPABASE_PUBLISHABLE_KEY;
  if (!url || !key) return null;

  const cookies = new NextResponse();
  const { auth } = createServerClient(url, key, {
    cookieOptions: { httpOnly: true, secure: request.nextUrl.protocol === "https:", sameSite: "lax" },
    cookies: {
      getAll: () => request.cookies.getAll(),
      setAll: (updates) => {
        for (const { name, value, options } of updates) cookies.cookies.set(name, value, options);
      },
    },
  });
  return {
    auth,
    respond(response: NextResponse) {
      for (const cookie of cookies.cookies.getAll()) response.cookies.set(cookie);
      return response;
    },
  };
}

function record(action: string, start: number, outcome: string) {
  metric("engram.auth.requests", 1, { action, outcome });
  metric("engram.auth.duration_ms", performance.now() - start, { action, outcome });
}

type Context = { params: Promise<{ action: string }> };

export async function GET(request: NextRequest, { params }: Context) {
  const { action } = await params;
  if (action !== "callback" && action !== "session") return sessionResponse(null, 404);
  const client = createAuth(request);
  if (!client) return action === "session" ? sessionResponse(null, 503) : redirect("/?auth=unavailable");

  const start = performance.now();
  if (action === "callback") {
    const code = request.nextUrl.searchParams.get("code");
    if (!code) return redirect("/?auth=failed");
    const { error } = await client.auth.exchangeCodeForSession(code);
    record(action, start, error ? "error" : "success");
    return client.respond(redirect(error ? "/?auth=failed" : "/"));
  }

  const { data: { user }, error } = await client.auth.getUser();
  const anonymous = error?.name === "AuthSessionMissingError" || error?.status === 401 || error?.status === 403 || (!error && !hasGitHubIdentity(user));
  record(action, start, anonymous ? "anonymous" : error ? "error" : "success");
  return client.respond(error && !anonymous ? sessionResponse(null, 503) : sessionResponse(anonymous ? null : user?.email ?? null));
}

export async function POST(request: NextRequest, { params }: Context) {
  const { action } = await params;
  if (action !== "github" && action !== "signout") return sessionResponse(null, 404);
  const host = request.headers.get("host") ?? request.nextUrl.host;
  const origin = `${request.nextUrl.protocol}//${host}`;
  if (request.headers.get("origin") !== origin) return sessionResponse(null, 403);
  const client = createAuth(request);
  if (!client) return redirect("/?auth=unavailable");

  const start = performance.now();
  if (action === "github") {
    const { data, error } = await client.auth.signInWithOAuth({
      provider: "github",
      options: { redirectTo: `${origin}/auth/callback`, scopes: "read:user user:email" },
    });
    record(action, start, error || !data.url ? "error" : "success");
    return client.respond(redirect(!error && data.url ? data.url : "/?auth=failed"));
  }

  const { error } = await client.auth.signOut({ scope: "local" });
  record(action, start, error ? "error" : "success");
  return client.respond(redirect(error ? "/?auth=signout" : "/"));
}
