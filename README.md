# Triage Engine

[![npm version](https://img.shields.io/npm/v/triage-engine-sdk?label=npm)](https://www.npmjs.com/package/triage-engine-sdk)
[![PyPI version](https://img.shields.io/pypi/v/triage-engine-sdk?label=PyPI)](https://pypi.org/project/triage-engine-sdk/)
[![SDK CI](https://github.com/nayanchellani/automated-bug-remediation/actions/workflows/sdk-ci.yml/badge.svg?branch=main)](https://github.com/nayanchellani/automated-bug-remediation/actions/workflows/sdk-ci.yml)

Triage Engine connects runtime errors to the source version that produced them. It groups repeated failures, audits dependencies, scans source files and proposes a patch for a developer to review.

**Verification is static only.** Triage never runs, applies or deploys a generated patch. Review the diff and run regression tests before merging.

[Architecture and code walkthroughs (PDF)](docs/architecture/Triage-Engine.pdf) · [Interactive guide](docs/architecture/index.html) · [Python SDK](sdk-python/README.md) · [Progress and known issues](progress.md)

![An SDK event and a CLI snapshot meet at release matching. Project documents inform an AI patch, followed by static checks and human review.](docs/architecture/flows/overview.png)

## How the system fits together

The **SDK** reports an exception. The **CLI** uploads the matching source ZIP. Those requests can arrive in either order. A unique release ID links them within the same project. The dashboard lets the owner inspect the evidence and request a fix. A static finding can also start a repair using its original scan snapshot.

- The React, TypeScript and Vite dashboard calls FastAPI. The Python 3.12 API uses async SQLAlchemy, Alembic and PostgreSQL 16 with pgvector.
- PostgreSQL stores incidents, snapshot metadata, scan results, document vectors and repair history. Filtered archives live in `backend/storage/`. Preserve both stores when backing up a project.
- A local Node subprocess runs Babel for static analysis. The dependency audit sends pinned package information to OSV. Optional AI features use Gemini or OpenAI.

## Features and code map

Each row links to an implementation entry point. In the [39-page PDF](docs/architecture/Triage-Engine.pdf), each feature flow is followed by a code walkthrough with original line numbers and a worked example. To use the interactive controls, open `docs/architecture/index.html` in a browser from the checkout.

| Feature | What the code does | PDF pages |
| --- | --- | --- |
| 1. [Authentication and project ownership](backend/app/services/user_service.py) | Hashes passwords with Argon2. Creates the user and default project atomically. [Owner checks](backend/app/api/deps.py) restrict access. The [client](frontend/src/lib/api.ts) shares refresh requests when access tokens expire. | 3–4 |
| 2. [Error capture and incident grouping](backend/app/api/routers/ingest.py) | Uses the first application frame or a normalized message, adds the release to the fingerprint and increments the incident count with a PostgreSQL upsert. | 5–6 |
| 3. [Snapshots and dependency inventory](backend/app/api/routers/snapshots.py) | Validates and rebuilds ZIPs, retains three snapshots and [parses manifests](backend/app/core/manifest_parser.py). A usable npm or pnpm lockfile wins in its own directory and workspace folders. | 7–8 |
| 4. [Dependency vulnerability audits](backend/app/core/osv.py) | Queries exact npm and PyPI versions, follows [OSV batch pagination](https://google.github.io/osv.dev/post-v1-querybatch/) and loads [advisory details](https://google.github.io/osv.dev/get-v1-vulns/) for severity and affected version ranges. | 9–10 |
| 5. [Static code analysis](backend/analyzer/analyze.mjs) | Parses JS, JSX, TS, TSX and JSON. Checks syntax and selected rules such as undefined names and unreachable code. | 11–12 |
| 6. [Scan orchestration and scoring](backend/app/core/orchestrator.py) | Runs the audit and analyzer concurrently on one snapshot. Streams progress through server-sent events. Withholds the score when a stage fails or coverage is partial. | 13–14 |
| 7. [Incident and source correlation](backend/app/core/context_slicer.py) | Resolves a release or manual snapshot selection, matches the frame path and extracts the enclosing code. A static finding stays bound to its scan. | 15–16 |
| 8. [Document retrieval and embeddings](backend/app/core/rag.py) | Splits documents into overlapping chunks, stores 768-dimensional embeddings and ranks passages by cosine distance. Repair retrieval filters by project, model and selected snapshot. | 17–22 |
| 9. [AI repair and verification](backend/app/core/repair.py) | LangGraph coordinates up to three generation rounds. The [provider adapter](backend/app/core/llm.py) validates structured output and retries malformed responses once per round. The checker restricts edits before saving the result. | 23–28 |
| 10. [Security, deployment and migrations](backend/app/core/request_guard.py) | Separates key permissions, limits requests by size and IP, and restricts credentialed origins. [Configuration](backend/app/core/config.py) separates application and test databases. [Alembic](backend/alembic/versions) manages schema upgrades. | 29–34 |

Pages 35–39 cover limitations, a five-minute demo, interview questions, database relationships and the repair API.

## Local setup

For a new checkout, use PowerShell at the repository root with Docker Desktop running. Create the following files once. Preserve existing keys on upgrades. The demo apps run outside Docker.

- Copy [the database example](.env.example) to `.env` at the repository root. Give the development and disposable test databases different random passwords. The backend builds its connection URL from the development settings. The PostgreSQL ports are published only on localhost.
- Copy [the backend example](backend/.env.example) to `backend/.env`. Give `SECRET_KEY` an independent random value. A Python environment can generate each of the three secrets separately with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Changing the signing secret ends existing sessions.
- Generate `AI_ENCRYPTION_KEY` once with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` in a Python environment with cryptography installed. Back it up privately. Replacing it makes saved provider keys unreadable.

For an existing PostgreSQL volume, keep the current role and database names. [PostgreSQL initialization variables](https://hub.docker.com/_/postgres) only take effect on an empty volume. When rotating a password, update the role with the interactive psql `\password` command and set the matching value in `.env`. Remove any legacy `DATABASE_URL` from `backend/.env` unless you intentionally use an external database. Never delete the volume to reset credentials.

```powershell
docker compose up -d --build
```

### Ports and network access

If a port is taken, for example by another Vite app or a local PostgreSQL, set it in the root `.env` and run the command again.

| Variable | Default | Service |
| --- | --- | --- |
| `DASHBOARD_PORT` | 5173 | Dashboard. The API trusts `http://localhost:DASHBOARD_PORT` automatically |
| `API_PORT` | 8000 | API. The dashboard uses it automatically. Update `TRIAGE_URL` and the SDK endpoint in your apps |
| `POSTGRES_PORT` | 5432 | Development database |
| `TEST_POSTGRES_PORT` | 5433 | Test database |
| `BIND_ADDRESS` | 127.0.0.1 | Address for the dashboard and API |

All ports are open to this machine only. Set `BIND_ADDRESS=0.0.0.0` to reach the dashboard and API from your network, and only on a network you trust: traffic is not encrypted. The dashboard then also needs its address in `CORS_ORIGINS`, and a frontend build with a matching `VITE_API_BASE_URL`. If `CORS_ORIGINS` is set in `backend/.env`, it replaces the automatic dashboard origin.

The API runs Alembic migrations on startup. See the [migration 015 rollout and rollback notes](CHANGELOG.md#unreleased) before upgrading an existing database. Check [API health](http://localhost:8000/health) for `{"status":"ok"}`. Visit [the dashboard](http://localhost:5173) or [API docs](http://localhost:8000/docs). This Compose file uses local development defaults. Keep the service private.

## SDK keys and snapshot uploads

In **API Keys & Telemetry**, create two keys for the same project. Migration 013 makes every existing key telemetry-only. A project can have five active keys in total.

- Set `TRIAGE_API_KEY` in the reporting app. Browser code exposes this key to visitors. It can report errors and validate the project.
- Set `TRIAGE_UPLOAD_KEY` only in the terminal or CI job that pushes snapshots. Both CLIs require this separate key. The Node CLI also supports a local `.env` file. Never embed an upload key in frontend code.
- Use the same unique release for the app and the upload. For Node, run `npx triage push --release BUILD_ID` from a project with `triage-engine-sdk` installed locally. The demo below calls the bundled CLI directly. For Python, follow the [SDK and FastAPI demo instructions](sdk-python/README.md).
- Set `CORS_ORIGINS` in the backend for trusted dashboard origins only. Set `INGEST_ORIGINS` for browser telemetry. The defaults are `http://localhost:5173` and `http://localhost:3000` respectively. Separate multiple origins with commas.

## Capture your first error

For an existing app, set `TRIAGE_API_KEY` to a telemetry key and `TRIAGE_URL` to your running API's base URL. Initialize the SDK once at startup. The browser entry is `triage-engine-sdk/browser`. Only expose a telemetry key to the browser.

**[Node.js](sdk-node/README.md)** · `npm install triage-engine-sdk`

```js
const { init } = require('triage-engine-sdk')
init({
  apiKey: process.env.TRIAGE_API_KEY,
  endpoint: process.env.TRIAGE_URL || 'http://localhost:8000',
  release: process.env.TRIAGE_RELEASE,
})
```

**[Python](sdk-python/README.md)** · `python -m pip install triage-engine-sdk`

```python
import os
import triage

triage.init(release=os.getenv("TRIAGE_RELEASE"))
```

Reporting works without a snapshot. For source matching, set `TRIAGE_RELEASE` to the same build ID used for the upload. Keep `TRIAGE_UPLOAD_KEY` in the upload job. Follow the framework guides below to capture exceptions handled by a web server. The demos use the local checkout.

Choose a demo for your preferred stack. Run the application separately from the four Compose services.

| Application | Integration | Demo |
| --- | --- | --- |
| Node.js, Express and browser | [Node middleware](sdk-node/src/index.ts) and [browser hooks](sdk-node/src/browser.ts) | [Express and React](demo-app/server.js) |
| FastAPI or Starlette | [ASGI middleware](sdk-python/src/triage/integrations/asgi.py) | [FastAPI setup](sdk-python/README.md#local-demo) |
| Flask | [Application-scoped signal receiver](sdk-python/src/triage/integrations/flask.py) | [Flask setup](sdk-python/README.md#flask) |
| Django | [Request exception signal](sdk-python/src/triage/integrations/django.py) | [Django setup](sdk-python/README.md#django) |

The Python SDK requires Python 3.10 or newer and has no required third-party runtime dependencies. Install it from this checkout with `python -m pip install ./sdk-python`. Use `triage.capture_exception(error)` for errors that the application handles itself.

### Express and browser walkthrough

Use PowerShell 7 at the repository root with Node.js 22 and npm installed. Create the two project keys above first. Review the demo directory before uploading. The `npm ci` commands replace installed dependencies in `sdk-node` and `demo-app` using their lockfiles. The remaining commands build the local SDK and upload the demo under its configured release, `v1.0.0`.

```powershell
npm ci --prefix sdk-node
npm run build --prefix sdk-node
npm ci --prefix demo-app
Push-Location demo-app
try {
    $env:TRIAGE_UPLOAD_KEY = Read-Host 'Private upload key' -MaskInput
    node ../sdk-node/bin/triage.js push --release v1.0.0
    if ($LASTEXITCODE -ne 0) { throw 'Snapshot upload failed' }
    Remove-Item Env:TRIAGE_UPLOAD_KEY
    $env:TRIAGE_API_KEY = Read-Host 'Telemetry key' -MaskInput
    npm start
} finally {
    Remove-Item Env:TRIAGE_UPLOAD_KEY, Env:TRIAGE_API_KEY -ErrorAction SilentlyContinue
    Pop-Location
}
```

1. Open the [demo](http://localhost:3000) or trigger the [intentional server exception](http://localhost:3000/crash-reference-error). The failure is expected.
2. Open **Runtime Incidents** in the same dashboard project. Verify the release, file and source line. If you uploaded the same release twice, choose the correct snapshot manually.
3. Optionally run **Run Full Scan**. For documentation search, configure an embedding key and enable **Automatically index snapshot documentation** in **AI settings**. Runtime reporting works without an AI key.
4. Configure the chat provider in **AI settings**. Select **Generate AI Fix**, inspect the saved diff and test the behavior in your own environment.

| Repair status | What to do |
| --- | --- |
| `static_passed` | Review the change and run tests. Python checks cover syntax and new undefined names. JS-family verification compares diagnostics before and after the edit. |
| `unverified` | The checker did not establish a result. Check file support, size limits and analyzer availability before relying on the diff. |
| `failed` | Read the error and verification details. Check the snapshot, provider access or rejected edits before trying again. |

## AI settings and privacy

Select a chat model and an embedding model independently in the project dashboard. Choose `gemini-3.5-flash-lite` or `gpt-4.1-mini` for chat and `gemini-embedding-2` or `text-embedding-3-small` for embeddings. Both embedding clients explicitly request 768 dimensions. Changing the chat model leaves the index intact.

### Automatic documentation indexing

Back up existing databases and run `alembic upgrade head` from `backend` before starting the updated API. Migration `014_snapshot_index` preserves existing vectors. Indexing starts disabled for every project, including upgraded projects.

Enabling indexing queues retained snapshots. Each subsequent `npx triage push` queues its snapshot after upload. The API indexes documents in the background, so a provider failure leaves the upload intact. Changing the embedding model queues retained snapshots again. Disabling indexing stops retrieval and future batches. Requests already sent cannot be recalled. Existing vectors remain until replaced or no retained snapshot references them.

The indexer reads nonempty Markdown (`.md`), text (`.txt`), reStructuredText (`.rst`), `README`, `package.json`, `pyproject.toml` and `requirements.txt` files in the snapshot tree up to 200 KiB each. SHA-256 hashes identify unchanged files and matching chunks within a project. Vectors are reused only for the same embedding model and chunk format. Each snapshot retains its own file paths and chunk order.

**Structure** shows the latest index status and offers **Retry indexing** after a failure. Saving a matching key queues skipped and failed snapshots. Transient embedding errors get two retries. The API checks pending jobs every 30 seconds and can reclaim interrupted jobs after ten minutes.

Use `GET /projects/{id}/rag/status` or `GET /projects/{id}/rag/search?q=...` with an optional `snapshot_id`. Both default to the latest snapshot. Search can build a missing index on demand. Incidents and repairs use only the selected snapshot and may have no documentation context while indexing is underway. The old manual indexing endpoint has been removed. Use `POST /projects/{id}/rag/retry?snapshot_id=...` for failed jobs.

Enter each provider key in AI settings, test it with a model metadata request, and delete it when no longer needed. Project keys are encrypted with Fernet. Deleting a project key restores the optional server default for that provider. Key checks establish model visibility only. Generation and embedding quotas may differ.

Code, evidence and relevant documentation go to the selected chat provider. Documents and search queries, including automatic incident context queries, go to the embedding provider. Usage can incur charges. If an older deployment stored provider errors containing credentials, rotate the affected keys and follow your retention policy for historical logs and backups.

## Limits and test evidence

This repository targets local development. The SDK queues are best effort, rate limits are per process, and browser telemetry can be fabricated. Archive filters cannot detect secrets embedded in ordinary source. The health score excludes runtime incident volume and does not prove full file coverage. See [open issues](progress.md#open-issues).

[Recorded evaluations](eval/README.md) cover five synthetic Gemini repairs. OpenAI has mocked integration coverage. Live OpenAI evaluation was skipped. The [framework tests](backend/tests/test_python_sdk.py) check error capture, release matching and saved Gemini repairs using separate demo apps.

**Use a disposable test database.** Backend tests drop mapped tables. The database must have pgvector, use a name ending in `_test` and differ from the application database. Set `TEST_DATABASE_URL` explicitly when using another test service. Live tests require `TRIAGE_LIVE_DEMO=1`, the demo dependencies and a Gemini key. They send demo code to the provider and can incur charges.

## Community

Read the [contribution guide](CONTRIBUTING.md) and [code of conduct](CODE_OF_CONDUCT.md) before submitting a change. Report vulnerabilities privately using the [security policy](SECURITY.md).

[Changelog](CHANGELOG.md) · [MIT license](LICENSE)
