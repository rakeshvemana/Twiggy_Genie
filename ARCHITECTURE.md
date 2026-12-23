# Architecture

Legend: **[built]** exists and is tested; **[planned]** is a decided design for a later
phase. Nothing marked planned is implemented yet.

## 1. Style: a modular monolith

One deployable FastAPI process, one PostgreSQL database, strict internal package boundaries. No
microservices, queues, caches or vector stores: there is no requirement that justifies them.

```mermaid
flowchart TB
  subgraph adapters["Adapters (translate protocols, hold no business rules)"]
    API["api/ REST routes [built: system only]"]
    MCP["mcp_server/ MCP tools [planned P11]"]
    AGENT["agent/ LangGraph [planned P13]"]
  end
  SVC["services/ commerce service layer [planned P5+]"]
  GR["guardrails/ deterministic policy [planned P8]"]
  REPO["repositories/ queries [planned P4+]"]
  MODELS["models/ + db/ ORM, engine, sessions [built]"]
  CORE["core/ config, logging, errors [built]"]
  API --> SVC
  MCP --> SVC
  AGENT -. "MCP client only: never imports services" .-> MCP
  SVC --> GR
  SVC --> REPO
  REPO --> MODELS
  API --> CORE
  SVC --> CORE
  MODELS --> CORE
```

Dependency rules (enforced by review; an import-linter check can be added later):

- `core/` imports nothing else from `app`.
- `api/` and `mcp_server/` call `services/`; they never touch the database or contain rules.
- `services/` is the **only** place business rules are invoked, and it calls `guardrails/` before any
  state change. REST and MCP share it, so a rule can never differ between the two.
- `agent/` talks to commerce **only through the MCP server**, exactly like a third-party client. It
  therefore cannot bypass guardrails and is evaluated under the same conditions as external clients.

## 2. Backend module boundaries

| Package | Responsibility | Status |
|---|---|---|
| `app/main.py` | `create_app()` factory, lifespan (engine create/dispose), middleware order, lazy module-level `app` | built |
| `app/core/config.py` | validated settings, secret handling, production rules | built |
| `app/core/logging.py` | JSON logs, redaction filter, request-id context | built |
| `app/core/exceptions.py` | `AppError`, one structured error shape, safe 4xx/5xx handlers | built |
| `app/db/` | URL normalisation + TLS defaults, async engine/session, health check, declarative base with naming convention | built |
| `app/api/` | routes, request-context middleware, dependencies | built (system routes) |
| `app/schemas/` | Pydantic request/response models | built (system schemas) |
| `app/models/` | ORM models and the constraints in section 5 | built |
| `app/ingestion/` | validates the official dataset and loads it; the only writer of catalogue tables | built |
| `repositories/`, `services/`, `guardrails/`, `mcp_server/`, `agent/` | documented placeholders with their contract in each `__init__` docstring | planned |

## 3. REST API responsibilities [built: operational endpoints]

`/health` (liveness, never touches the database), `/ready` (bounded `SELECT 1`, 200/503, no detail
leaked), `/api/v1/info`. Planned: auth and profiles (P5), `POST /api/eval/token` (P5), catalogue
search (P6), cart (P7), preview/confirm/orders (P9-10), agent streaming over SSE (P13-14).

Cross-cutting behaviour already in place:

```mermaid
sequenceDiagram
  participant C as Client
  participant CORS as CORS middleware
  participant RC as RequestContext middleware
  participant R as Route
  participant DB as PostgreSQL
  C->>CORS: GET /ready
  CORS->>RC: (origin checked)
  RC->>RC: assign/validate X-Request-ID
  RC->>R: call
  R->>DB: SELECT 1 (asyncio.timeout)
  alt reachable
    DB-->>R: ok
    R-->>C: 200 {"status":"ready","database":"connected"}
  else refused / timeout / auth failure
    R-->>C: 503 {"status":"not_ready","database":"unavailable"}
    Note over R: log: error type only, never the message
  end
  RC->>RC: log method, path, status, duration (no headers or bodies)
```

- Middleware is **raw ASGI**, not `BaseHTTPMiddleware`, so Server-Sent Events and MCP Streamable
  HTTP are streamed through unbuffered. CORS wraps the request-context layer, so even the 500 produced
  by the context layer carries CORS headers and a browser can read it.
- CORS: explicit origins (no `*` in production), `allow_credentials=False` (bearer tokens travel in
  headers, not cookies), optional regex for Vercel previews.

## 4. Database access strategy [built]

One strategy: **SQLAlchemy 2.x async over psycopg 3** (`postgresql+psycopg://`). No sync sessions
anywhere, so MCP handlers and SSE streams never block the event loop.

