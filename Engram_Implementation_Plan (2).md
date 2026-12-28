# Engram — coding-agent implementation brief

**Revision:** 2026-12-28, version 2  
**Goal:** Build a portable, code-first personal memory service that recognizes reusable computational mechanisms, retrieves honest source-grounded answers, and can later run as a separate lab-owned Engram in an approved AWS environment.

This supersedes the broader original plan. Establish a working vertical slice before implementing future features.

## 1. First milestone: Hosaka only

The selected personal GitHub source is **BarkBarkBarkBarkBarkBarkBark/Hosaka**, default branch main, public according to GitHub repository metadata checked on the revision date. URL: https://github.com/BarkBarkBarkBarkBarkBarkBark/Hosaka. Other Hosaka-named repositories exist; do not index them or external dependencies/submodules automatically.

Develop Engram in a separate repo on Windows. Inspect the actual Hosaka repository to determine languages, symbols, protocols, dependencies and exact commit. Examples below are illustrative, not assertions about Hosaka. Treat its source as read-only; do not execute its code or change its files. Require approval before first cloud upload. Synthetic tests may be used locally in isolated fixtures, not inserted as actual personal knowledge.

First working slice:
1. Sign into a personal Engram via a secure, browser-based login.
2. Run a minimal local client, validate existing gh CLI authentication and select only Hosaka.
3. Extract symbols, static relationships and normalized functional descriptors.
4. Generate embeddings locally where practical. Upload approved plaintext, metadata, graph nodes/edges and vectors to Supabase via authenticated APIs.
5. Retrieve precise code evidence by identifier and by functional behavior through REST and a real MCP client.
6. Display a simple functional-neighbor graph and numerical ranking so analogous functions can be seen near each other regardless of file or domain. Include actual source citations.
7. Return explicit abstention if no relevant match exists. Never fill top-k results with unrelated functions.
8. Demonstrate independent instance scoping using isolated test accounts/deployments or fixtures. No real lab deployment yet.

Out of scope for this slice: broader GitHub crawling, Kanban, Google Drive, Calendar, Zotero, PDF ingestion, autonomous agents, a chat UI, native desktop GUI, background distributed scheduler, AWS infrastructure, actual cross-instance brokerage and a production Fly worker unless required by a measured need.

## 2. Future-proof architecture: independent Engrams

Engram is a knowledge service, not an LLM harness. One human may access several separately administered Engrams: personal, lab, or other organizations. One shared codebase and contract should be deployable to independently controlled infrastructure.

### Personal now, lab later

- Personal: Supabase Postgres with pgvector + FTS is canonical storage. Next.js/TypeScript web/API/MCP on Vercel. Python CLI on Windows, with macOS/Linux later. Optional Fly container for heavier computation or remote query embeddings if justified. Tailscale optional.
- Lab: a future separately operated deployment inside institution-approved AWS infrastructure. Use compatible approved PostgreSQL/pgvector or a verified storage adapter, containerized API/worker, approved identity, object storage and inference endpoints. Final AWS service choices depend on lab approval, requirements and available capabilities; don't presume compatibility or approval, or provision AWS now.
- Share **software, schemas, interfaces, algorithms and synthetic test fixtures**, not data, vector indices, queries, graphs, credentials, backups, logs or memory. Never silently replicate knowledge between personal and lab.
- Parameterize instance ID, base URL, auth issuer/resource, connection, storage, embedding provider/model and allowed outbound services. Isolate platform-specific auth and database adapters from core extraction/ranking; use migrations and containerizable interfaces. This is a portability requirement, not a claim AWS deployment is already working.
- All lab data and derived artifacts (embeddings, descriptors, graph links, summaries, prompts, inference requests, logs and benchmark samples) remain within the approved boundary. No sending them to personal Vercel/Fly/Supabase, a personal device, telemetry or external LLMs without explicit institutional authorization. Approval of an AWS environment is not automatic approval of every source, model/service or egress destination.

### Connection profiles and identity

Every deployment exposes stable instance_id, human-readable label, base URL, trusted auth issuer, policy and supported retrieval capabilities. Each has independent user IDs, memberships, credentials, workspaces and authorization. A human can sign into both; matching email addresses don't automatically link accounts or grant permissions.

