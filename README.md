# Twiggy Genie: order food from any AI assistant over MCP

Twiggy Genie lets a user say *"order something spicy under ₹300 that arrives within 30 minutes, I'm
vegetarian and allergic to peanuts"* and get a safe, confirmed order, either through our own **Genie**
web app or through any **MCP-compatible AI assistant**.

**Hackathon objective** (AI Engineer build): a commerce backend, a remote
authenticated MCP server (Streamable HTTP at `/mcp`), and a LangGraph-based Genie web app, with
deterministic backend guardrails (diet, allergens, budget, availability, confirmation, ownership)
and a reproducible evaluation of the 40 official sample intents.

> **The LLM is never the authority for sensitive decisions.** Dietary rules, allergens, prices,
> totals, availability, ownership and order state are enforced by deterministic backend code.

## Current status

| Phase | Scope | Status |
|---|---|---|
| 1 | Dataset exploration and validation | Done: [docs/DATASET_ANALYSIS.md](docs/DATASET_ANALYSIS.md) |
| 2 | Project initialisation, dev environment, deployment foundation | Done |
| 3 | Database schema and migration | Done: [ARCHITECTURE.md, section 5](ARCHITECTURE.md#5-data-model-built) |
| 4 | Dataset ingestion | Done: see [Load the catalogue](#load-the-catalogue) |
| 5-19 | Auth, search, cart, guardrails, orders, MCP, agent, UI, evals, deploy | Not started |

What exists today: a FastAPI app with `/health`, `/ready`, `/api/v1/info` and Swagger docs; the full
PostgreSQL schema with one migration; a repeatable loader for the official catalogue; a React landing
page that shows live backend and database status; Docker, Render, Vercel and CI configuration.
**There is no user-facing functionality yet**: no auth, search, cart, orders, MCP tools or agent.

### Verification status

Verified on 2026-12-23: backend tests and Ruff on Python 3.12 with PostgreSQL 17, including loading
all 3,000 official dishes; backend tests on Python 3.14; frontend lint, typecheck, tests and build;
`docker compose up` with a database outage and a persistence check; the production image on
`PORT=10000` as a non-root user. **Not yet verified:** any cloud deployment.

## Technology

| Area | Choice (pinned in lock files) |
|---|---|
| Backend | Python 3.12, FastAPI 0.168, Uvicorn 0.58, SQLAlchemy 2.1 (async), psycopg 3.3, Alembic 1.20, Pydantic 2.14 + pydantic-settings |
| Database | PostgreSQL (Docker locally, Neon in the cloud) |
| Frontend | React 19, TypeScript 6.0, Vite 8, Tailwind CSS 4, ESLint 10, Vitest 5 |
| Quality | Ruff, Pytest 9 (+ pytest-asyncio), HTTPX, Testing Library |
| Infra | Docker / Compose, GitHub Actions, Render (backend), Vercel (frontend), Neon (database) |
| Later phases | Official Python MCP SDK, LangGraph, Gemini (tool calling) |

Why TypeScript 6.0 and not 7: `typescript-eslint` currently supports TypeScript `<6.1`.

## Architecture in one picture

```mermaid
flowchart LR
  subgraph Clients
    W[Genie web app<br/>React on Vercel]
    X[External MCP client<br/>Claude, etc.]
  end
  subgraph Render["Backend on Render (one FastAPI process)"]
    R[REST API]
    M["MCP server /mcp<br/>(Phase 11)"]
    A["Genie agent / LangGraph<br/>(Phase 13)"]
    S[Commerce service layer]
    G[Deterministic guardrails]
  end
  DB[(Neon PostgreSQL)]
  W -->|HTTPS + SSE| R
  W --> A
  A -->|MCP client| M
  X -->|Streamable HTTP| M
  R --> S
  M --> S
  S --> G
  S --> DB
```

Full details, trust boundaries and decisions: [ARCHITECTURE.md](ARCHITECTURE.md).

## Repository layout

```text
backend/            FastAPI modular monolith (app/, alembic/, tests/, Dockerfile, lock files)
frontend/           React + Vite + Tailwind (src/, tests, Dockerfile, vercel.json)
scripts/            analyze_dataset.py (Phase 1), bootstrap_backend.sh
tests/              Phase 1 analysis tests (standard library unittest)
reports/ docs/      Phase 1 outputs (generated; reproducible)
evaluations/        reserved for Phase 16
twiggy_genie_v1/    official dataset (unmodified, not tracked by git, see below)
docker-compose.yml  local stack: PostgreSQL + backend + frontend
render.yaml         Render Blueprint for the backend
.github/workflows/  CI
```

## macOS prerequisites

Check what you have (all commands are read-only):

```bash
uname -m; sw_vers
python3 --version; python3.12 --version
brew --version; node --version; npm --version; git --version
docker --version; docker compose version; docker info
```

State of the development machine at the time of writing: Apple silicon, macOS 26, Python **3.14.7
only**, Node 22.23, npm 10.9, Git 2.50. **Missing: Python 3.12, Homebrew, Docker.** Nothing was
installed or changed globally. To install what is missing (you run these; nothing here does):

```bash
# 1. Homebrew (https://brew.sh): the official installer; it asks for your password.
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# 2. Python 3.12 alongside the existing Python (does not replace python3).
brew install python@3.12            # provides `python3.12`
#    or the python.org macOS installer for 3.12.x, which also installs side by side.

# 3. Docker: Docker Desktop...
brew install --cask docker          # then open Docker.app once to start the daemon
#    ...or a lighter engine without Docker Desktop:
brew install colima docker docker-compose && colima start
```

## Quick start

### Option A: everything in Docker (needs Docker)

```bash
cp .env.example .env        # optional: Compose has working local defaults
docker compose up --build
```

| What | URL from your Mac |
|---|---|
| Frontend | http://localhost:5173 |
| Backend | http://localhost:8000 · Swagger: http://localhost:8000/docs |
| PostgreSQL | `127.0.0.1:5432` (bound to localhost only) |

**Host URL vs container URL.** Your browser and `curl` use `localhost`. Inside the Compose network
the backend reaches the database at **`db:5432`** (the service name), never `localhost:5432`.
`VITE_API_BASE_URL` is used by the *browser*, so it stays `http://localhost:8000`.
Data lives in the named volume `twiggy-genie_twiggy_pgdata` and survives `docker compose down`;
`docker compose down -v` deletes it.

### Option B: native backend and frontend

```bash
# Backend
scripts/bootstrap_backend.sh                 # creates backend/.venv from the lock file (needs python3.12)
source backend/.venv/bin/activate
cd backend
export DATABASE_URL=postgresql://twiggy:twiggy_local_dev@localhost:5432/twiggy   # or put it in .env
uvicorn app.main:app --reload                # http://localhost:8000

# Frontend (second terminal)
cd frontend
cp .env.example .env
npm ci
npm run dev                                  # http://localhost:5173
```

You still need a PostgreSQL. Either `docker compose up db`, or any local server with a database
and role matching `DATABASE_URL`. **Without PostgreSQL the app still starts**: `/health` returns 200
and `/ready` returns 503 (by design).

`scripts/bootstrap_backend.sh` refuses to run without `python3.12`. To try another interpreter at
your own risk: `PYTHON=python3.14 scripts/bootstrap_backend.sh`.

## Load the catalogue

The dataset is not in this repository (see "Dataset and licensing"). Put the extracted
`twiggy_genie_v1/` folder in the project root, then, from `backend/` with the virtualenv active:

```bash
export DATABASE_URL=postgresql://...        # local, or Neon's direct (non-pooled) URL
alembic upgrade head                        # create the tables
python -m app.ingestion --check             # validate the files only, no database
python -m app.ingestion                     # 120 restaurants, 3000 dishes
```

The loader refuses files that do not match `reports/dataset_checksums.sha256`, rejects unknown
allergens and any other invalid value, and writes in a single transaction, so a failure changes
nothing. Running it again is safe: it reports inserted, updated and unchanged rows. It reads the
tables back and compares every row with the source before committing.

## Configuration

Settings are validated at startup by `backend/app/core/config.py` (a bad value fails fast with a
message that names the variable, never its value). Real environment variables override `.env`
files (project root, then `backend/`). Template: [.env.example](.env.example).

| Variable | Default | Status | Notes |
|---|---|---|---|
| `APP_NAME`, `APP_ENV`, `DEBUG`, `LOG_LEVEL` | Twiggy Genie / development / false / INFO | used | `DEBUG` must be false in production |
| `API_DOCS_ENABLED` | auto | used | on except in production unless set |
| `CORS_ORIGINS`, `CORS_ORIGIN_REGEX` | localhost:5173 | used | production forbids `*`; regex is for Vercel previews |
| `DATABASE_URL` | local dev URL | used | **required in production**; `postgres://`, `postgresql://`, `postgresql+psycopg://` all accepted |
| `MIGRATION_DATABASE_URL` | unset | used | direct (non-pooled) URL for Alembic; falls back to `DATABASE_URL` |
| `DATABASE_SSL_MODE` | unset | used | remote hosts get `sslmode=require` automatically |
| `DB_POOL_*`, `DB_CONNECT_TIMEOUT_SECONDS`, `DB_HEALTH_TIMEOUT_SECONDS` | 5/5/10/1800/10/5 | used | pool and timeout tuning |
| `JWT_SECRET`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` | unset / HS256 / 60 | reserved (Phase 5) | secret must be ≥ 32 chars; validated now |
| `EVAL_TOKEN_ENABLED` | false | reserved (Phase 5) | requires `JWT_SECRET` in production |
| `LLM_PROVIDER`, `LLM_MODEL`, `GEMINI_API_KEY` | gemini / unset / unset | reserved (Phase 13) | **never required to start** |
| `DELIVERY_SPEED_KMH` | 20 | reserved (Phase 6) | |
| `AVAILABILITY_MODE` | dataset | reserved (Phase 6) | `dataset` or `schedule` |
| `CONFIRMATION_TTL_SECONDS` | 300 | reserved (Phase 9) | 30 to 3600 |
| `HIGH_VALUE_ORDER_THRESHOLD` | 2000 | reserved (Phase 9) | INR |
| `POSTGRES_*` | twiggy | Compose only | ignored by the app |
| `VITE_API_BASE_URL` (frontend) | http://localhost:8000 | used | **public**: baked into the JS bundle; never put secrets in `VITE_*` |

Secrets are `SecretStr`: they never appear in `repr()`, error messages or logs. Logs are JSON, one
object per line; request headers and bodies are never logged, and a redaction filter scrubs known
secret values and shapes (`Bearer …`, `scheme://user:password@`, `*_KEY=…`).

## API (Phase 2)

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness. 200 `{"status":"healthy","service":"twiggy-genie"}`. Never touches the database. |
| GET | `/ready` | Readiness. Runs `SELECT 1` under a timeout. 200 `{"status":"ready","database":"connected"}` or 503 `{"status":"not_ready","database":"unavailable"}`. No details leaked. |
| GET | `/api/v1/info` | `{"name","version","environment"}` |
| GET | `/docs`, `/openapi.json` | Swagger UI / OpenAPI. **Enabled in development; disabled in production by default.** `render.yaml` turns it on (`API_DOCS_ENABLED=true`) because it exposes only the API contract and helps reviewers. |

All errors share one shape: `{"error": {"code", "message", "request_id", "details?"}}`. Every response
carries `X-Request-ID`.

## Testing

```bash
# Phase 1 analysis tests (47, standard library only)
python3 -m unittest discover -s tests -v
REQUIRE_OFFICIAL_DATASET=1 python3 -m unittest discover -s tests   # fail (not skip) if the dataset is absent

# Backend: lint + unit + PostgreSQL integration
cd backend && source .venv/bin/activate
ruff check . && ruff format --check .
pytest                                          # integration tests SKIP (loudly) without TEST_DATABASE_URL
TEST_DATABASE_URL=postgresql://user:pw@localhost:5432/testdb REQUIRE_POSTGRES=1 pytest   # must run, never skip
# The role needs CREATEDB: schema tests run in temporary databases that are dropped afterwards.
# Add REQUIRE_OFFICIAL_DATASET=1 to require the test that loads the official dataset.

# Frontend
cd frontend
npm run lint && npm run typecheck && npm test && npm run build
```

Test design rules: integration tests use a **real PostgreSQL, never SQLite**; "database down" is
a genuinely refused or unreachable connection, not a mock; CI sets `REQUIRE_POSTGRES=1`. The three
Phase 1 tests that need the official dataset are reported as skipped when it is absent.

## Dependency management

Direct dependencies are pinned exactly in `backend/pyproject.toml`; `requirements.lock` /
`requirements-dev.lock` pin the full transitive set and are what Docker and CI install.

```bash
# regenerate (in a clean venv, from backend/)
python3.12 -m venv /tmp/lock && /tmp/lock/bin/pip install "<deps from pyproject>" && /tmp/lock/bin/pip freeze > requirements.lock
```

The current locks were resolved on CPython 3.14.7 (macOS); every pin has a prebuilt wheel for
CPython 3.12 on linux x86_64 and aarch64 (checked with `pip download --only-binary`). **Re-generate
them on 3.12 once it is installed.** Frontend: `frontend/package-lock.json`, installed with `npm ci`.

Note: Starlette's `TestClient` now prefers `httpx2`; the tests use `httpx.AsyncClient` +
`ASGITransport` directly instead.

## Deployment plan (nothing is deployed)

Order: **Neon → Render → Vercel**, because each needs the previous one's URL.

### 1. Neon PostgreSQL

1. Create a project at https://console.neon.tech (choose the region closest to Render: for the
   configured Render `singapore` region use AWS Asia Pacific (Singapore), and a PostgreSQL major
   version at least as new as local).
2. In the Neon Console click **Connect** and copy both strings:
   - **Pooled** (host contains `-pooler`, PgBouncer in transaction mode): use as `DATABASE_URL`.
   - **Direct** (no `-pooler`): use as `MIGRATION_DATABASE_URL`. Neon's docs say schema migrations
     need a direct connection.
3. Both look like `postgresql://USER:PASSWORD@ep-…neon.tech/DB?sslmode=require&channel_binding=require`.
   The app normalises the prefix to `postgresql+psycopg://` and keeps the query. TLS is mandatory:
   remote hosts without `sslmode` get `require` automatically.
4. Put the strings only in the Render dashboard (and your local `.env`), never in git.
5. On pooled URLs the app disables psycopg's server-side prepared statements (conservative; Neon's
   PgBouncer lists persistent prepared statements as unsupported). Neon compute scales to zero
   after 5 idle minutes and wakes in a few hundred ms; the connect and readiness timeouts allow
   for that.
