import { createClient } from "@supabase/supabase-js";
import { NextRequest, NextResponse } from "next/server";
import { searchStatus, sourceUrl, validUuid, type SourceState } from "../../../lib/contract";
import { hasGitHubIdentity } from "../../../lib/github-identity";

export const dynamic = "force-dynamic";

function reply(body: object, status = 200) {
  return NextResponse.json(body, { status, headers: { "Cache-Control": "no-store" } });
}

export async function POST(request: NextRequest, context: { params: Promise<{ action: string }> }) {
  const instance = process.env.ENGRAM_INSTANCE_ID;
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.SUPABASE_PUBLISHABLE_KEY;
  if (!instance || !url || !key) return reply({ status: "UNAVAILABLE", reason: "Server is not configured." }, 503);

  const { action } = await context.params;
  if (!["sources", "status", "search", "find_symbol", "fetch"].includes(action)) {
    return reply({ instance_id: instance, status: "NOT_FOUND" }, 404);
  }
  const match = /^Bearer (\S+)$/i.exec(request.headers.get("authorization") ?? "");
  if (!match) return reply({ instance_id: instance, status: "NOT_AUTHORIZED" }, 401);

  let payload: unknown;
  try {
    payload = await request.json();
  } catch (error) {
    if (error instanceof SyntaxError) return reply({ instance_id: instance, status: "INVALID_REQUEST", reason: "A JSON object is required." }, 400);
    throw error;
  }
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    return reply({ instance_id: instance, status: "INVALID_REQUEST", reason: "A JSON object is required." }, 400);
  }
  const params = payload as Record<string, unknown>;
  const workspaceId = typeof params.workspace_id === "string" ? params.workspace_id : null;
  if (!validUuid(workspaceId)) return reply({ instance_id: instance, status: "INVALID_REQUEST", reason: "workspace_id must be a UUID." }, 400);
  const sourceId = typeof params.source_id === "string" ? params.source_id : null;
  if (action !== "sources" && !validUuid(sourceId)) {
    return reply({ instance_id: instance, status: "INVALID_REQUEST", reason: "source_id must be a UUID." }, 400);
  }

  const db = createClient(url, key, {
    global: { headers: { Authorization: `Bearer ${match[1]}` } },
    auth: { persistSession: false, autoRefreshToken: false, detectSessionInUrl: false },
  });
  const { data: user, error: authError } = await db.auth.getUser(match[1]);
  if (authError) {
    if (authError.status === 400 || authError.status === 401 || authError.status === 403) {
      return reply({ instance_id: instance, status: "NOT_AUTHORIZED" }, 401);
    }
    return reply({ instance_id: instance, status: "UNAVAILABLE", reason: "Authentication service unavailable." }, 503);
  }
  if (!user.user) return reply({ instance_id: instance, status: "NOT_AUTHORIZED" }, 401);
  if (!hasGitHubIdentity(user.user)) {
    return reply({ instance_id: instance, status: "NOT_AUTHORIZED", reason: "A verified GitHub identity is required." }, 403);
  }
  const { data: workspace, error: workspaceError } = await db.from("workspaces").select("id").eq("id", workspaceId).maybeSingle();
  if (workspaceError) return reply({ instance_id: instance, status: "UNAVAILABLE", reason: "Workspace lookup failed." }, 503);
  if (!workspace) return reply({ instance_id: instance, status: "NOT_AUTHORIZED" }, 403);

  if (action === "sources") {
    const { data, error } = await db.from("sources").select("id,repository,repository_url,active_revision,index_state").eq("workspace_id", workspaceId);
    if (error) return reply({ instance_id: instance, status: "UNAVAILABLE", reason: "Source lookup failed." }, 503);
    return reply({ instance_id: instance, workspace_id: workspaceId, status: "OK", sources: data });
  }

  const { data: source, error: sourceError } = await db.from("sources")
    .select("id,repository,repository_url,active_revision,index_state")
    .eq("workspace_id", workspaceId).eq("id", sourceId!).maybeSingle();
  if (sourceError) return reply({ instance_id: instance, status: "UNAVAILABLE", reason: "Source lookup failed." }, 503);
  if (!source) return reply({ instance_id: instance, status: "NOT_AUTHORIZED" }, 403);
  const scope = { instance_id: instance, workspace_id: workspaceId, source_id: source.id, repository: source.repository, revision: source.active_revision, index_state: source.index_state };
  const limitations = ["Lexical retrieval only; text matches are unverified leads, not proof of behavior.", "Semantic retrieval and functional neighbors are not implemented."];
  if (action === "status") return reply({ ...scope, status: source.index_state.toUpperCase(), limitations });
  if (!source.active_revision) return reply({ ...scope, status: "INCOMPLETE", direct_matches: [], related_leads: [], reason: "No active revision.", limitations });

  const base = () => db.from("symbols").select("id,name,kind,path,start_line,end_line,description")
    .eq("workspace_id", workspaceId).eq("source_id", source.id).eq("revision", source.active_revision)
    .order("name").order("id");
  if (action === "fetch") {
    const symbolId = typeof params.symbol_id === "string" ? params.symbol_id : null;
    if (!validUuid(symbolId)) return reply({ ...scope, status: "INVALID_REQUEST", reason: "symbol_id must be a UUID." }, 400);
    const { data, error } = await db.from("symbols").select("id,name,kind,path,start_line,end_line,source_text")
      .eq("workspace_id", workspaceId).eq("source_id", source.id).eq("revision", source.active_revision).eq("id", symbolId).maybeSingle();
    if (error) return reply({ ...scope, status: "UNAVAILABLE", reason: "Fetch failed." }, 503);
    if (!data) return reply({ ...scope, status: "NOT_FOUND" }, 404);
    return reply({ ...scope, status: "FOUND", source: { ...data, repository_url: source.repository_url, source_url: sourceUrl(source.repository_url, source.active_revision, data.path, data.start_line, data.end_line) }, limitations });
  }
  const rawQuery = params[action === "search" ? "query" : "name"];
  const query = typeof rawQuery === "string" ? rawQuery.trim() : null;
  if (!query || query.length > 200) return reply({ ...scope, status: "INVALID_REQUEST", reason: "A query of 1–200 characters is required." }, 400);
  const limit = params.limit ?? 5;
  if (typeof limit !== "number" || !Number.isInteger(limit) || limit < 1 || limit > 10) return reply({ ...scope, status: "INVALID_REQUEST", reason: "limit must be an integer from 1 to 10." }, 400);
  const results = action === "search"
    ? await base().textSearch("search_document", query, { type: "websearch", config: "english" }).limit(limit)
    : await base().eq("name", query).limit(limit);
  if (results.error) return reply({ ...scope, status: "UNAVAILABLE", reason: "Symbol lookup failed." }, 503);
  const leads = results.data.map((item) => ({ ...item, repository_url: source.repository_url, source_url: sourceUrl(source.repository_url, source.active_revision, item.path, item.start_line, item.end_line) }));
  return reply({
    ...scope,
    status: searchStatus(source.index_state as SourceState, leads.length, action === "find_symbol"),
    direct_matches: [],
    related_leads: leads,
    reason: leads.length ? "Lexical candidates require source inspection." : action === "search" ? "No lexical candidates found; semantic search is unavailable." : "No exact symbol found.",
    retrieval: { method: action === "search" ? "postgres_full_text" : "exact_symbol", semantic_available: false },
    limitations,
  });
}