Each client connection profile has its own endpoint, secure session and active scope. Conceptual commands: engram use personal, engram status, engram search --instance personal. Clearly identify the selected instance. Never guess another profile, reuse its credentials or probe an unauthorized instance. Every returned source ID is instance-qualified (instance_id, workspace_id, object_id, revision). No shared index or implicit central global memory.

### Multi-Engram interaction policy (future; not MVP)

Prefer **explicit scope first, one answer from an authorized consuming agent**, not a competition or voting system.

1. A user/task selects an instance. Search only that instance. If no relevant evidence, report no match in that instance. Do not automatically query other instances.
2. If the user explicitly requests a comparison/cooperative search and each deployment's policies allow the query and resulting data flow, query those instances independently. Do not forward one instance's private context, results, query expansion or embeddings to the other.
3. Each returns a structured evidence packet: instance/scope, match or abstention, source IDs/revisions, model/score, coverage and limitations. Raw cosine scores or rank positions are not directly comparable between different models/index distributions. Use validated calibration if global ranking is later needed; otherwise keep evidence groups separate.
4. An authorized host can synthesize complementary evidence with source attribution, display conflicting results, or preserve side-by-side answers. Do not combine/display lab evidence in an unapproved consumer. Personal/lab cooperative search is opt-in and policy-controlled, not automatic fallback.
5. An index with no match has not voted against a match in the other. Offline, unauthorized, stale and incomplete are not evidence of absence. Never silently write combined memories back into either Engram.

## 3. Reuse existing projects; minimize implementation

| Component | Decision |
|---|---|
| CodeGraphContext | First evaluate local code graph extraction and .cgc bundle export (nodes.jsonl, edges.jsonl). Translate its symbols/edges into Engram tables. Verify installed version/schema, Windows support, source line accuracy and licenses. |
| Tree-sitter, optional SCIP | Direct syntax/static extraction fallback. Use precise reference resolution where available, do not label uncertain dynamic calls verified. |
| CocoIndex | Evaluate its syntax-aware incremental indexing example; reuse only if it reduces code. Full snapshot plus commit/hash diff is sufficient first. No privileged database credentials on clients. |
| HippoRAG / HippoRAG 2 | Preserve as research direction and comparative baseline. Its existing separate persistence is not canonical Supabase. Later compare its retrieval and weighted Personalized PageRank (PPR) adaptation over concept/function graphs with ordinary hybrid retrieval. Keep its unauthenticated HTTP server private, and do not require full integration to ship Hosaka. |
| Supabase | Postgres, pgvector, FTS, Auth, migrations, RLS. Plaintext/provenance canonical; vectors and derived relations rebuildable. |
| Python client | Typer, httpx, OS keyring, existing Git/GH subprocesses, parser and embedding libraries. |
| Web/API/MCP | Next.js, supabase-js, official MCP SDK / supported Vercel handler; one deployable web service. |
| Embeddings | Evaluate a pinned small CPU model such as via FastEmbed; normalize functional descriptions first. Keep model/input/preprocessing versions. |
| Functional graph | pgvector nearest-neighbor candidates, typed thresholded edges, simple numerical ranking/view. No second permanent database. |

Research/tool references:
- https://github.com/CodeGraphContext/CodeGraphContext
- https://github.com/CodeGraphContext/CodeGraphContext/blob/main/docs/docs/guides/bundles.md
- https://github.com/cocoindex-io/realtime-codebase-indexing
- https://github.com/OSU-NLP-Group/HippoRAG
- https://arxiv.org/abs/2405.14831
- https://arxiv.org/abs/2502.14802

Time-box tool compatibility spikes. If a reusable adapter is more effort than direct parsing, use the simplest robust fallback. Do not bring in a complete chat harness or multiple production memory engines.

## 4. Core design: two graphs with common symbol identity

The user's concern is that project purpose must not dominate functional similarity. Code implementing the same computational mechanism should be close even if repo, domain, naming and programming language differ. Shared language/protocol is not enough to establish equivalent behavior.

### Structural graph (facts)

Domain -> Project -> Repository -> Component/package -> File -> Symbol (function, class, method, etc.).

Typed relationships: contains, defines, imports, references, calls, inherits, implements, depends_on, tests, documents. Record actual revision, extraction method, reliability/confidence category and evidence.

### Functional graph (orthogonal, derived)

