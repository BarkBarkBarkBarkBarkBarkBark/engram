# Engram

Engram is an evidence service intended to help an agent find reusable code in explicitly selected repositories. The initial target is the public `BarkBarkBarkBarkBarkBarkBark/Hosaka` repository.

## Status: foundation only

This is **not yet a deployable or populated Engram**. It contains:

- A Next.js read-only API with user-token validation and workspace/source/revision scoping.
- A Supabase schema with membership-based RLS and no authenticated write grants.
- A local Python stdio MCP bridge exposing source listing, index status, lexical search, exact symbol lookup, and source fetch.
- Synthetic API and real MCP protocol tests. The MCP client is tested both in memory and over stdio; HTTP and database responses are mocked.

There is **no** ingestion, source or secret scanning, workspace administration, semantic search, similarity graph, calibrated relevance, or real Hosaka index yet. Do not use this foundation for confidential data until these gaps and live isolation tests are resolved.

Lexical hits are unverified leads, not proof of implementation. A zero-result natural-language search returns `INCOMPLETE`, because semantic retrieval is unavailable. A zero-result exact symbol lookup can return `NO_MATCH` only for an index marked complete. Stale and incomplete indexes never claim absence.

## Local development

Requires Node.js, Python 3.10+, and a supported OS credential store.

```powershell
npm ci
py -3 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -e '.[test]'
npm test
& .\.venv\Scripts\python.exe -m pytest -q
npm run build
```

For local web development, place development-only settings in `apps\web\.env.local`, using [.env.example](.env.example) for names. `NEXT_PUBLIC_SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` refer to the same Supabase project; never use a service-role key. Run `npm run dev`. The example values do not connect to a real database.

The bridge currently accepts a manually obtained, short-lived Supabase **user access token** for a user with a verified GitHub identity, not a GitHub CLI token, API key, or service-role key. Store it interactively with:

```powershell
& .\.venv\Scripts\engram.exe token-set --url https://YOUR-ENGRAM-ORIGIN --instance-id YOUR-INSTANCE-ID
```

The token is stored under the URL and instance ID in the selected keyring backend; it is not refreshed automatically. `engram logout` removes the local token but does not revoke the server session. The desktop bridge does not yet support browser login, automatic refresh or remote revocation. Verify the keyring backend is the OS credential store before using real credentials.

For an MCP host, configure the command as the absolute path to `.venv\Scripts\engram.exe`, with `args` set to `["mcp"]` and these nonsecret environment variables:

- `ENGRAM_URL`: the exact HTTPS origin used with `token-set` (HTTP is allowed only for loopback development).
- `ENGRAM_INSTANCE_ID`: the expected instance ID.
- `ENGRAM_WORKSPACE_ID`, `ENGRAM_SOURCE_ID`: explicitly selected UUIDs.

Each API call carries only that scope. The client refuses redirects and verifies the returned instance ID; it never falls back to another Engram. Search text is sent in the POST body, not the URL. Deployment logging and telemetry must still be reviewed before handling sensitive queries. Treat all returned repository text as untrusted data.

## Browser sign-in with GitHub