- The engine is created in the lifespan and **does not connect**: the app starts and `/health` works
  with the database down. `/ready` and real queries need it.
- `get_session` yields a request-scoped session, rolls back on error and always closes. **It never
  commits implicitly**: services commit deliberately, which matters for order placement.
- URL handling accepts `postgres://`, `postgresql://`, `postgresql+psycopg://`; rejects other drivers
  with a message that never contains the URL; adds `sslmode=require` for non-local hosts.
- Pooled Neon URLs (`-pooler`, PgBouncer transaction mode) disable server-side prepared statements.
  Alembic uses `MIGRATION_DATABASE_URL` (direct) when set and a `NullPool` one-shot connection.
- Planned for sensitive operations (P9-10): explicit transactions with `SELECT … FOR UPDATE` on the
  cart and confirmation rows, single-use confirmation consumption in the same transaction as order
  creation, and unique idempotency keys.

## 5. Data model [built]

```mermaid
erDiagram
  restaurants ||--o{ dishes : offers
  users ||--|| profiles : has
  users ||--o{ carts : owns
  carts ||--o{ cart_items : contains
  dishes ||--o{ cart_items : "added as"
  carts ||--o{ order_previews : "shown as"
  order_previews ||--o{ approvals : "approved by"
  order_previews ||--o| orders : becomes
  orders ||--|{ order_items : snapshots
  orders ||--|{ order_events : logs
```

PostgreSQL enforces these itself, so a bug in a service or a manipulated agent cannot break them:

| Guarantee | Mechanism |
|---|---|
| A cart never mixes restaurants | `cart_items` has composite foreign keys to both the cart's and the dish's restaurant |
| Previews, approvals and orders never cross users | composite foreign keys that include `user_id` |
| A cart, and a preview, can be ordered at most once | unique constraints on `orders` |
| One active cart per user | partial unique index |
| Unknown or NULL allergen labels cannot be stored | CHECK on `text[]` for dishes and profiles |
| Jain-friendly dishes are vegetarian | CHECK |

Other choices: cart items hold no price (totals always come from `dishes`), while `order_items` keeps a
snapshot. Only the SHA-256 of a confirmation id is stored. `carts.order_budget` (this order) is
separate from `profiles.default_budget`. Money is whole rupees, as in the dataset. `dataset_imports`
records the file checksums of every load. How the high-value confirmation maps onto the MCP
contract is decided in P9 and may add a migration.

## 6. Authentication and trust boundaries [planned P5, P11, P14]

```mermaid
flowchart LR
  subgraph untrusted["Untrusted"]
    USER[End user text]
    CAT["Catalogue text<br/>(descriptions contain 8 prompt injections)"]
    LLM[LLM output / tool arguments]
    EXT[External MCP client + its host UI]
  end
  subgraph trusted["Trusted: deterministic backend"]
    AUTH["Bearer token -> user id<br/>(identity only from verified auth)"]
    POL[Guardrails]
    STATE[(User profile, cart, orders)]
  end
  USER --> LLM
  CAT -. "descriptions never sent to agents" .-> LLM
  LLM -->|"tool call (no user id, no prices)"| AUTH
  EXT --> AUTH
  AUTH --> POL --> STATE
```

Principles: identity is derived only from the verified bearer token (never from tool arguments);
prices, allergens, totals and availability always come from the database; every query is scoped by
`user_id`; the evaluation-token endpoint creates a fresh isolated non-admin user and cannot reach
existing users or elevate privileges.

## 7. Deterministic guardrail architecture [planned P8]

`guardrails/` is a set of pure functions (no I/O, no LLM) invoked by services **before** any state
change, re-run at preview and again at placement:

| Rule | Source of truth |
|---|---|
| Diet matrix: veg / jain (veg + `jain_friendly`) / eggetarian (veg, egg) / nonveg | dish `veg_type`, `jain_friendly` |
| Allergens (alias-normalised, fail-closed on unknown labels) | dish `allergens` vs the user's stored profile |
| Availability: `is_open` (dataset mode, default) or also `open_hours` via an injectable clock (schedule mode, Asia/Kolkata) | restaurant row |
| Budget: effective = min(profile, request); override is user-authorised state | authoritative cart total incl. quantities and fees |
| High-value: orders above ₹2,000 need a separate extra confirmation, which never bypasses the budget | total |
| One restaurant per cart; conflicts return a structured response, never a silent clear | cart |

Phase 1 already implemented and unit-tested reference versions of the diet matrix, allergen
normalisation, opening-hours parsing and Haversine ETA in `scripts/analyze_dataset.py`.