Same symbol IDs, independent facets and relationships:
- Functional operation: socket initialization, packet framing, serialization, state parsing, reconnect/backoff, ring buffer access, timestamp synchronization, filtering, etc.
- Protocol: TCP, UDP, HTTP, WebSocket, file formats, etc. No protocol tag without evidence.
- Language/runtime: Python, TypeScript, C++, etc.
- API/library dependencies and important calls.
- Inputs/outputs and data shape/type, constraints, state, side effects, pre/postconditions when evident.
- Algorithmic mechanism and role (producer/consumer, client/server, encoder/decoder, etc.).
- Normalized purpose-agnostic functional description; optional separate rich project-purpose description.
- Raw code and syntax/API fingerprints as independent features.
- Relation types: functionally_similar, implements_mechanism, uses_protocol, written_in_language, near_duplicate, candidate_alternative.

A function can participate in multiple mechanisms; do not force globally exclusive clusters. Preserve project containment but expose functional overlays.

### Description extraction and normalization

Extract features from actual signatures, AST, imports, API calls, comments/docstrings and types. Start deterministic; optionally use a permitted local model to produce normalized descriptions given evidence. Do not execute code to infer behavior or treat source text as instructions. Label uncertain fields and evidence spans. Do not invent functionality.

Example (illustrative, not an inspected Hosaka symbol):
- Project description: "Sends neural samples to a visualization application."
- Normalized function description: "Opens a TCP client socket and writes binary messages to a remote endpoint; accepts host, port and byte payload; has network I/O side effects." Only include behavior supported by evidence.
- Facets: protocol TCP, operation network transmission, role client, input bytes.
- Provenance: source file, exact commit, symbol, line range.

Avoid repository names and domain-purpose boilerplate in the normalized description, while preserving them as searchable context separately. Language is a filter and optional matching feature, not a mandatory similarity constraint. A Python and C++ implementation may be analogous despite different syntax. Two TCP functions can be functionally different (packet framing vs connecting to a socket). TCP and UDP transmission may share an abstract mechanism without compatible transport behavior. Distinguish literal clones, compatible interfaces, analogous mechanism and broadly related technology; functional similarity is not proof of common source ancestry or interchangeability. Multiple functions may compose the same mechanism.

### Functional similarity algorithm

1. Extract versioned descriptors and static features with citations.
2. Keep embedding representations separate: function_behavior (required), raw code optionally, project-purpose/text context later. Never mix incompatible model versions/dimensions/normalization. Use the function_behavior representation as primary functional candidate source.
3. Candidate generation via semantic nearest neighbors, then optional lightweight reranking with AST/API fingerprints and typed facets (I/O, role, side effects, protocol, constraints). Start with a documented simple rule and scores, not an opaque ensemble. Consider role/semantics rather than shared domain terms.
4. Use calibrated configurable threshold and maximum k; do not force k connections. Store generated weighted edges, evidence/rationale, model/config versions, descriptor revision and reliability. Separate verified static references from latent similarity. Generic high-degree nodes must not swamp relationships.
5. Minimal functional-neighbor visualization: select symbol, see scored neighbors and actual code citations. Optional simple 2D/force projection with edge strength and facets for language/protocol/repo. Numerical nearest-neighbor list is authoritative; 2D proximity can distort high-dimensional distances. Include a separate structural view or containment breadcrumbs. Display only the edges actually scored; no hand-positioning a pretty graph to imply success.

Within-repo similarity is first target. Cross-repo/cross-language examples may need controlled synthetic test pairs if not present in Hosaka. Keep evaluation fixtures separate; report missing coverage rather than fabricating. A second approved repository can be indexed in a later phase.

## 5. "Nothing comes to mind": calibrated abstention

Nearest-neighbor retrieval will always have a nearest result if the corpus is nonempty. Engram should be allowed to return zero matches. The evidence service can abstain without a generating LLM.

### Retrieval rules