6. Run migrations from your machine against the direct URL: `MIGRATION_DATABASE_URL=… alembic upgrade head`.

### 2. Render (backend)

[`render.yaml`](render.yaml) is a Blueprint: Docker web service, `rootDir: backend`, health check
`/health`, binds `0.0.0.0:$PORT` (Render injects `PORT`, default 10000), `plan: free`, region
`singapore`. Its fields were verified against Render's published spec and **validated against
Render's JSON schema**, but it has not been deployed. Steps: push the repo (after you authorise
that), *New → Blueprint* in Render, point it at the repo, then supply the prompted secrets
(`DATABASE_URL`, `CORS_ORIGINS`). `JWT_SECRET` is generated by Render.

Consequences you must plan for (from Render's free-tier documentation):

- **Spin-down:** a free web service sleeps after **15 minutes** without traffic and takes about a
  **minute** to wake. A hackathon evaluator hitting `/mcp` or `/api/eval/token` cold may time out.
  Before the evaluation window use a paid instance, or keep it warm.
- **Ephemeral filesystem:** local files vanish on every restart, redeploy or spin-down.
- **Therefore all state lives in PostgreSQL**: carts, orders, confirmations, conversation state and
  the delivery simulator's progress must be persisted. The simulator must advance orders from
  stored timestamps, never from in-process timers or memory. Nothing may depend on process memory.
- **Streaming:** the app uses raw ASGI middleware (not `BaseHTTPMiddleware`) so SSE and MCP
  Streamable HTTP responses pass through untouched. Render's behaviour for *long-lived idle
  streams* has **not** been verified; Phase 11/12 must test it with a real MCP client.
- **Shutdown:** uvicorn drains for 10 s on SIGTERM; Render waits up to `maxShutdownDelaySeconds`.

### 3. Vercel (frontend)

| Setting | Value |
|---|---|
| Root directory | `frontend` |
| Framework | Vite |
| Install / build | `npm ci` / `npm run build` |
| Output directory | `dist` |
| Env var | `VITE_API_BASE_URL` = the public HTTPS Render URL, no trailing slash |
| Backend CORS | add the Vercel origin to `CORS_ORIGINS`; for preview URLs use `CORS_ORIGIN_REGEX` |

[`frontend/vercel.json`](frontend/vercel.json) is validated against Vercel's schema. Changing the
API URL needs only an env var and a rebuild, not a source change.

## Dataset and licensing

`twiggy_genie_v1/` and the original ZIP are preserved byte-for-byte (SHA-256 in
[reports/dataset_checksums.sha256](reports/dataset_checksums.sha256)). The organizers' README grants
**no explicit redistribution licence**, so `.gitignore` excludes the dataset from version control
until that is confirmed with the organizers. Consequences: a fresh clone must be given the dataset
separately; CI skips the 3 dataset-dependent Phase 1 tests with a visible warning; and the
dataset should reach Neon by running the ingestion script (Phase 4) **from your machine**, so the
deployed image does not need the files. Phase 1's derived analysis (reports, docs) is tracked.

## Known limitations

- Lock files were resolved on Python 3.14; the same pins install and pass the tests on 3.12.
- Uvicorn's own startup lines are plain text; application logs are JSON.
- `/ready` creates a pooled connection on first use; the first call after a cold Neon wake-up is slower.
- Render free tier sleeps; see above.