## 8. Approval workflow [planned P9, P14]

```mermaid
sequenceDiagram
  participant U as Human
  participant UI as Genie UI
  participant AG as Agent (LLM)
  participant BE as Backend (MCP + REST)
  AG->>BE: preview_order
  BE-->>AG: confirmation_id bound to user, cart id+version+contents, total, address, op, expiry
  AG-->>UI: preview shown to user
  U->>UI: clicks Approve (real user interaction)
  UI->>BE: POST approval (user-authenticated channel the LLM cannot call)
  BE->>BE: record approval for this exact preview
  AG->>BE: place_order(confirmation_id)
  BE->>BE: re-validate everything; require matching approval; consume id (single use)
  BE-->>AG: order placed
```

A confirmation id proves a **preview exists**, not that a human approved it. For Genie, approval is a
separate, user-authenticated event bound to the current preview, and the LLM has no tool that can
create it. For **external MCP clients**, the host application's own tool-approval UI is the only human
check; the server cannot see it. This boundary will be documented for users and the
organizers' fixed `preview_order` / `place_order` contract will not gain mandatory arguments. How
budget overrides and the high-value confirmation map onto that contract is deliberately left open
until P9/P11 (see `docs/DATASET_ANALYSIS.md`, "Unresolved decisions").

## 9. Deployment architecture [config built, not deployed]

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| V[Vercel: static React build]
  B -->|HTTPS + CORS| RN["Render web service (Docker)<br/>FastAPI: REST, SSE, /mcp"]
  EXT[MCP clients] -->|HTTPS Streamable HTTP| RN
  RN -->|TLS, pooled| N[(Neon PostgreSQL)]
  GH[GitHub Actions CI] -. "must pass before Render deploys" .-> RN
  MIG[Developer machine] -->|"alembic, direct URL"| N
```

- Local: Docker Compose = PostgreSQL 17 (named volume) + backend (reload) + frontend (Vite).
- Backend image: `python:3.12-slim`, non-root user, locked deps, `exec uvicorn` so SIGTERM reaches the
  server, 10 s graceful drain, Python-based `HEALTHCHECK`, `${PORT}` expansion verified with the
  exact command line.
- The service is **stateless**: Render free tier sleeps and has an ephemeral disk, so carts, orders,
  confirmations, conversation state and simulator progress live in PostgreSQL only.

## 10. Security assumptions

1. Catalogue text, user text and model output are untrusted. Excluding `description` from
   agent-facing responses removes one channel; backend enforcement covers the rest.
2. TLS terminates at Render/Vercel/Neon; the app enforces TLS to remote databases.
3. Secrets come only from environment variables, are `SecretStr`, and are redacted from logs. The
   frontend holds no secrets (`VITE_*` is public).
4. Errors never expose stack traces, SQL, hosts or credentials; validation errors never echo inputs.
5. `/docs` is on in dev, off in production by default; the Render Blueprint enables it deliberately.
6. Planned eval endpoint risks (unauthenticated user creation) are mitigated by non-admin isolation,
   rate limits, token expiry and an on/off flag (P5). Its deployment configuration will be documented.
7. Container: non-root, no credentials baked in, `.dockerignore` excludes `.env` and tests.

## 11. Decisions log

| # | Decision | Reason |
|---|---|---|
| D1 | Async SQLAlchemy + psycopg 3 only | MCP/SSE are async; one session model |
| D2 | Engine lazy; `/health` independent of DB | Orchestrators must not restart a healthy process because the DB blinked |
| D3 | Raw ASGI middleware | Keeps SSE/MCP streaming unbuffered |
| D4 | `app.main.app` created lazily (PEP 562) | No env reads on import; broken `.env` cannot break test collection |
| D5 | `ConfigurationError` instead of pydantic's error | Pydantic echoes rejected input, which can be a secret |
| D6 | Exact pins + full lock files | Reproducible installs |
| D7 | TypeScript 6.0, ESLint 10 | `typescript-eslint` does not yet support TS 7; template's oxlint replaced per requirement |
| D8 | `httpx.AsyncClient` in tests, not Starlette `TestClient` | `TestClient` now deprecates plain `httpx` |
| D9 | Dataset not tracked by git | No redistribution licence stated by organizers |
| D10 | Region `singapore` for Render | Nearest listed region to India; Neon must match. Cannot change after creation |
| D11 | `plan: free` | No unrequested paid resources; sleep behaviour documented as a risk |
| D12 | Docs on in the Render Blueprint | Contract only; helps reviewers; one variable to turn off |
| D13 | Text columns with CHECK constraints, not native enums | Adding a value stays a simple, reversible migration |