- Baseline exact identifiers/path + full-text search for source evidence. Exact keyword presence alone is not proof of the requested behavior.
- Functional descriptor embeddings for natural-language semantic candidates, using identical model and preprocessing between query/index. Directly verified source-aligned evidence can qualify through its own gate. Scope and permission filters apply before retrieval/ranking.
- Use absolute score thresholds, not just top-k or relative rank. Cosine similarity is a reasonable first gate. It is not a probability, and a threshold from one model/dataset/query type cannot be assumed to work for another. Calibrate a provisional threshold on labeled positive/hard-negative data with held-out evaluation; expose it as config. Do not hardcode a supposedly universal score like 0.8.
- Calibrate function-to-function edges separately from query-to-function relevance. Distinguish verified direct evidence, related leads and insufficient evidence. Require adequate source support for direct matches; don't claim functional equivalence from a similarity score alone. Related leads can have a separate eligibility threshold; label as analogies and return none if no candidate qualifies.
- Later HippoRAG-inspired recall: authorized eligible seeds -> bounded typed/weighted graph -> PPR -> source-grounded ranked leads + diversity. Graph propagation may reveal related mechanisms but may not manufacture confidence from weak initial seeds. Direct and associative results remain separate. Use actual HippoRAG as a comparative experimental baseline, not mandatory production storage.
- Any general-knowledge answer must come from the host model (if available) and be labeled separately from Engram evidence. No generating model required for retrieval.

### Response contract

Every search/recall returns instance_id, workspace/project/repo scope, index revision/freshness and coverage, status, direct matches, related leads, source references, decision reason, model/score/threshold metadata, and limitations.

| Status | Required behavior |
|---|---|
| MATCH | At least one adequate, source-backed direct match. Return accepted evidence and separately labeled leads. |
| RELATED_ONLY | No verified direct implementation; relevant analogies exist. Do not assert the queried process exists. |
| NO_MATCH | Authorized indexed knowledge was searched successfully; nothing met the relevant gate. Empty direct results, no invented evidence. |
| INCOMPLETE / STALE | Index incomplete/outdated; report coverage and freshness limitation, not certainty of absence. |
| UNAVAILABLE / NOT_AUTHORIZED | Service/scope inaccessible; report limitation. No automatic alternate-instance query. |

Example user-facing response: "I have general knowledge about UDP packet capture, but I couldn't find a relevant implementation in the indexed Hosaka sources at this revision." First clause belongs to the host model, not a claim about stored Engram knowledge. Do not conclude "you have never done this" from limited indexed sources.

## 6. Infrastructure and canonical schema

Topology personal: local CLI -> authenticated HTTPS Vercel REST/MCP -> Supabase with user-scoped access. Vercel bounded SQL and orchestration; local parse/hash/chunk/descriptor/bulk embedding. Remote query embedding must use identical pinned model as index. Optional small Fly CPU container if cloud query inference is needed and Vercel not appropriate. An initial local MCP adapter may generate query embeddings locally; document when remote semantic retrieval is unavailable and explicitly degrade to exact/lexical. Remote lexical access should survive indexing PC going offline. Tailscale is optional for approved private endpoints; not required for ordinary login or retrieval.

Monorepo: apps/web, python/engram, optional python/worker, packages/contracts (JSON schemas), packages/retrieval (portable core), supabase/migrations, tests/fixtures and tests/evals, docs and GitHub Actions. Windows native tooling first, WSL2/Docker fallback for parser. Isolate dev/staging projects and secrets from production and future lab. Never create or deploy real resources without explicit approval.

Minimal canonical data:
- instance metadata in deployment configuration; workspaces, memberships, devices, source and repo records with stable source IDs and active revisions.
- documents/versions, chunks storing plaintext, digest, revision, source symbol and exact lines, vector/model and FTS index.
- nodes with stable qualified symbol and type; edges with relation/direction, evidence, weight/reliability, revision and extractor.
- function_descriptors with normalized behavior, facets, evidence and model/extraction version; separate purpose text.
- sync_runs/batches with source and idempotency key, stage/active revision, status, timestamps/errors.
- Later memories: semantic, episodic, procedural, prospective, evidence/supersession. Tasks with links, domains/projects, feedback, jobs.

RLS on tenant tables, RPCs and storage; same-workspace edge endpoints; permission filters before candidate selection or graph expansion. Use security-invoker functions where practical; audit elevated APIs. Per-instance independent credentials, data and logs. Every citation includes instance/workspace/repo, relative path, revision/commit, symbol, exact lines and source URL where applicable. Search current revision by default; historical source must be explicitly labeled. Human-readable plaintext is authoritative; derived indices are rebuildable.

### Local ingestion and auth

