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

See [the implementation brief](Engram_Implementation_Plan%20%282%29.md) and [the decision record](docs/decisions.md). Before any upload or cloud deployment, obtain explicit approval and complete the staged ingestion, secret-review, authentication, and live two-user isolation gates. Do not use privileged credentials in the client. No Supabase project, Vercel deployment, GitHub repository, or other cloud resource is created by these commands.
# engram
