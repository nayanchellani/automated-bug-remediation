# Triage Engine — Build Progress

The local demo now captures browser and server errors, matches them to uploaded source, and shows a Gemini repair in the dashboard. **Verification is static only.** A passing patch still needs human review and runtime tests before anyone applies it.

## 2026-12-31 — Public SDKs and release automation

- Published [npm 0.1.0](https://www.npmjs.com/package/triage-engine-sdk) and [PyPI 0.2.0](https://pypi.org/project/triage-engine-sdk/0.2.0/) as `triage-engine-sdk`. The downloaded npm archive, Python wheel and source archive matched the local builds by SHA-256. The browser import is `triage-engine-sdk/browser` and Python uses `import triage`.
- Updated the demo, dashboard, package metadata, lockfiles, licenses and installation guides. The README links both registries and SDK CI through live badges. Reporting needs a telemetry key and a reachable backend. Automatic source matching also uses a release ID and a separately authorized snapshot upload.
- Added independent [npm](.github/workflows/publish-node.yml) and [PyPI](.github/workflows/publish-python.yml) releases. Tags must match the manifest version and point to a commit on `main`. The GitHub environments restrict deployments to `sdk-node-v*` for `npm` and `sdk-python-v*` for `pypi`. Only the publishing jobs can request OIDC tokens.
- Verified the Node and browser entry points, CLI upload and Express demo. Ten Python SDK tests passed with the installed wheel. Both Python archives passed strict Twine checks. [SDK CI](https://github.com/nayanchellani/automated-bug-remediation/actions/runs/52960626576) tested both packages and uploaded the artifacts. Workflow lint passed. Both tag checks accepted matching versions and rejected mismatches and commits outside main.
- **Before the next release**, confirm the trusted publisher settings on both registries using the [release checklist](docs/sdk-releases.md). No live automated publication was attempted. Ordinary merges run CI without publishing.

## 2026-12-30 — PR #7 integration

Integrated @pratyushnakli’s original commits on a separate branch. Preserved the overlapping-copy guard from #6 and resolved the changelog conflict. Added coverage checks for incomplete pnpm graphs, scope-aware TypeScript declarations, Python undefined-name comparisons, safe authentication errors and retention of standalone scans. Archive cleanup failures now reach the server log. Migration 015 stops before narrowing oversized values. See [rollback guidance](CHANGELOG.md#unreleased).

Retained the keyboard file tree and highlighted code views. Removed unused component examples and Motion. The local production build emitted 15 assets totaling 1.55 MB, down from 337 assets totaling 11.48 MB in the proposed PR. These sizes include lazy-loaded grammars and fonts.

| Check | Result |
| --- | --- |
| Docker backend | 95 passed, three opt-in live checks skipped, three dependency warnings. Tested against disposable PostgreSQL with pgvector. |
| Migration | Schema check passed. A 201-character dependency name blocked downgrade without data loss. A compatible downgrade, upgrade and schema check then passed. |
| Frontend | Nine tests passed, including clipboard and 422 handling. Build and lint passed. |
| Chrome, Docker and Gemini | Both auth forms stayed usable on 422. The demo sent browser and Express exceptions, retrieved five documentation hits, completed a full scan with one finding and 97/100, and matched release v1.0.0. Gemini proposed an empty array in server.js on the first attempt. Static checks passed and history survived reload. Checked all seven sections at desktop, tablet and mobile widths. |
| Python SDK live checks | Flask and Django passed. FastAPI captured and matched the incident but two chat requests failed. A repeat with diagnostic logging passed. The underlying provider error was not confirmed. |

Generated patches were reviewed as static suggestions only. No generated patch was applied or executed.

## 2026-12-26 — Redesigned dashboard and live Gemini verification

The [project shell](frontend/src/components/ProjectShell.tsx) replaces horizontal tabs with a collapsible sidebar, a mobile menu and a fluid workspace. The top bar contains the text-only brand, project selector and project creation. Sign out sits at the bottom of navigation. Incidents open in a drawer, with stacked rows on narrow screens. [Login and signup](frontend/src/components/AuthLayout.tsx) share the split layout, local Geist fonts and a diagnostic animation that respects reduced motion.

**The final Chrome run passed end to end.** Docker Compose served Vite, FastAPI and PostgreSQL. The Express demo ran locally. The backend included a pre-existing, uncommitted change to `backend/app/core/rag.py`. This frontend commit excludes that change. The test explicitly indexed documents before retrieval.

| Check | Observed result |
| --- | --- |
| Session and navigation | Checked protected redirects, signup validation, login, refresh, project switching, desktop and mobile sign-out, sidebar collapse and all six sections at 1320, 768 and 360 px. No page overflow or uncaught dashboard errors in the final run. |
| Keys and upload | Created separate upload and telemetry keys. The CLI uploaded eight files under release `v1.0.0` from a temporary demo copy including the README walkthrough. No `.env` appeared in the snapshot. PostgreSQL confirmed zero active keys across the three test projects after revocation. |
| Incident capture | The browser handler at `Counter.jsx:85` returned HTTP 202 from ingestion. The dashboard also displayed the Express error at `server.js:67`. Opening that row selected the matching release and snapshot automatically. |
| Retrieval and scan | `gemini-embedding-2` indexed two files into six chunks. Search returned five hits. The streamed full scan completed with two findings and a health score of 87/100. |
| Repair and history | Two of three live `gemini-3.5-flash-lite` requests produced a patch that passed static checks in one attempt. Both replaced the undefined items value with an empty array in `server.js`. Reopening the incident after reload restored the result. No patch was applied or executed. |
| Local checks | Production build with TypeScript, Oxlint, two replacement tests and both demo tests passed. |

The first run timed out after repair review because the test looked for incident rows while API keys & telemetry was still open. The corrected test checks that project switching preserves the section, then opens Runtime incidents. The second run recorded a Gemini chat failure. HTTP 201 meant an attempt was saved, and its status was `failed`. The provider cause was unavailable. The final run passed without a product code change.

## Earlier verification

| Check | Recorded result |
| --- | --- |
| Docker and PostgreSQL | All four Compose services started. Alembic applied migrations 001–012 on a fresh database. The local credential rotation preserved all 4 users, 7 projects and 11 repairs present before the change. |
| Backend | 57 tests passed including FastAPI under Python 3.12 against disposable PostgreSQL with pgvector. Both native framework tests passed in separate live Gemini runs. Three dependency deprecation warnings appeared in the 57-test run. |
| Demo and SDK | Both demo tests passed. Node and browser SDK test scripts passed against built output. |
| Frontend | Production build, source lint, TypeScript checks and both [diff replacement tests](frontend/tests/replacement.test.mjs) passed. |
| Live Chrome capture | The handler exception at `Counter.jsx:85` reached ingestion with HTTP 202. The same run captured the server exception at `server.js:67`. Earlier runs also captured an unhandled rejection and a React render failure. |
| Live indexing and scan | The demo upload contained 7 files and excluded `.env`. Gemini indexed one document. The full scan reported 87/100 and two findings, including a HIGH advisory for `body-parser` 1.20.8 with a reported fix in 1.20.9. Future scans may differ. |
| Live repair | Release `v1.0.0` selected the matching snapshot. After the scope fix, Gemini changed only `const items = undefined` to `const items = []` in one attempt. The dashboard showed one diff section and `static_passed`. An earlier run confirmed history survived a reload. No generated patch was applied or executed. |
| Model evaluation | Gemini matched all five synthetic references and passed all five static checks. OpenAI passed mocked integration tests. Live OpenAI evaluation was skipped because no key was available. See [evaluation method and limitations](eval/README.md). |

## Phase 0 — Local environment and database

[Docker Compose](docker-compose.yml) runs PostgreSQL 16 with pgvector, a disposable test database, FastAPI and the Vite frontend. The Python 3.12 backend image includes Node 22 and Babel for analysis. The Express demo runs separately. See [setup and upgrade instructions](README.md#local-setup).

| Location | Purpose |
| --- | --- |
| Root `.env` | Separate development and test database names, users and passwords. See [database template](.env.example). PostgreSQL ports 5432 and 5433 bind to localhost. |
| `backend/.env` | JWT signing key, token lifetimes, Fernet encryption key and optional provider defaults. See [backend template](backend/.env.example). |
| `demo-app/.env` | Use separate telemetry and upload keys. The Node CLI reads `TRIAGE_UPLOAD_KEY`. The Express server reads process environment variables, so load the file when launching it. |
| PostgreSQL and `backend/storage/` | PostgreSQL holds application records, encrypted project provider keys and vectors. Uploaded ZIP files live on disk. |

All three environment files are Git-ignored. Compose no longer overrides the JWT signing key with a placeholder. The [settings loader](backend/app/core/config.py) requires at least 32 characters, builds the database URL from environment values and permits an explicit `DATABASE_URL` override. Alembic handles escaped URL characters. SQLAlchemy hides query parameters and disables SQL echo.

The existing PostgreSQL role password and JWT signing key were rotated. Existing sessions require a fresh login. The Fernet key stayed unchanged so saved provider keys remain readable. Changing an initialization variable alone does not update a role on an existing volume.

The [test fixture](backend/tests/conftest.py) uses the test settings or an explicit `TEST_DATABASE_URL`. It rejects the application database name and requires a separate name ending in `_test`. Tests create and drop mapped tables. Migration checks run separately.

## Feature 1 — Authentication and user-owned projects

- Registration creates the user and default project in one transaction. [User services](backend/app/services/user_service.py) use Argon2 hashing and verification without a fallback stub.
- [Auth routes](backend/app/api/routers/auth.py) support registration, login, refresh and logout. The defaults are 15-minute access tokens and 7-day refresh tokens in HTTP-only cookies.
- Projects belong directly to users. Owners can create, list, view and delete projects. Audit, orchestration, retrieval and repair routes return 404 for projects outside the current account.
- The [Axios client](frontend/src/lib/api.ts) keeps access tokens in memory, shares one refresh request across concurrent 401 responses and retries the original requests. Protected routes restore the session on startup.

## Feature 2 — API keys, ingestion and the demo

- [Project keys](backend/app/api/routers/projects.py) are shown once, stored as SHA-256 hashes and revocable. A project row lock enforces the five-active-key limit. Clients send `X-API-Key` and can call `GET /sdk/validate`.
- [Ingestion](backend/app/api/routers/ingest.py) accepts `POST /ingest/error`, limits requests to 100 per minute per key and atomically updates incident counts. The 64 KiB guard returns 413 for oversized payloads and 400 for malformed `Content-Length` values.
- New fingerprints include the release and a version marker. Identical errors from different releases stay separate. Existing incidents may combine releases, so the dashboard requires manual matching for those rows.
- The dashboard polls owner-scoped incidents while the incident tab is visible, supports pagination and reports paused updates. Switching projects clears the previous view and cancels initial data requests.

### Python SDK, FastAPI, Flask and Django

The [Python SDK](sdk-python/README.md) captures uncaught main-thread, worker-thread, asyncio and HTTP exceptions. It also supports manual reporting. It sends scrubbed frames innermost first, batches repeats, bounds queue size and flushes on exit. The CLI uploads source without Node. Version 0.2.0 builds and installs as a wheel with no required runtime dependencies. All ten SDK tests passed in Docker with Flask and Django installed.

The [live integration test](backend/tests/test_python_sdk.py) uploaded the [demo](demo-app-python/app.py) and captured all four failure types. Twenty requests produced one KeyError incident with count 20 at `app.py:27`. Release matching selected the Python snapshot. Gemini proposed `profile.get("email")` on the first attempt. Static checks passed. The patch was never applied or executed.

The native [Flask](sdk-python/README.md#flask) and [Django](sdk-python/README.md#django) integrations subscribe to each framework's `got_request_exception` signal. They preserve framework error handling, send the request method and route template, and avoid reading request bodies or query parameters. Handled exceptions still need manual capture. Each integration is optional.

The [WSGI test driver](sdk-python/tests/exercise_wsgi.py) ran each demo in a separate Docker process with real HTTP requests. It installed the receiver twice to check for duplicates. Each demo returned one expected 404 and three expected 500 responses. Only the three crashes were counted, grouped into one incident per demo. Tests checked the source line, release match, saved repair and diff history through the API.

| Demo | Captured exception | Gemini suggestion | Verification |
| --- | --- | --- | --- |
| [Flask 3.1.3](demo-app-flask/app.py#L19) | `KeyError` at `app.py:19` | Return `user.get("email")` for a missing email | `static_passed` on rerun |
| [Django 5.2.20](demo-app-django/app.py#L25) | `ZeroDivisionError` at `app.py:25` | Return zero when the scores list is empty | `static_passed` |

Two earlier Flask repair runs failed. One reported a provider request failure without a specific cause. The successful Flask and Django runs each used one generation attempt. Both passed edit scope and Python syntax checks. Neither generated patch was applied or executed.

### Node and browser SDKs

The [Node SDK](sdk-node/src/index.ts) captures process and Express errors. The [browser SDK](sdk-node/src/browser.ts) handles window errors and rejected promises, parses common browser stack formats, limits payloads and flushes queued events on page hide. Both use the [shared scrubber](sdk-node/src/scrub.ts) and [payload limits](sdk-node/src/payload.ts). Both upload CLIs exclude nested build and dependency directories.

The [demo server](demo-app/server.js) now starts correctly and deliberately triggers a real ReferenceError. The [demo page](demo-app/public/index.html) requests anonymous CORS for both CDN React scripts. Without it Chrome exposed only `Script error.` to the SDK for the handler failure. [Regression tests](demo-app/server.test.js) cover the route and script attributes.

## Feature 3 — Snapshots, structure and libraries

- Run `npx triage push --release BUILD_ID` with the same unique identifier as the SDK's `release`. The [CLI](sdk-node/bin/triage.js) reads ignore rules, creates a ZIP and uploads it with an optional release of up to 100 characters.
- [Snapshot ingestion](backend/app/api/routers/snapshots.py) checks archive paths and limits uploads to 20 MiB compressed, 100 MiB uncompressed and 5,000 files. The server rebuilds new archives from allowed entries before hashing and storing them. Existing ZIPs were left unchanged.
- The three newest snapshots are retained. Pruning preserves shared archives still referenced by retained snapshots. Owners can list snapshots and archive availability, view the latest tree and inspect dependencies.
- The [manifest parser](backend/app/core/manifest_parser.py) prefers usable npm and pnpm lockfiles in the same directory or workspace, handles nested installations and preserves distinct versions. Python requirements with extras retain exact pins. Ranges are not treated as installed versions.

## Feature 4 — Dependency vulnerability audit

The [OSV client](backend/app/core/osv.py) batches exact npm and PyPI versions in groups of 100. It follows per-query pagination up to 20 pages, deduplicates advisory IDs and fetches full records with up to eight concurrent requests. Batch results alone lacked the severity and fix data needed by the dashboard.

- CVSS v2, v3 and v4 scores and advisory labels inform severity. Missing severity displays as `UNKNOWN`.
- Fix suggestions match the affected package, ecosystem and installed version range. Missing evidence leaves the fixed version unset.
- Skipped pins, interrupted queries, unavailable details and unknown severities produce explicit coverage warnings. Partial results retain available findings.
- The [audit routes](backend/app/api/routers/vuln_audit.py) start audits, return the latest result and filter vulnerabilities by severity. The Security tab links to advisories and distinguishes incomplete results from clean scans. [Offline tests](backend/tests/test_osv_offline.py) cover API response shapes, ranges, pagination and failure handling.

## Feature 5 — Static code analysis

The [Babel analyzer](backend/analyzer/analyze.mjs) parses JS, TS, JSX, TSX and supported JSON files without running uploaded code. It reports syntax errors, undefined names and unreachable code with source locations and snippets. The [runner](backend/app/core/analyzer_runner.py) uses a temporary directory, extraction limits and a subprocess timeout.

The Code Analysis tab supports scans, filters and finding details. Analyzer output now reports truncation so repair checks can distinguish incomplete coverage from a pass. Python syntax checks are available for repairs only.

## Feature 6 — Scan orchestration and scoring

[Orchestration](backend/app/core/orchestrator.py) runs dependency and static checks concurrently. The dashboard tracks progress through server-sent events. The API exposes `/orchestration/run`, `/orchestration/latest` and `/orchestration/history` under the project.

Previously a failed stage could produce a perfect score. The combined score is now withheld for partial or failed runs. The dashboard shows a score only for a completed run with a numeric result.

## Feature 7 — Runtime correlation and source selection

| Situation | Behavior |
| --- | --- |
| Static finding | Use the snapshot recorded on the original scan. Never substitute the latest upload. |
| One retained snapshot matches the incident release | Select it automatically within the same project. |
| Missing release, multiple matches or legacy incident | Let the owner choose a retained snapshot. |
| Missing archive or unresolved selection | Block repair until a suitable snapshot is available. An invalid or foreign selection returns 404. |

The [incident context route](backend/app/api/routers/projects.py) and [repair route](backend/app/api/routers/repair.py) accept a manual `snapshot_id`. Context, nearby findings, retrieved documents and the repair use the same source version. Dashboard history is filtered to the selected snapshot.

[Source matching](backend/app/core/context_slicer.py) normalizes paths, rejects ambiguous basename matches and preserves leading dots so hidden files cannot alias visible files. Babel locates enclosing JavaScript functions and routes. Python context uses indentation heuristics. [Regression tests](backend/tests/test_snapshot_release.py) cover release grouping, manual selection, unavailable archives and hidden files.

## Feature 8 — Custom retrieval and embeddings

[Retrieval](backend/app/core/rag.py) keeps document extraction, overlapping chunks and pgvector cosine search in the application. Only paths in the snapshot tree qualify for indexing. Incident and repair retrieval filter by project, embedding model and selected snapshot.

Both providers return 768-dimensional vectors on request. [Background jobs](backend/app/core/index_jobs.py) index retained snapshots after opt-in or embedding model changes, then each new upload. Identical chunks share vectors within the same project and embedding model. Changing only the chat model leaves the index intact.

The Structure tab shows indexing status, retry for failures and semantic search. [Integration tests](backend/tests/test_auto_index.py) cover incremental updates, consent, snapshot isolation, retention, retries and interrupted jobs.

## Feature 9 — AI settings, repair and diff review

### Model and credential management

| Provider | Chat model | Embedding model |
| --- | --- | --- |
| Gemini | `gemini-3.5-flash-lite` | `gemini-embedding-2` |
| OpenAI | `gpt-4.1-mini` | `text-embedding-3-small` |

[AI settings](frontend/src/pages/AiPanel.tsx) lets project owners choose models, manage provider credentials and enable automatic documentation indexing. A saved project key takes precedence over the server environment key. **API keys & telemetry** manages Triage SDK and snapshot upload keys. Repairs and search still send relevant code, documents or queries to the configured providers and may incur charges.

- [Project settings](backend/app/api/routers/ai.py) support saving, replacing, testing and deleting provider keys. A test makes one model metadata request. It checks access only. Generation quota can still be exhausted.
- [Provider code](backend/app/core/llm.py) confines LangChain to the chat adapter. Fernet encrypts project credentials with a key held outside PostgreSQL. Responses expose availability flags only. Deletion restores the optional server default.
- Gemini requests no longer put keys in query strings. Provider failures use safe messages and repair history hides legacy provider errors. Previously stored logs and backups were not audited for historical exposure.

### Repair workflow

1. Resolve the source snapshot and target line. Gather the enclosing code and relevant documents.
2. [LangGraph](backend/app/core/repair.py) coordinates up to three patch attempts. Pydantic validates the explanation and complete patched file. Invalid structured output gets one retry per generation.
3. Reject unchanged patches and edits outside the enclosing source range. Without an enclosing symbol, restrict changes to the target line. Missing or invalid locations stop generation.
4. Compare original and patched analyzer findings, accounting for shifted lines. Unrelated findings on unchanged lines no longer force edits. New findings, syntax errors and an unresolved targeted finding block a pass. Python uses compilation for syntax checks and pyflakes for new undefined names.
5. Store the attempt, source reference, explanation and check result. Reviewable patches include a unified diff with the original trailing newline convention.

| Result | Dashboard meaning |
| --- | --- |
| `static_passed` | Supported static checks passed. Runtime behavior remains untested. |
| `unverified` | The checker was unavailable, skipped the file or returned incomplete results. Legacy `verified` records are also displayed as unverified. |
| `failed` | Generation, scope or validation failed. |

The [diff helper](frontend/src/lib/replacement.ts) offers line replacement only for a single valid replacement section. Multi-section patches use the full diff so separate edits cannot be pasted into one range.

## Feature 10 — Hardening and migrations

Core hardening is in place. Production readiness remains open. The [migration directory](backend/alembic/versions) contains the schema history through revision 015.

| Revision | Change |
| --- | --- |
| 001–003 | Users, projects, API keys, pgvector, incident aggregation, snapshots and dependencies |
| 004–006 | Static scans, findings, vulnerability audits and orchestration |
| 007–009 | Document vectors and repair attempts for incidents and findings |
| 010 | Record the embedding model on each document chunk |
| 011 | Store snapshot releases and flag incidents grouped by release |
| 012 | Store project model selections and encrypted provider credentials |
| 013 | Separate upload and telemetry permissions. Existing keys default to telemetry. |
| 014 | Track documentation indexing for each snapshot |
| 015 | Mark local dependencies and allow long package names, versions and paths |

### Request safeguards

- Use `TRIAGE_API_KEY` for SDK telemetry and `TRIAGE_UPLOAD_KEY` for private CLI uploads. See [setup](README.md#sdk-keys-and-snapshot-uploads).
- [Request middleware](backend/app/core/request_guard.py) checks declared and streamed sizes. The snapshot request budget includes 64 KiB for multipart overhead above the 20 MiB file limit.
- Browser telemetry uses credential-free CORS. Only trusted dashboard origins can make browser authentication requests.
- A shared limit of 300 requests per minute per client IP runs before database key checks on ingest, validation and upload. The existing 100-per-minute ingest limit per valid key remains.
- Registration uses a PostgreSQL conflict check to return HTTP 400 for duplicate emails even under concurrent requests. Tests store uploads in temporary directories.

## Known Issues / Tech Debt

### Previously resolved

| Issue | Priority | Status |
|-------|----------|--------|
| `user_service.py` fallback stub | Medium | Resolved |
| `docker-compose.yml` db and db_test configuration | High | Resolved |
| `DATABASE_URL` PostgreSQL switch | High | Resolved |
| User and Project scoping | High | Resolved |
| Dashboard UI & Token Security in memory | High | Resolved |
| `triage` (unrelated public npm package) in `demo-app` | Medium | Resolved |
| Identical re-pushes shared one `{sha}.zip`. Pruning deleted the newest snapshot's archive | High | Resolved (prune skips paths kept snapshots use) |
| Copy button threw on non-secure origins | Low | Resolved (`execCommand` fallback) |
| Frontend lint warnings (`set-state-in-effect`, `only-export-components`) | Low | Resolved (loading flags set in the render-time reset. `useAuth` split into `context/useAuth.ts`. One targeted `oxlint-disable-next-line` on the fetch effect) |
| `.gitignore` missing `.env.*`, `backend/storage/`, `*.db` | High | Resolved (`.env.example` still tracked) |

### Open issues

| Area | Issue | Priority |
|------|-------|----------|
| Backend / dependencies | `yarn.lock`, `poetry.lock`, `uv.lock` and `bun.lock` are not read. | Medium |
| SDK / permissions | Browser telemetry keys can still submit false events. Origin settings apply globally. | Medium |
| Backend / ingest | Rate limits are per process. Multiple workers need a shared store and trusted proxy configuration. | Medium |
| Backend / snapshots | Filename filtering cannot detect credentials embedded in source files. | Medium |
| Backend / auth | Refresh tokens cannot be revoked and are not rotated | Medium |
| Backend / ingest | The fingerprint includes release but omits environment. Identical failures on the same release can still merge across staging and production. | Low |
| Backend / fingerprint | The ID-stripping regex also rewrites ordinary words made only of letters a-f (for example "facade" and "decade" collapse to the same fingerprint) | Low |
| Backend / db | Deleting a project loads all child rows through the ORM cascade | Low |
| SDK / Node | Queued errors are lost on exit | Medium |
| Infra | Containers run Uvicorn with `--reload` and the Vite development server. | Medium |
| Infra | Vite polling is configured via `CHOKIDAR_USEPOLLING=true`. Windows hot reload still needs verification. | Low |
