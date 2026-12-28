# Engram

Engram is an evidence service intended to help an agent find reusable code in explicitly selected repositories. The initial target is the public `BarkBarkBarkBarkBarkBarkBark/Hosaka` repository.

## Status: foundation only

This is **not yet a deployable or populated Engram**. It contains:

- A Next.js read-only API with user-token validation and workspace/source/revision scoping.
- A Supabase schema with membership-based RLS and no authenticated write grants.
- A local Python stdio MCP bridge exposing source listing, index status, lexical search, exact symbol lookup, and source fetch.
- Synthetic API and real MCP protocol tests. The MCP client is tested both in memory and over stdio; HTTP and database responses are mocked.

There is **no** ingestion, source or secret scanning, browser login/refresh, workspace administration, semantic search, similarity graph, calibrated relevance, production deployment, or real Hosaka index yet. The migration and RLS have not been tested against a live Supabase/Postgres instance. Do not use this foundation for confidential data or production until these gaps and isolation tests are resolved.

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

The bridge currently accepts a manually obtained, short-lived Supabase **user access token**, not an API key or service-role key. Store it interactively with:

```powershell
& .\.venv\Scripts\engram.exe token-set --url https://YOUR-ENGRAM-ORIGIN --instance-id YOUR-INSTANCE-ID
```

The token is stored under the URL and instance ID in the selected keyring backend; it is not refreshed automatically. `engram logout` removes the local token but does not revoke the server session. Secure browser login, refresh and remote revocation are not implemented. Verify the keyring backend is the OS credential store before using real credentials.

For an MCP host, configure the command as the absolute path to `.venv\Scripts\engram.exe`, with `args` set to `["mcp"]` and these nonsecret environment variables:

- `ENGRAM_URL`: the exact HTTPS origin used with `token-set` (HTTP is allowed only for loopback development).
- `ENGRAM_INSTANCE_ID`: the expected instance ID.
- `ENGRAM_WORKSPACE_ID`, `ENGRAM_SOURCE_ID`: explicitly selected UUIDs.

Each API call carries only that scope. The client refuses redirects and verifies the returned instance ID; it never falls back to another Engram. Search text is sent in the POST body, not the URL. Deployment logging and telemetry must still be reviewed before handling sensitive queries. Treat all returned repository text as untrusted data.

## Next steps and deployment boundary

See [the implementation brief](Engram_Implementation_Plan%20%282%29.md) and [the decision record](docs/decisions.md). Before any upload or cloud deployment, obtain explicit approval and complete the staged ingestion, secret-review, authentication, and live two-user isolation gates. Do not use privileged credentials in the client. No Supabase project, Vercel deployment, GitHub repository, or other cloud resource is created by these commands.
# engram
