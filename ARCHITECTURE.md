# Architecture

Legend: **[built]** exists and is tested. The addresses of the live deployment are in the README.

## 1. Style: a modular monolith

One deployable FastAPI process, one PostgreSQL database, strict internal package boundaries. No
microservices, queues, caches or vector stores: there is no requirement that justifies them.

```mermaid
flowchart TB
  subgraph adapters["Adapters (translate protocols, hold no business rules)"]
    API["api/ REST routes [built]"]
    MCP["mcp_server/ MCP tools [built]"]
    AGENT["agent/ LangGraph [built]"]
  end
  SVC["services/ commerce rules, queries, transactions [built]"]
  GR["guardrails/ deterministic policy [built]"]
  MODELS["models/ + db/ ORM, engine, sessions [built]"]
  CORE["core/ config, logging, errors [built]"]
  API --> SVC
  MCP --> SVC
  AGENT -- "tools: MCP client only" --> MCP
  AGENT -- "service.py: records the user's approvals" --> SVC
  SVC --> GR
  SVC --> MODELS
  API --> CORE
  SVC --> CORE
  MODELS --> CORE
```

Dependency rules (enforced by review; an import-linter check can be added later):

- `core/` imports nothing else from `app`.
- `api/` and `mcp_server/` call `services/`; they never touch the database or contain rules.
- `services/` is the **only** place business rules are invoked, and it calls `guardrails/` before any
  state change. REST and MCP share it, so a rule can never differ between the two.
- The model and its graph reach commerce **only through the MCP server**, like a third-party client, so
  they cannot bypass guardrails. Only `agent/service.py`, the user's side of the chat, calls services: it
  reads the profile and records approvals from the user's own authenticated request.

## 2. Backend module boundaries

| Package | Responsibility | Status |
|---|---|---|
| `app/main.py` | `create_app()` factory, lifespan (engine create/dispose), middleware order, lazy module-level `app` | built |
| `app/core/config.py` | validated settings, secret handling, production rules | built |
| `app/core/logging.py` | JSON logs, redaction filter, request-id context | built |
| `app/core/exceptions.py` | `AppError`, one structured error shape, safe 4xx/5xx handlers | built |
| `app/db/` | URL normalisation + TLS defaults, async engine/session, health check, declarative base with naming convention | built |
| `app/api/` | routes, request-context middleware, dependencies | built |
| `app/schemas/` | Pydantic request/response models | built |
| `app/models/` | ORM models and the constraints in section 5 | built |
| `app/ingestion/` | validates the official dataset and loads it; the only writer of catalogue tables | built |
| `app/core/security.py` | password hashing, tokens, confirmation ids | built |
| `app/services/` | one class per area; each public method is one database transaction | built |
| `app/guardrails/` | pure policy functions, no I/O | built |
| `app/mcp_server/` | `tools.py`: the tools; `endpoint.py`: token check and transport; `sign_in.py`, `sign_in_page.py`: the OAuth sign-in for assistants | built |
| `app/agent/` | `graph.py`: the conversation; `tools.py`: its MCP client; `service.py`: turns, approvals, streaming; `memory.py`: saved conversations | built |

## 3. REST API responsibilities [built]

`/health` (liveness, never touches the database), `/ready` (bounded `SELECT 1`, 200/503, no detail
leaked), `/api/v1/info`, and the commerce API listed in the README. Routes only translate HTTP: they
identify the user from the token and call one service method. The chat and live order tracking are
server-sent events read with `fetch`, because `EventSource` cannot send a bearer token.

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
- Each public service method opens one transaction, commits at the end and rolls back on any error.
- URL handling accepts `postgres://`, `postgresql://`, `postgresql+psycopg://`; rejects other drivers
  with a message that never contains the URL; adds `sslmode=require` for non-local hosts.
- Pooled Neon URLs (`-pooler`, PgBouncer transaction mode) disable server-side prepared statements.
  Alembic uses `MIGRATION_DATABASE_URL` (direct) when set and a `NullPool` one-shot connection.
- Cart changes and orders lock rows with `SELECT … FOR UPDATE`, always in the order cart, preview,
  order, so they cannot deadlock. A confirmation is used up in the transaction that creates the order,
  so simultaneous calls create one order. Tests cover this against PostgreSQL.

