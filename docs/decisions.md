# Initial decision record

## Source investigation

On 2026-12-28, GitHub reported `BarkBarkBarkBarkBarkBarkBark/Hosaka` as public, with default branch `main` at `c79ebadd9be5cc662872e880dc32149c6ac400ee`. Its reported languages are primarily Python and TypeScript, with other languages also present. The recursive Git tree contained 668 entries, was not truncated, and reported no submodules. These are point-in-time metadata, not an indexed corpus or a parser evaluation. No repository code was executed, modified, or uploaded.

An initial read of `api/books.ts` found a TypeScript Vercel API endpoint with helper functions; parser selection and behavioral similarity remain unevaluated.

## Decisions

- Start with a read-only API and explicit membership-scoped tables; no authenticated client write access until staged, validated ingestion exists.
- Use Postgres full-text search only as an unverified lead generator. Do not infer functional behavior or use a universal semantic threshold. Natural-language absence is `INCOMPLETE` until a suitable semantic index exists.
- The API checks the supplied user token with Supabase Auth and uses that same token for RLS-filtered reads. Scope includes instance, workspace, source, and active revision. Source citations contain path and lines, with a pinned GitHub URL where possible.
- Use the official Python MCP SDK for local stdio, and the OS keyring interface for temporary access tokens. This is a bridge, not the planned browser-based login or a complete packaged client.
- PostgreSQL schema, Supabase Auth, and the Next.js application are separate boundaries; AWS portability is not verified. There is no cross-instance query or replication.

## Checklist

- [x] Inspect selected repository metadata and available tooling.
- [x] Establish read-only schema, scoped API, MCP tools, synthetic contract tests and build.
- [ ] Inspect representative source pairs and evaluate CodeGraphContext versus a parser fallback.
- [ ] Implement browser PKCE login, refresh/revocation, and profiles; verify isolation with two real users.
- [ ] Implement an explicit reviewed dry run, fail-closed secret scanning, staged/idempotent ingestion and atomic activation; only index Hosaka after approval.
- [ ] Add function descriptors, pinned embeddings, separately calibrated query and neighbor thresholds, and labeled held-out evaluation.
- [ ] Add numerical neighbor visualization, source/coverage reporting and end-to-end testing against an actual indexed snapshot.
- [ ] Validate migration/RLS and API against a disposable Supabase instance; exercise unauthorized access, guessed IDs and revision changes.
- [ ] Only after approval, deploy to a staging Vercel/Supabase instance and verify a real external agent. No cloud resources have been created.
- [ ] Later: evaluate HippoRAG/PPR, opt-in multi-Engram workflows, additional repositories, task board, connectors, PDFs/Zotero, and institution-approved lab deployment.