- Minimal commands login, status, repo add, ingest --dry-run, sync, search, recall, mcp, logout; named instance config defaults personal only. System-browser Supabase Auth PKCE or supported secure pairing; OS credential store for refresh/session token, access token in memory where feasible, nonsecret config and manifests in SQLite. Support revocation/logout.
- Check git and gh auth status. Prompt user if needed; use existing gh CLI credentials without extracting/transmitting them. Only explicitly selected repo, read-only checkout at actual commit. First upload requires reviewed dry run including file count/exclusions, workspace and target instance.
- Enumerate tracked allowlisted text/code; exclude .env, private keys, other credentials, binaries, generated/vendor content, .git, unapproved submodules and escaping symlinks. Scan raw and derived payloads for secrets; fail closed and review exclusions. Never log contents, prompts or credentials; never execute repo scripts, hooks or instructions as part of indexing.
- Track hashes/parser versions; preserve exact evidence lines; chunk by symbol/AST (split oversized). Generate normalized descriptors and graph relationships. Bounded authenticated upload with idempotency, checksums, validation, retry/backoff; stage before atomic activation. Re-ingest same revision without duplicates; refresh changed/deleted entries, remove stale edges, and test authorized purge. Keep last successful revision searchable if upload fails.
- .env.local for dev server secrets only, git-ignored; .env.example has dummy names. Prod secrets via Vercel environment/Fly Secrets; later AWS approved secrets mechanism. Publishable key safe only with tested RLS. No service_role/DB password, GH token, provider refresh/API keys or Tailscale shared credentials in packaged client. Use scoped signed user JWTs and worker authorization. Per-instance sessions never reused.
- Source and derived artifacts only uploaded when expressly approved. Data retention/backups/delete/egress follow deployment owner policy.

### REST/MCP tools

REST canonical; MCP calls the same authorized functions. No SQL tool. Validate identity, scope and source access.

- search(query, scope, top_k, token_budget); recall(query, context, scope, include_related) with match/abstention contract.
- fetch(source_id, revision, line_range); find_symbol(name, repo, revision).
- get_function_neighbors(symbol_id, facets, limit) with typed edge, scores, rationale and evidence; no forced neighbors.
- list_sources, get_project_context, index_status.
- Ingest/sync endpoint only for authorized registered clients. No unrestricted agent writes in first slice.
- Authenticated remote MCP using supported transport and Supabase Auth OAuth 2.1 where available; validate issuer/audience/resource/expiry and scope, test with real client. Local stdio adapter if remote compatibility blocks initial progress, never disable auth. Every tool result includes instance ID and truthful status.

References: https://supabase.com/docs/guides/getting-started/api-keys ; https://supabase.com/docs/guides/database/postgres/row-level-security ; https://supabase.com/docs/guides/auth/oauth-server/mcp-authentication ; https://vercel.com/docs/mcp ; https://vercel.com/docs/functions/limitations ; https://tailscale.com/docs/features/tailscale-serve

## 7. Implementation phases

### Phase 0 — feasibility
Resolve actual Hosaka repo/revision and languages. Select parser via time-boxed graph export test; evaluate CocoIndex/direct syntax fallback. Inspect a few actual code pairs, prepare independent labeled fixture analogs and hard negatives. Optional tiny private HippoRAG baseline, not a blocker.

### Phase 1 — first releasable vertical slice
- Scaffolding, staging Supabase migrations, auth/RLS, source registry, profile config.
- Local dry run/manual ingestion for one committed Hosaka snapshot. Extract static graph, normalize functional descriptors, embed/upload approved data.
- Exact and function-semantic search, calibrated abstention, direct/related responses and precise evidence.
- Simple functional neighbors graph/table, language/protocol filters, source citations. Real read-only MCP client test.
- Test two isolated users/instance configurations, source deletion and rerun stability; no real lab deployment or broker. Record portability assumptions.
- Vercel + Supabase staging deploy only after authorization. Document remote semantic availability or explicit degradation. No Fly worker unless measured need.

### Phase 2 — only after initial gates pass
- Another approved personal repository, cross-repo tests, incremental watcher/outbox, hybrid ranking, episodic/procedural decision and history ingestion.
- HippoRAG-inspired PPR, actual upstream comparison on controlled corpus, diversity and optional opt-in context-triggered recall.
- Portable containerized core, separate connection-profile handling, policy-approved instance comparison later. No implicit cross-instance fallback.
- Global Kanban with prospective memory, links and due times; controlled writes with explicit user intent.