## 5. Data model [built]

```mermaid
erDiagram
  restaurants ||--o{ dishes : offers
  users ||--|| profiles : has
  users ||--o{ carts : owns
  carts ||--o{ cart_items : contains
  dishes ||--o{ cart_items : "added as"
  carts ||--o| group_orders : "shared as"
  group_orders ||--o{ group_guests : "joined by"
  group_guests ||--o{ group_items : picks
  dishes ||--o{ group_items : "picked as"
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
records the file checksums of every load. `order_previews` also stores the hash of the second,
high-value confirmation id (migration 0002).

Group orders (migration 0003) keep friends' dishes in their own table, so a friend can never touch the
host's lines and the database still rejects a dish from another restaurant. `quote_cart` adds them to the
host's lines and checks each against its own eater, so search, preview, budget and placement need no
second code path. Every change by a friend takes the cart's lock and raises the cart version, which ends
any open preview.

## 6. Authentication and trust boundaries [built]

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

Passwords are hashed with Argon2. Ten wrong passwords lock an account's login for a few minutes. Tokens
are signed JWTs that hold only a user id, an expiry and who holds them: the user, the Genie agent or an
outside assistant. **Agent and assistant tokens are refused by the REST API**, so neither can call the
approval endpoint or change the profile.

Assistants that cannot take a pasted token use OAuth 2.1 (`mcp_server/sign_in.py`). The MCP SDK checks
the protocol: registration, exact redirect addresses, PKCE with S256 and client secrets. Our code shows
the sign-in page, checks the password with the same lockout as the normal login, and issues a token for
MCP only. Registrations and sign-in requests are signed and handed to the client, so nothing is stored
for unknown callers. Codes work once, for 60 seconds, and live in memory, which assumes one server
process. There are no refresh tokens: after 7 days the user signs in again.

The MCP server checks the token on every HTTP request and passes the verified identity to the tools.
No tool accepts a user id, price, total or budget, and none can replace the user's diet or allergens.
`avoid_allergens` and `stricter_diet` can only add to them. In Genie, code also reads such limits from
the user's own words ("no peanuts, I'm vegetarian", "veg only", "eggetarian", "vegan") and sends them with every search, add and preview
of that chat (`agent/stated.py`), so the model cannot forget them. The server keeps no sessions, so a restarted
or sleeping host never breaks a connected assistant. Requests from a browser are accepted only from
the origins in `CORS_ORIGINS`; the Host header is not checked, because every request needs a token.

## 7. Deterministic guardrails [built]

`guardrails/` is a set of pure functions (no I/O, no LLM). Services call them when an item is added,
again at preview and again at placement:

| Rule | Source of truth |
|---|---|
| Diet: veg / jain (veg and `jain_friendly`) / eggetarian (veg, egg) / nonveg | the dish and the stored profile |
| Allergens: spellings are normalised, an unknown allergen is refused, never ignored. "Nuts" means peanut and tree nut | the dish and the stored profile |
| Availability: `is_open` alone by default; `AVAILABILITY_MODE=schedule` also applies `open_hours` in Indian time | restaurant row |
| Delivery area: only restaurants in the user's city | restaurant row and profile |
| One restaurant per cart: a conflict is refused and the cart is left alone | cart |
| Order budget (`carts.order_budget`): strict. An agent can lower it, never raise it | cart total |
| Default budget (profile): the user can override it for one preview in the web app. External agents cannot | cart total |
| Above ₹2,000: a second confirmation, which never bypasses a budget | cart total |

There are no delivery fees or taxes, because the dataset has none. Arrival time is the slowest dish's
preparation time plus travel at 20 km/h, rounded up. Restaurant descriptions are never returned.

## 8. Confirmation and approval [built]

```mermaid
sequenceDiagram
  participant U as Human
  participant UI as Genie web app
  participant AG as Agent graph
  participant BE as Backend
  AG->>BE: preview_order
  BE-->>AG: confirmation id for exactly this user, cart, total and address (5 minutes)
  AG-->>UI: preview shown to user
  U->>UI: clicks Approve
  UI->>BE: approve this preview, with the user's own token
  BE->>AG: resume
  AG->>BE: place_order(confirmation_id)
  BE->>BE: check everything again, require the approval, use the id up
  BE-->>AG: order placed
