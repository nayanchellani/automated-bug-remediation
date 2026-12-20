# Triage Engine

AI-assisted bug triage, vulnerability auditing, static analysis, and automated code remediation platform.

## Architecture
- **Backend**: FastAPI (Python 3.12, async SQLAlchemy 2, Alembic, `pgvector`, `httpx`)
- **Database**: PostgreSQL 16 + `pgvector`
- **Frontend**: React, Vite, TypeScript, Tailwind CSS
- **SDK & CLI**: `@triage/sdk` (`sdk-node/`) — Node/Express middleware, browser error capture, and `npx triage push`
- **Static Analyzer**: Babel 8 AST parser & context slicer (`backend/analyzer/`)

## Features
1. **Auth & User Projects**: Argon2 password hashing, JWT access tokens + `httpOnly` refresh cookies.
2. **API Keys & Error Ingestion**: `tk_live_...` keys (SHA-256 hashed), `/ingest/error` with stack-trace fingerprinting and rate limiting.
3. **Snapshot Upload & Manifests**: `npx triage push` archives project files, builds a file tree, and parses `package.json` / `requirements.txt`.
4. **Dependency audits** query pinned npm and PyPI versions, follow [OSV batch pagination](https://google.github.io/osv.dev/post-v1-querybatch/) and load [advisories](https://google.github.io/osv.dev/get-v1-vulns/) for severity and applicable fixes. Partial audits report missing information and suppress the combined score.
5. **Static analysis** uses Babel to parse JS/TS/JSON without executing uploaded code. The dashboard streams scan progress over SSE.
6. **Snapshot selection** binds findings to their scan. Set the same unique build ID in the SDK's `release` and `npx triage push --release BUILD_ID`. Incidents auto-match a unique release. Missing, ambiguous or legacy release data requires manual selection. Only the three most recent uploads are retained.
7. **RAG** uses custom document loading, chunking and pgvector retrieval. Changing the embedding model reindexes the latest snapshot transactionally. Changing chat models leaves the index intact. Repairs never use another snapshot's chunks.
8. **AI repair** uses a LangGraph generate/check loop with up to three patch attempts. The provider adapter validates structured output with Pydantic and retries malformed output once per generation. The UI distinguishes static checks passed, failed and unverified results. No generated code is executed. Review the diff and run your own tests.

## Local setup

For a new checkout, use PowerShell at the repository root with Docker Desktop running. Create the following files once. Preserve existing keys on upgrades.

- Copy [the database example](.env.example) to `.env` at the repository root. Give the development and disposable test databases different random passwords. The backend builds its connection URL from the development settings. The PostgreSQL ports are published only on localhost.
- Copy [the backend example](backend/.env.example) to `backend/.env`. Give `SECRET_KEY` an independent random value. A Python environment can generate each of the three secrets separately with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Changing the signing secret ends existing sessions.
- Generate `AI_ENCRYPTION_KEY` once with `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` in a Python environment with cryptography installed. Back it up privately. Replacing it makes saved provider keys unreadable.

For an existing PostgreSQL volume, keep the current role and database names. [PostgreSQL initialization variables](https://hub.docker.com/_/postgres) only take effect on an empty volume. When rotating a password, update the role with the interactive psql `\password` command and set the matching value in `.env`. Remove any legacy `DATABASE_URL` from `backend/.env` unless you intentionally use an external database. Never delete the volume to reset credentials.

```powershell
docker compose up -d --build
```

The API runs Alembic migrations on startup. Visit [the dashboard](http://localhost:5173) or [API docs](http://localhost:8000/docs). This Compose file uses local development defaults. Keep the service private.

## SDK keys and snapshot uploads

In **API Keys & Telemetry**, create two keys for the same project. Migration 013 makes every existing key telemetry-only. A project can have five active keys in total.

- Set `TRIAGE_API_KEY` in the reporting app. Browser code exposes this key to visitors. It can report errors and validate the project.
- Set `TRIAGE_UPLOAD_KEY` only in the terminal or CI job that pushes snapshots. Both CLIs require this separate key. The Node CLI also supports a local `.env` file. Never embed an upload key in frontend code.
- Use the same unique release for the app and the upload. For Node, run `npx triage push --release BUILD_ID` from the project root. For Python, follow the [SDK and FastAPI demo instructions](sdk-python/README.md).
- Set `CORS_ORIGINS` in the backend for trusted dashboard origins only. Set `INGEST_ORIGINS` for browser telemetry. The defaults are `http://localhost:5173` and `http://localhost:3000` respectively. Separate multiple origins with commas.

## AI settings and privacy

Select a chat model and an embedding model independently in the project dashboard. Available pairs are Gemini 3.5 Flash Lite or GPT-4.1 mini for chat, and Gemini Embedding 2 or text-embedding-3-small for embeddings. Both embedding clients explicitly request 768 dimensions. Existing older-model chunks are ignored. Run **Index Docs** once after upgrading an existing project to refresh them.

Enter each provider key in AI settings, test it with a model metadata request, and delete it when no longer needed. Project keys are encrypted with Fernet. Deleting a project key restores the optional server default for that provider. Key checks establish model visibility only. Generation and embedding quotas may differ.

Code, evidence and relevant documentation go to the selected chat provider. Documents and search queries, including automatic incident context queries, go to the embedding provider. Usage can incur charges. If an older deployment stored provider errors containing credentials, rotate the affected keys and follow your retention policy for historical logs and backups.

See [evaluation results](eval/README.md). Backend tests require a separate PostgreSQL database with pgvector. Use a disposable database ending in `_test` and set `TEST_DATABASE_URL` explicitly if outside the default local test service. Tests drop mapped tables.