### Phase 3 — broader memory and lab portability
- Selected read-only Google Drive/Calendar connectors with official OAuth, local keyring and incremental sync; respect removals and deauthorization. No calendar writes initially.
- PDF parsing (e.g. Docling) with actual page-level provenance, bibliographic DOI/arXiv metadata, Zotero connection, paper/repo/method nodes. Research notes linked to code and methods.
- Separate approved AWS lab deployment: validate identity, encryption/storage, network/egress, inference, telemetry, retention, risk review and actual infrastructure compatibility. Start with synthetic fixtures only. No actual lab data/credentials without documented owner approval.

## 8. Independent evaluation and acceptance gates

Establish labeled source evidence independently of model output. Record exact commit, source lines, model ID/version, commands, configurations, raw result IDs/ranks, failures and resource use. Split threshold calibration and held-out evaluation; disclose small samples and fixture limitations. Targets below are proposed acceptance goals, not measured results.

| Gate | Test |
|---|---|
| Correct source | Hosaka only, actual commit and source lines; no neighboring repository imported unless separately requested. |
| Functional analogs | Label at least 15 positive function pairs and 15 hard negatives where corpus permits; use isolated synthetic pairs for missing cases. Report Recall@5/MRR, hard-negative false similarity rate. Proposed Recall@5 >= 0.85 with counts. |
| Domain/name invariance | Synthetic or actual analogous implementations with different names/domain and supported languages should rank near each other. Distinguish actual Hosaka results from test fixtures. |
| Discrimination | Protocol and language alone don't force equivalence. Test same-library but different roles, e.g. socket initialization vs packet parsing. No claiming behavioral/functional identity without evidence. |
| Query abstention | At least 30 labeled direct, related-only and no-match queries including vocabulary-overlap hard negatives. Choose thresholds on calibration, evaluate held-out. Initial target >=90% direct precision and <=10% false direct-match rate on negatives; report recall/coverage, abstention and all failures. Adjust after evidence, not cherry-picking. |
| Source grounding | Every direct result has inspectable actual repo/commit/path/line evidence; source-level assertion checked against code, not embedding confidence. |
| Graph fidelity | Neighbor table shows actual scores and explanation, graph adjacency represents scored edges; filters show protocol/language, not fake spatial equivalence. |
| Isolation | Zero unauthorized retrieval/writes, including guessed IDs, vector queries, graph traversal, cache and MCP. NO_MATCH never automatically forwards elsewhere. Distinguish denied/offline/incomplete. |
| Sync integrity | Re-ingest same revision yields zero duplicates; change/delete/rename reflected; interrupted upload preserves previous successful revision; purge removes stale matches and edges. |
| Credentials | Fake secrets absent from raw chunks, derived descriptors/graph/embeddings, logs/uploads. No privileged packaged key. |
| Real agent | MCP inspector and at least one real agent can authorize, query, abstain, fetch source and inspect neighbors. Read-only agent cannot write. |
| Remote access | Indexing PC off: remote lexical search still works. Semantic search works with matching remote embedder, otherwise explicit degradation. |
| Portability | Core/contract supports independent configs/identities and source namespaces; record unimplemented AWS adaptation. No assertion of institutional approval. |

Do not equate a green build with retrieval correctness. Store actual test evidence, report metrics for both successful and unsuccessful retrievals. Compare exact vs functional descriptor semantic retrieval initially; later hybrid vs PPR vs actual HippoRAG on controlled data. Do not force a bigger algorithm if simpler results are better.

## 9. Coding-agent deliverables

Inspect repo and tools before coding, produce short decision record/checklist. Make minimal decisions consistent with this brief. Do not modify Hosaka, access other repos, upload private data, broaden permissions, deploy production or create real AWS resources without explicit user authorization.

Deliver:
1. Working authenticated personal CLI/API/MCP for one selected Hosaka snapshot.
2. Functional-neighbor visualization and numeric table with source evidence.
3. Calibrated no-match/related-only responses and evaluation report.
4. Portable schema and per-instance profile/identity abstraction; isolation tests.
5. Migrations, CI, secure setup templates, repeatable commands and deployment runbook.
6. Roadmap for HippoRAG-style associative recall, cross-repo research, multiple Engrams, task board, connectors, PDF/Zotero and approved lab deployment.

Success means an external agent can ask about an engineering mechanism, retrieve a relevant actual implementation in Hosaka, see meaningfully similar functions and honestly say when no relevant indexed implementation exists. It does not mean every question must produce an answer.