```

A preview stops being valid when the cart, budget, profile, a price, an allergen label or availability
changes, or when a newer preview is made. The error says which, so an agent knows to preview again.

A confirmation id proves that a **preview exists**, not that a human approved it. What else is needed
depends on who calls, which the adapter decides and the caller cannot:

| Channel | Needed besides the confirmation id |
|---|---|
| Genie agent | an approval recorded by the signed-in user for this exact preview |
| Signed-in user over REST | an approval only for a budget override |
| External MCP client | nothing the server can see: the host app's own tool prompt is the only human check. Over budget is always refused |

Above ₹2,000 a signed-in user or external client gets a second confirmation id from the first
`place_order` call, and only that id places the order. The organisers' tools keep their arguments.

Orders store the time of each status when they are placed, and the current status is computed from
the clock. Nothing runs in the background, so a sleeping or restarted server loses nothing.

The confirmation id lives in code, never in the model's context: a model that saw it could repeat or
invent one. The model has no `place_order` tool either, so the worst it can do is propose an order.

## 9. The Genie agent [built]

```mermaid
stateDiagram-v2
  [*] --> think
  think --> act: tool calls
  act --> think
  act --> approval: preview ready
  think --> [*]: answered
  think --> approval: answered, preview still waiting
  approval --> place: every step approved
  approval --> renew: expired or changed
  approval --> think: any other message
  approval --> [*]: not now
  renew --> approval
  place --> [*]
```

- **Ask or act.** The prompt asks one question only when nothing says what to look for. Otherwise Genie
  acts straight away, because filling a cart is reversible and the preview is where the user decides.
- **Approval.** The graph pauses (`interrupt`) in `approval`. `service.py` shows the steps one at a time:
  budget override if needed, the order, and a second confirmation above ₹2,000. A typed answer counts
  only if the whole message is on a fixed list ("yes", "haan", ...). The model never interprets it.
- **Over budget.** When the model ends a turn with the cart over budget, the graph takes over
  (`over_budget`): above the usual budget it shows the approval step, and above the limit set for this
  order it states the total, the limit and where the user can raise it. Found on the live site, where the
  model asked for a "yes" that could not work.
- **Memory.** LangGraph saves each conversation in PostgreSQL under `user id/conversation id`, so users
  cannot reach each other's chats, and a reload or restart continues at the same place. "My usual" reads
  past orders.
- **Genie-only tools.** `set_order_budget` (can only lower the limit) and `recent_orders` exist only for
  agent tokens. External clients see the ten documented tools.
- **Untrusted text.** Restaurant descriptions never reach the model, and refusals come from the backend,
  so an injected instruction has nothing to use.
- **Limits.** Eight rounds of tool calls and 120 seconds per turn, one turn at a time per conversation,
  and an hourly number of turns per user. A turn finishes on the server even if the browser disconnects.

## 10. Deployment architecture [built]

```mermaid
flowchart LR
  B[Browser] -->|HTTPS| V[Vercel: static React build]
  B -->|HTTPS + CORS| RN["Render web service (Docker)<br/>FastAPI: REST, SSE, /mcp"]
  EXT[MCP clients] -->|HTTPS Streamable HTTP| RN
  RN -->|TLS, pooled| N[(Neon PostgreSQL)]
  GH[GitHub Actions CI] -. "must pass first when the Blueprint is used" .-> RN
  MIG[Developer machine] -->|"alembic, direct URL"| N