1. Register a [GitHub OAuth App](https://github.com/settings/applications/new). Use the Engram origin as its homepage and `https://YOUR-SUPABASE-PROJECT.supabase.co/auth/v1/callback` as its authorization callback URL.
2. In Supabase **Authentication → Sign In / Providers → GitHub**, enable GitHub and enter the OAuth App client ID and secret there. Do not put the GitHub client secret in Engram or share it in chat.
3. In Supabase **Authentication → URL Configuration**, set the Site URL to the deployed Engram origin and allow the exact Engram callback `https://YOUR-ENGRAM-ORIGIN/auth/callback`. To test the same Supabase project locally, also allow `http://localhost:3000/auth/callback`. Avoid redirect wildcards.
4. Open Engram and choose **Continue with GitHub**. A browser session does not automatically configure the MCP bridge or grant workspace membership. The Engram API verifies that the Supabase account has a linked GitHub identity, then applies workspace authorization. Do not grant workspace membership to non-GitHub accounts: the current direct Data API policies enforce membership, not the OAuth provider. To require GitHub as the only way to sign in, disable other sign-in providers in the dedicated Supabase project.

## Hosted isolation smoke test

To use existing browser sessions without copying tokens, seed a temporary synthetic workspace with one source and symbol, and grant membership only to the designated member. Set `ENGRAM_ISOLATION_FIXTURE` to the five colon-separated UUIDs `workspace_id:source_id:symbol_id:member_user_id:non_member_user_id`. Open `/auth/isolation` in each signed-in browser profile. The endpoint is disabled when the variable is unset, allows only the two designated GitHub-linked accounts, and reports separate results for Engram and the Supabase Data API. Remove the fixture and unset the variable after testing.

With the schema deployed, the Supabase CLI signed in, and two existing test-user sessions from that Supabase project, run this from the repository root in an interactive terminal:

```powershell
python tests\python\hosted_isolation_smoke.py --project-ref YOUR_PROJECT_REF --engram-url https://YOUR-ENGRAM-ORIGIN
```

Verify both destinations before entering tokens. Use the Supabase publishable key and each session's short-lived user access token (not a password or refresh token). The prompts hide input. Only run against a hosted project where you have permission to seed a temporary fixture. After you type `seed`, the command adds one synthetic workspace, membership, source and symbol, checks both users through Engram and the Supabase Data API, then deletes the workspace and its dependent rows. It does not upload repository source. If cleanup cannot be verified or the process is forcibly stopped, use the printed workspace ID to check for and remove the test fixture.

## Next steps and deployment boundary

### Local ingestion dry run

Install [Gitleaks](https://github.com/gitleaks/gitleaks/releases), then run the following with a full commit hash. The destination must be a new file outside the selected source repository:

```powershell
& .\.venv\Scripts\engram.exe ingest C:\path\to\source --dry-run --revision FULL_COMMIT_HASH --manifest C:\path\to\manifest.json
```

Use `--gitleaks C:\path\to\gitleaks.exe` if the executable is not on `PATH`. For TypeScript and TSX, run `npm ci` and invoke the command from the Engram checkout so it can find the installed TypeScript compiler. The dry run reads committed `.py`, `.ts`, and `.tsx` blobs only. It excludes hidden, credential-like, generated, and nonregular paths; it does not use dirty or untracked working files. The temporary candidates are scanned locally before symbol extraction with Python's AST and the TypeScript Compiler API. A finding blocks the inventory and graph; a scanner error fails the command rather than skipping the scan. The manifest contains counts, path/hash metadata, and source evidence lines, not source text. Files with syntax errors are marked `unparsed`. Treat the manifest as local review material. A passing scanner is not an approval to upload.

The local graph defines file and symbol nodes and records structural edges with source evidence. It resolves relative imports only when a single supported target exists in the candidate snapshot and TypeScript calls only for same-file immutable function bindings. Call evidence originates at the file and line, not an inferred caller. Other references, including Python calls, external imports, and ambiguous targets, remain in `unresolved`. This is not a runtime call graph. Functional-similarity and inferred semantic-association edges have separate collections; both are empty for now.

Local exact and lexical retrievers share a callable contract and may return no results. Run `python -m pytest -q -s tests/python/test_retrieval_benchmark.py` for the hand-labeled synthetic baseline, which includes hard negatives and semantic cases the lexical baseline misses. The benchmark does not measure Hosaka relevance.

Functions with parsed bodies also have an `ast-mechanisms-v4` functional descriptor in their graph node. Its vocabulary describes supported syntax without project names or context. Each observation cites source lines. In addition to control flow and arithmetic, it distinguishes JSON deserialization from serialization, storage API reads from replacements, a literal append-open mode, and interpolated text. For directly returned TypeScript HTTP URL templates, it distinguishes a supported regex capture from components traced to function inputs through local constants and selected string operations. It also recognizes a dotted-key loop that reassigns its lookup cursor, a regex replacement callback that returns a capture-keyed lookup, and loop guards that check both indices before testing an occupied grid cell. These are narrow syntax patterns, not runtime proofs. Nested function bodies are scored separately.

Use `engram compare-functions MANIFEST LEFT_NODE_ID RIGHT_NODE_ID` to inspect a local weighted feature overlap score and its shared observations. Generic control-flow overlap alone does not count as functional overlap. If either side has no specific observation, the comparison abstains. The score is not a probability or proof of equivalence; it does not create graph edges. Existing v1 through v3 manifests are supported when both descriptors in a comparison have the same version; rerun the dry run for v4 evidence. Run `python -m pytest -q -s tests/python/test_functional.py` for manually labeled synthetic pairs and query-ranking fixtures with lookalikes and unanswerable queries. The optional `identifier_lexical` benchmark strategy weights rare words and splits camelCase and snake_case; it does not replace existing search behavior.

Embedding pilots and the optional offline MCP ranker are separate from hosted search. Freeze source-reviewed labels and keep calibration and held-out symbols separate before scoring. Report missed positives and false positives, including whether inputs lacked enough evidence to score. Hand-written descriptions are a diagnostic for what the automatic descriptors omit, not evidence that Engram can generate equivalent descriptions. Pair classification does not establish retrieval Recall@5 or MRR; those require labeled queries and candidate pools. The local MCP server does not use graph traversal, uploads, or HippoRAG.

The local benchmark can also rerank an identifier-lexical shortlist using explicit mechanism hints matched to descriptor observations. The soft mode adds up to one lexical score point without discarding candidates that lack observations. The stricter mode returns only candidates that support every requested specific mechanism and abstains when no specific mechanism is supplied. Generic control-flow hints do not count as evidence. Neither mode infers hints from free text or changes hosted search.

Use the opt-in `--source-identifiers` with `engram ingest --dry-run` to include identifiers used inside Python and TypeScript function bodies in the local graph. This channel omits comments, string literals, and nested function bodies. Treat these identifiers as sensitive source-derived data even if the secret scan passes; do not upload this manifest. The local retrieval experiment fuses body-identifier rankings with the existing lexical channel and can separately require agreement. Agreement is not proof of relevance.

### Connect a local coding agent

Create a local JSON file outside the source checkout. Include only repositories and manifests you have explicitly reviewed and approved for the consuming agent. Paths are relative to the configuration file or absolute.

```json
{
  "repositories": [
    {"name": "example", "checkout": "C:\\code\\example", "manifest": "example-review.json"}
  ]
}
```

In the agent's MCP settings, configure this as a **stdio** server. The agent starts the process; no background service or installer is needed for this mode. For example, in VS Code's user MCP configuration:

```json
{
  "servers": {
    "engram-local": {
      "type": "stdio",
      "command": "C:\\code\\engram\\.venv\\Scripts\\engram.exe",
      "args": ["mcp-local", "--config", "C:\\local-indexes\\engram-local.json"]
    }
  }
}
```

Use an offline agent for private source unless the repository owner separately authorizes sharing with the model provider. A local MCP transport does **not** make a remote model private. The server requires no account, token, or Supabase connection. It never writes to the indexed checkout. `fetch_source` reads the pinned Git object and verifies the reviewed file hash; an uncommitted edit or different HEAD does not silently change the indexed source.

- Use `list_repositories` and `get_status` to inspect available revisions and compare them with local HEAD. Refresh by generating and reviewing a new dry-run manifest, updating the configuration, and restarting the server.
- Use `search_code` with an exact identifier, repository-relative path, or natural-language question. An exact match verifies the indexed source and name/path, not functional equivalence. Natural-language hits are **potentially related**, not probabilities. With no lexical evidence, the default search returns `insufficient_evidence`.
- Use `fetch_source` with the returned repository and symbol ID. Optionally request a narrower range within that symbol. Use `get_related_symbols` to inspect recorded structural edges and separate unresolved references. File-scoped calls are not attributed to an individual function.
- To try the optional semantic ranker, install `pip install -e ".[semantic]"` and append `--model-dir C:\local-models\bge-small` with a trusted, already-downloaded Qdrant BGE-small v1.5 ONNX directory. Engram does not fetch model assets. Semantic search can rank weak candidates when no answer exists; no validated abstention cutoff is configured.

Run `python -m pytest -q tests/python/test_local_mcp.py tests/python/test_client.py` to exercise local stdio tools, committed-source verification, scope rejection, relationship reporting, and the unchanged hosted bridge.

See [the implementation brief](Engram_Implementation_Plan%20%282%29.md) and [the decision record](docs/decisions.md). Before any upload or cloud deployment, obtain explicit approval and complete the staged ingestion, secret-review, authentication, and live two-user isolation gates. Do not use privileged credentials in the client. No Supabase project, Vercel deployment, GitHub repository, or other cloud resource is created by these commands.
# engram