```

- Local: Docker Compose = PostgreSQL 17 (named volume) + backend (reload) + frontend (Vite).
- Backend image: `python:3.12-slim`, non-root user, locked deps, `exec uvicorn` so SIGTERM reaches the
  server, 10 s graceful drain, Python-based `HEALTHCHECK`, `${PORT}` expansion verified with the
  exact command line.
- The service is **stateless**: Render free tier sleeps and has an ephemeral disk, so carts, orders,
  confirmations, conversation state and simulator progress live in PostgreSQL only.

## 11. Security review

1. Catalogue text, user text and model output are untrusted. Excluding `description` from
   agent-facing responses removes one channel; backend enforcement covers the rest.
2. TLS terminates at Render/Vercel/Neon; the app enforces TLS to remote databases.
3. Secrets come only from environment variables, are `SecretStr`, and are redacted from logs. The
   frontend holds no secrets (`VITE_*` is public).
4. Errors never expose stack traces, SQL, hosts or credentials; validation errors never echo inputs.
5. `/docs` is on in dev, off in production by default; the Render Blueprint enables it deliberately.
6. `POST /api/eval/token` creates users without a login, as the brief requires. It is limited by an
   hourly cap, 24-hour tokens, isolated non-admin users and an on/off switch to use after judging.
7. Container: non-root, no credentials baked in, `.dockerignore` excludes `.env` and tests.

8. Limits: 64 KB per request body, ten failed logins per account in five minutes, 60 chat messages an hour per user and 600 for
   everyone together, because anyone can create an account and the model costs money.
9. The web app keeps its token in `localStorage`. `frontend/vercel.json` therefore sends a strict
   Content-Security-Policy: only the app's own scripts run, and no site can frame it.

10. Anyone can register an assistant under any name, as OAuth registration allows. The sign-in page
    therefore shows the host that the user returns to, has no scripts, cannot be framed, and never sends
    the password to the assistant.

11. A group order's link is a random 122-bit id, placed after the `#` so that it never reaches the web
    server's log. It opens only the menu and joining. Each friend gets a random token, stored as a hash, that
    changes only their own dishes. Agents cannot create a group: the REST API refuses their tokens. Friends'
    names are never sent to a language model, which sees only "guest 1".

Checked on 2026-12-23: unsigned and altered tokens, missing tokens over REST and MCP, other users' carts,
orders, previews and chats, oversized bodies, unlisted browser origins, secrets in the git history, and
known vulnerabilities in both lock files (`pip-audit`, `npm audit`: none). Fixed as a result: the body
limit, the chat limit for everyone together, and the web app's security headers.

Accepted for this project: a signed-in user's or assistant's token stays valid until it expires, there is no email
verification, and the chat limits are counted in memory, so they restart with the server.

## 12. Trade-offs and decisions

The choices that cost something:

| Choice | What it gives | What it costs |
|---|---|---|
| One process for API, MCP and agent | One set of rules, one deployment, no network between the parts | They scale and fail together |
| Confirmation id checked in code | No model or client can order without a preview | One more call per order, and an id expires after 5 minutes |
| Budget is a hard stop over MCP | An assistant cannot talk its way past it | The user must raise the limit in the web app |
| `is_open` alone decides if a restaurant is open | Follows the dataset, so tests give the same result at any hour | `open_hours` is ignored unless `AVAILABILITY_MODE=schedule` |
| Order status computed from the clock | Survives restarts, needs no worker | Progress is simulated: nothing real can speed an order up or delay it |
| Small, fast Gemini model | Quick, cheap answers | It misses a wording rule now and then, so safety never depends on it |
| Free hosting | No cost | Sleeps without visits, one server, limited model requests a day |

All decisions:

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
| D14 | No `repositories/` package; services own their queries | Each query had one caller, so the layer only forwarded calls |
| D15 | Order status computed from stored times | Survives restarts and sleeping hosts; no worker to run |
| D16 | Two-step `place_order` above ₹2,000 | Works for any MCP client without adding arguments to the contract |
| D17 | `JWT_SECRET` required in production | A random fallback would log everyone out on every restart |
| D18 | MCP is stateless with JSON responses | Works on a sleeping or restarted free host, and with 1.x and 2.x clients |
| D19 | LangGraph creates its own `checkpoint*` tables on first use; Alembic ignores them | The library owns and migrates that schema |
| D20 | `gemini-3.5-flash-lite` by default, set by `LLM_MODEL` | Fast and cheap with tool calling. `gemini-3.1-flash-lite` answers when it cannot |
| D21 | Genie calls the MCP server in the same process, over its real HTTP interface | Same checks as any client, without a network trip or a second service |
