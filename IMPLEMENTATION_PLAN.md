# IMPLEMENTATION_PLAN.md: Multi-Model Containerized CPU AI Inference Platform

**Title (TR):** Konteyner Sanallaştırma ve Yük Dengeleme Tabanlı Çok Modelli Yapay Zekâ Çıkarım Platformu
**Code name:** `infergate`
**Targets:** Windows 11 + Docker Desktop (local, \$0) → GCP `e2-standard-2` Ubuntu VM (2 vCPU / 8 GB). The same files and the same commands work on both.

> **Rules for the coding models (Neon / Hydrogen):** Implement **exactly** what this file says, phase by phase (§9). Don't add frameworks, build tools, Redis, Kubernetes, or extra features. Every `*.sh` file must use **LF** line endings. If something here turns out to be impossible, stop and report it instead of improvising.

---

## 0. Key Architecture Decisions (and the one stack change)

| Decision | Choice | Why |
|---|---|---|
| Model worker | **Official `ghcr.io/ggml-org/llama.cpp:server` image** (one image, configured per model through `LLAMA_ARG_*` env vars) **instead of a custom FastAPI + `llama-cpp-python` image** | No 10-minute C++ compile, no worker code to maintain, and a native OpenAI-compatible API. Built-in **parallel slots** (`--parallel 2` = one container serves 2 users at once, each with its own KV cache; a 3rd request waits in a queue), continuous batching, a `/health` endpoint, and per-request `timings` (tokens/s). This is the student's "1 container serves 2 users" idea, built into the server. |
| Worker load balancing | **Internal `model-lb` Nginx** on `backend_net` (`least_conn`) | The edge Nginx stays on `frontend_net` only, so the network segmentation holds. `least_conn` suits long-running LLM requests better than round-robin. It adds an `X-Upstream-Addr` header so we can prove which replica answered. |
| Static UI | Served directly by the **edge Nginx** | The gateway only handles the API. |
| Context memory | **Stateless workers, stateful PostgreSQL** | The gateway reads the last N messages for a session (filtered by `user_id`), builds the prompt, and the worker forgets it after replying. Any replica can serve any user. |
| Model download | One-shot **`model-init`** container on a separate `egress_net` | It's the only container that touches the internet. Models land once in `models_data`, and workers mount that volume **read-only**. |

Verified GGUF URLs (HTTP 200 checked on 2026-12-04):

| key | file | size | URL |
|---|---|---|---|
| `smol135` | `SmolLM2-135M-Instruct-Q4_K_M.gguf` | 105 MB | `https://huggingface.co/bartowski/SmolLM2-135M-Instruct-GGUF/resolve/main/SmolLM2-135M-Instruct-Q4_K_M.gguf` |
| `smol360` | `SmolLM2-360M-Instruct-Q4_K_M.gguf` | 271 MB | `https://huggingface.co/bartowski/SmolLM2-360M-Instruct-GGUF/resolve/main/SmolLM2-360M-Instruct-Q4_K_M.gguf` |
| `qwen05` | `qwen2.5-0.5b-instruct-q4_k_m.gguf` | 491 MB | `https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/main/qwen2.5-0.5b-instruct-q4_k_m.gguf` |

---

## 1. Directory & File Tree

```
infergate/                          (= workspace root)
├── .env.example                    # copy to .env
├── .gitattributes                  # "*.sh text eol=lf"
├── .gitignore                      # .env, bench/results/*, __pycache__
├── README.md                       # run instructions (goes into the final ZIP)
├── docker-compose.yml              # constrained (cgroups ON) — default
├── docker-compose.unconstrained.yml# override: cgroups OFF (noisy-neighbor baseline)
├── scripts/
│   └── download_models.sh          # used by model-init
├── db/
│   └── init.sql                    # schema + model seed rows
├── nginx/
│   ├── edge.conf                   # public :80 → static UI + /api → gateway
│   └── model-lb.conf               # internal LB → worker upstreams
├── gateway/
│   ├── Dockerfile
│   ├── requirements.txt            # fastapi, uvicorn[standard], asyncpg, httpx, pydantic
│   └── app/
│       ├── __init__.py
│       ├── main.py                 # app factory, lifespan (db pool + httpx client), routers, /api/health
│       ├── config.py               # env settings
│       ├── db.py                   # asyncpg pool helpers
│       ├── security.py             # pbkdf2 hashing, token issue/verify, get_current_user dependency
│       ├── schemas.py              # pydantic request/response models
│       ├── inference.py            # context stitching + call to model-lb + telemetry insert
│       ├── routes_auth.py
│       ├── routes_chat.py          # models, sessions, messages
│       └── routes_telemetry.py
├── frontend/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── noisy/
│   └── Dockerfile                  # debian-slim + stress-ng (noisy neighbor)
└── bench/
    ├── requirements.txt            # httpx, matplotlib
    ├── loadtest.py                 # asyncio + httpx load generator → per-request CSV
    ├── stats_logger.py             # docker stats → CSV every 1 s
    ├── run_experiments.py          # orchestrates experiments A/B/C (cross-platform)
    ├── plot.py                     # CSV → PNG charts for the report
    └── results/                    # generated output (CSV, PNG)
```

---

## 2. Services, Networks, Volumes (Virtualization Map)

```mermaid
flowchart LR
  U["Browser / bench"] -->|":80"| E["edge (nginx)"]
  subgraph frontend_net
    E
    G["gateway (FastAPI)"]
  end
  subgraph backend_net ["backend_net (internal: true)"]
    G --> L["model-lb (nginx, least_conn)"]
    G --> P[("postgres")]
    L --> W1["worker-smol135 x2"]
    L --> W2["worker-smol360"]
    L --> W3["worker-qwen05"]
    N["noisy (profile)"]
  end
  subgraph egress_net
    I["model-init (one-shot)"]
  end
  I -->|"writes"| V[("models_data")]
  V -->|":ro"| W1 & W2 & W3
  P --- PV[("pg_data")]
```

| Service | Image | Networks | cgroups limit (constrained) | Notes |
|---|---|---|---|---|
| `edge` | `nginx:1.27-alpine` | frontend_net | 0.25 CPU / 64M | ports `${HTTP_PORT:-80}:80`; mounts `./frontend:/usr/share/nginx/html:ro`, `./nginx/edge.conf:/etc/nginx/conf.d/default.conf:ro` |
| `gateway` | build `./gateway` | frontend_net, backend_net | 0.5 CPU / 256M | `uvicorn app.main:app --host 0.0.0.0 --port 8000` (1 process, async) |
| `model-lb` | `nginx:1.27-alpine` | backend_net | 0.25 CPU / 64M | mounts `./nginx/model-lb.conf:/etc/nginx/conf.d/default.conf:ro` |
| `worker-smol135` | `ghcr.io/ggml-org/llama.cpp:server` | backend_net | 0.5 CPU / 512M **each** | `deploy.replicas: ${SMOL135_REPLICAS:-2}`, threads 1 |
| `worker-smol360` | same | backend_net | 0.75 CPU / 1G | threads 1 |
| `worker-qwen05` | same | backend_net | 1.0 CPU / 1280M | threads 1 |
| `postgres` | `postgres:16-alpine` | backend_net | 0.5 CPU / 512M | volume `pg_data`, `./db/init.sql` → `/docker-entrypoint-initdb.d/01-init.sql:ro` |
| `model-init` | `curlimages/curl:8.10.1` | egress_net | none | `user: "0:0"`, `restart: "no"`, `entrypoint: ["sh","/scripts/download_models.sh"]` |
| `noisy` | build `./noisy` | backend_net | 0.5 CPU / 256M | `profiles: ["noisy"]`; `stress-ng --cpu 4 --vm 1 --vm-bytes 384M --timeout 0` |

Estimated RAM (constrained): about 4.3 GB at most, which fits in 8 GB with headroom. CPU limits are **ceilings** and may add up to more than 2 vCPU.

### 2.1 `docker-compose.yml` skeleton (contract — fill in the details)

```yaml
name: infergate

x-worker: &worker
  image: ghcr.io/ggml-org/llama.cpp:server
  networks: [backend_net]
  volumes: ["models_data:/models:ro"]
  restart: unless-stopped
  depends_on:
    model-init: { condition: service_completed_successfully }
  healthcheck:
    test: ["CMD", "curl", "-fsS", "http://localhost:8080/health"]
    interval: 5s
    timeout: 3s
    retries: 30

services:
  model-init:
    image: curlimages/curl:8.10.1
    user: "0:0"
    entrypoint: ["sh", "/scripts/download_models.sh"]
    volumes: ["models_data:/models", "./scripts:/scripts:ro"]
    networks: [egress_net]
    restart: "no"

  worker-smol135:
    <<: *worker
    environment:
      LLAMA_ARG_MODEL: /models/SmolLM2-135M-Instruct-Q4_K_M.gguf
      LLAMA_ARG_HOST: 0.0.0.0
      LLAMA_ARG_PORT: "8080"
      LLAMA_ARG_CTX_SIZE: "4096"     # split across slots → 2048 tokens per user
      LLAMA_ARG_N_PARALLEL: "2"      # 2 concurrent users per container
      LLAMA_ARG_THREADS: "1"
      LLAMA_ARG_ALIAS: smol135
    deploy:
      replicas: ${SMOL135_REPLICAS:-2}
      resources:
        limits: { cpus: "0.50", memory: 512M }
  # worker-smol360 / worker-qwen05: same pattern, see table above (no replicas key)

  model-lb:
    image: nginx:1.27-alpine
    volumes: ["./nginx/model-lb.conf:/etc/nginx/conf.d/default.conf:ro"]
    networks: [backend_net]
    depends_on:
      worker-smol135: { condition: service_healthy }
      worker-smol360: { condition: service_healthy }
      worker-qwen05:  { condition: service_healthy }
    deploy: { resources: { limits: { cpus: "0.25", memory: 64M } } }

  postgres:  # env POSTGRES_DB/USER/PASSWORD from .env; healthcheck pg_isready
  gateway:   # build ./gateway; env from .env; depends_on postgres healthy + model-lb started
  edge:      # depends_on gateway
  noisy:     # build ./noisy; profiles: ["noisy"]; limits 0.5 CPU / 256M

networks:
  frontend_net: { driver: bridge }
  backend_net:  { driver: bridge, internal: true }
  egress_net:   { driver: bridge }

volumes:
  models_data:
  pg_data:
```

### 2.2 `docker-compose.unconstrained.yml` (cgroups OFF override)

Requires Compose ≥ 2.24 (`!reset`). Check with `docker compose version`.

```yaml
services:
  worker-smol135: { deploy: { resources: !reset {} } }
  worker-smol360: { deploy: { resources: !reset {} } }
  worker-qwen05:  { deploy: { resources: !reset {} } }
  noisy:          { deploy: { resources: !reset {} } }
```

Usage: `docker compose -f docker-compose.yml -f docker-compose.unconstrained.yml --profile noisy up -d`

### 2.3 `scripts/download_models.sh` behavior

`set -eu`. For each of the 3 files in §0: if `/models/<file>` exists and is larger than 1 MB, skip it. Otherwise download with `curl -fL --retry 3 -o /models/<file>.part <url>`, then `mv` it into place. Print a summary and `exit 0`. That makes it idempotent, so later `up` calls finish instantly.

### 2.4 `nginx/model-lb.conf`

```nginx
upstream smol135 { least_conn; server worker-smol135:8080 max_fails=2 fail_timeout=5s; keepalive 16; }
upstream smol360 { least_conn; server worker-smol360:8080; keepalive 8; }
upstream qwen05  { least_conn; server worker-qwen05:8080;  keepalive 8; }
server {
  listen 80;
  proxy_http_version 1.1;  proxy_set_header Connection "";
  proxy_read_timeout 180s; proxy_send_timeout 180s;
  add_header X-Upstream-Addr $upstream_addr always;
  location /smol135/ { proxy_pass http://smol135/; }
  location /smol360/ { proxy_pass http://smol360/; }
  location /qwen05/  { proxy_pass http://qwen05/;  }
}
```

Nginx resolves `worker-smol135` to **all** replica IPs **at startup** (through Docker's embedded DNS). That's why you must run `docker compose restart model-lb` after every `--scale` change (the experiment script does this).

### 2.5 `nginx/edge.conf`

`listen 80`. `root /usr/share/nginx/html`, with `location / { try_files $uri /index.html; }`. `location /api/ { proxy_pass http://gateway:8000; proxy_read_timeout 180s; client_max_body_size 64k; }` (no trailing slash, so the `/api` prefix is kept). Set the `X-Real-IP` header.

---

## 3. PostgreSQL Schema (`db/init.sql`): also the ERD source

```sql
CREATE TABLE users (
  id            BIGSERIAL PRIMARY KEY,
  username      VARCHAR(32) NOT NULL UNIQUE,
  password_hash TEXT        NOT NULL,                 -- pbkdf2_sha256$iter$salt_hex$hash_hex
  created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE auth_tokens (
  token_hash CHAR(64)    PRIMARY KEY,                 -- sha256 hex of the bearer token
  user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX idx_tokens_user ON auth_tokens(user_id);

CREATE TABLE models (
  key             VARCHAR(16) PRIMARY KEY,            -- smol135 | smol360 | qwen05
  display_name    VARCHAR(64) NOT NULL,
  gguf_file       VARCHAR(128) NOT NULL,
  params_millions INT NOT NULL,
  upstream_path   VARCHAR(32) NOT NULL,               -- '/smol135/'
  is_active       BOOLEAN NOT NULL DEFAULT TRUE
);

CREATE TABLE chat_sessions (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  user_id    BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  model_key  VARCHAR(16) NOT NULL REFERENCES models(key),
  title      VARCHAR(80) NOT NULL DEFAULT 'New chat',
  created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_sessions_user_updated ON chat_sessions(user_id, updated_at DESC);

CREATE TABLE messages (
  id          BIGSERIAL PRIMARY KEY,
  session_id  UUID        NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
  role        VARCHAR(10) NOT NULL CHECK (role IN ('user','assistant')),
  content     TEXT        NOT NULL,
  model_key   VARCHAR(16) REFERENCES models(key),     -- set for assistant rows
  token_count INT,
  created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_messages_session ON messages(session_id, id);

CREATE TABLE inference_logs (
  id                 BIGSERIAL PRIMARY KEY,
  user_id            BIGINT      NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  session_id         UUID        REFERENCES chat_sessions(id) ON DELETE SET NULL,
  message_id         BIGINT      REFERENCES messages(id) ON DELETE SET NULL,  -- assistant msg
  model_key          VARCHAR(16) NOT NULL REFERENCES models(key),
  worker_addr        VARCHAR(64),                     -- from X-Upstream-Addr
  status             VARCHAR(10) NOT NULL CHECK (status IN ('ok','error','timeout')),
  http_status        SMALLINT,
  prompt_tokens      INT,
  completion_tokens  INT,
  gateway_latency_ms INT NOT NULL,                    -- end-to-end inside the gateway
  inference_ms       INT,                             -- worker timings.prompt_ms + predicted_ms
  tokens_per_sec     NUMERIC(8,2),                    -- worker timings.predicted_per_second
  error              TEXT,
  created_at         TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_logs_model_time ON inference_logs(model_key, created_at DESC);
CREATE INDEX idx_logs_user_time  ON inference_logs(user_id, created_at DESC);

INSERT INTO models VALUES
 ('smol135','SmolLM2 135M Instruct','SmolLM2-135M-Instruct-Q4_K_M.gguf',135,'/smol135/',TRUE),
 ('smol360','SmolLM2 360M Instruct','SmolLM2-360M-Instruct-Q4_K_M.gguf',360,'/smol360/',TRUE),
 ('qwen05','Qwen2.5 0.5B Instruct','qwen2.5-0.5b-instruct-q4_k_m.gguf',494,'/qwen05/',TRUE);
```

ERD relationships: `users 1─N auth_tokens`, `users 1─N chat_sessions`, `chat_sessions 1─N messages`, `models 1─N chat_sessions`, `models 1─N messages`, `users 1─N inference_logs`, `chat_sessions 1─N inference_logs`, `messages 1─0..1 inference_logs`.

**Tenant isolation rule:** every query on sessions, messages, or logs **must** include `user_id = $current_user`. Another user's session returns **404** (not 403), so session IDs can't be enumerated.

---

## 4. REST API Contracts

### 4.1 Gateway (public, behind edge at `/api`)

All requests and responses are JSON. Errors look like `{"detail": "..."}`. Auth header: `Authorization: Bearer <token>`.

| Method & Path | Auth | Request | Response |
|---|---|---|---|
| `GET /api/health` | – | – | `200 {"status":"ok","db":"ok"}` |
| `POST /api/auth/register` | – | `{"username":"^[a-z0-9_]{3,32}$","password":"min 6"}` | `201 {"user_id":1,"username":"ali","token":"..."}` · `409` if taken |
| `POST /api/auth/login` | – | same | `200` same shape · `401` |
| `POST /api/auth/logout` | ✔ | – | `204` (deletes token row) |
| `GET /api/me` | ✔ | – | `{"user_id":1,"username":"ali"}` |
| `GET /api/models` | ✔ | – | `[{"key":"smol135","display_name":"...","params_millions":135,"status":"ok\|loading\|down"}]` (status = GET `model-lb/{key}/health`, 2 s timeout, cached 5 s) |
| `GET /api/sessions` | ✔ | – | `[{"id":"uuid","title":"...","model_key":"smol135","updated_at":"iso","message_count":4}]` |
| `POST /api/sessions` | ✔ | `{"model_key":"smol135","title":null}` | `201 {session}` · `400` unknown model |
| `GET /api/sessions/{id}` | ✔ | – | `{"session":{...},"messages":[{"id":1,"role":"user","content":"...","model_key":null,"created_at":"iso"}]}` · `404` |
| `PATCH /api/sessions/{id}` | ✔ | `{"title"?:str,"model_key"?:str}` | `200 {session}` |
| `DELETE /api/sessions/{id}` | ✔ | – | `204` |
| `POST /api/sessions/{id}/messages` | ✔ | `{"content":"1..4000 chars","max_tokens":256 (16..512),"temperature":0.7 (0..1.5),"seed":null}` | `200` ↓ · `404` · `502` worker error · `504` timeout |
| `GET /api/telemetry/recent?limit=20` | ✔ | – | the caller's own `inference_logs` rows (newest first) |
| `GET /api/telemetry/summary?window_minutes=5` | ✔ | – | `[{"model_key":"smol135","requests":40,"errors":0,"avg_latency_ms":2100,"p95_latency_ms":3900,"avg_tokens_per_sec":41.2,"workers":{"172.20.0.5:8080":21,"172.20.0.6:8080":19}}]` (p95 via `percentile_cont(0.95)`) |

`POST /messages` success response:

```json
{
  "user_message":      {"id": 10, "role": "user", "content": "...", "created_at": "iso"},
  "assistant_message": {"id": 11, "role": "assistant", "content": "...", "model_key": "smol135", "created_at": "iso"},
  "telemetry": {"model_key": "smol135", "worker_addr": "172.20.0.5:8080", "gateway_latency_ms": 2140,
                "inference_ms": 2050, "prompt_tokens": 88, "completion_tokens": 120, "tokens_per_sec": 58.5}
}
```

### 4.2 Message handling pseudocode (`inference.py`) (also used for Report §3 Sözde Kod)

```
function send_message(user, session_id, req):
    t0 = monotonic()
    session = SELECT * FROM chat_sessions WHERE id=session_id AND user_id=user.id   → 404 if none
    history = SELECT role, content FROM messages WHERE session_id=… ORDER BY id DESC LIMIT CONTEXT_MAX_MESSAGES
    history = reverse(history); trim oldest until total chars ≤ CONTEXT_MAX_CHARS
    prompt  = [{"role":"system","content":SYSTEM_PROMPT}] + history + [{"role":"user","content":req.content}]
    try:
        resp = POST http://model-lb/{session.model_key}/v1/chat/completions
               {messages: prompt, max_tokens, temperature, seed, cache_prompt: true}   timeout=WORKER_TIMEOUT_S
        worker_addr = resp.headers["X-Upstream-Addr"]
        text  = resp.choices[0].message.content.strip()
        usage = resp.usage ; tim = resp.timings (may be absent → nulls)
    except Timeout:   log(status="timeout", http=504); raise 504
    except HTTPError: log(status="error",  http=502); raise 502
    BEGIN TX
        INSERT user message; INSERT assistant message (model_key, token_count=usage.completion_tokens)
        UPDATE chat_sessions SET updated_at=now(), title=first 40 chars of req.content IF title='New chat'
        INSERT inference_logs(status="ok", gateway_latency_ms=(monotonic()-t0)*1000, …)
    COMMIT
    return {user_message, assistant_message, telemetry}
```

The user message is saved **only on success**. That keeps history consistent, and failures are still logged in `inference_logs`.

### 4.3 Worker (internal, through `model-lb`; provided by llama.cpp server)

| Method & Path (as seen by gateway) | Purpose |
|---|---|
| `GET http://model-lb/{key}/health` | `200 {"status":"ok"}` when ready · `503` while loading |
| `POST http://model-lb/{key}/v1/chat/completions` | OpenAI-compatible. Request: `{"messages":[...],"max_tokens":256,"temperature":0.7,"seed":42,"cache_prompt":true}`. Response: `{"choices":[{"message":{"role":"assistant","content":"..."}}],"usage":{"prompt_tokens":..,"completion_tokens":..},"timings":{"prompt_ms":..,"predicted_ms":..,"predicted_per_second":..}}` plus header `X-Upstream-Addr` (added by model-lb) |

### 4.4 Gateway env (`.env.example`)

```
HTTP_PORT=80
POSTGRES_DB=infergate
POSTGRES_USER=infergate
POSTGRES_PASSWORD=change_me
DATABASE_URL=postgresql://infergate:change_me@postgres:5432/infergate
MODEL_LB_URL=http://model-lb
SMOL135_REPLICAS=2
CONTEXT_MAX_MESSAGES=10
CONTEXT_MAX_CHARS=6000
WORKER_TIMEOUT_S=150
TOKEN_TTL_HOURS=168
SYSTEM_PROMPT=You are a helpful, concise assistant.
```

Security implementation: `hashlib.pbkdf2_hmac("sha256", pw, salt16, 120_000)` (stdlib only, no bcrypt dependency). Tokens are `secrets.token_urlsafe(32)` and only their sha256 is stored. Gateway `Dockerfile`: `python:3.12-slim`, non-root user, `pip install --no-cache-dir -r requirements.txt`, `EXPOSE 8000`.

---

## 5. UI Specification (`frontend/`): clean, modern, no libraries

**Login view:** a centered card with a username and password field, a primary **Sign in** button, and a "Create account" link that switches the same form to register mode. The token goes in `localStorage`.

**App view (3 columns, CSS grid):**

```
┌────────────┬──────────────────────────────┬──────────────┐
│ infergate  │  Session title   [model ▾]   │ Telemetry  ⨯ │
│ + New chat │──────────────────────────────│ Last request │
│ Sessions…  │  chat bubbles (user right,   │  model, worker│
│  • chat 1  │  assistant left, plain text) │  latency ms  │
│  • chat 2  │                              │  tokens, tok/s│
│            │                              │ Models ● ok  │
│ user ▸ out │  [ textarea        ] [Send]  │ 5-min summary │
│ ☾/☀ theme  │                              │  table        │
└────────────┴──────────────────────────────┴──────────────┘
```

**Behavior:**
- **New chat** creates a session with the model currently selected. The model dropdown in the header PATCHes the open session.
- Model status dots come from `GET /api/models`, refreshed every 10 s. Models that aren't `ok` are disabled in the dropdown.
- **Enter** sends and **Shift+Enter** adds a newline. While a request is pending, Send is disabled and a "thinking…" bubble with a CSS-only animation shows. On error, show an inline red bubble with the `detail` text.
- All message text goes in through `textContent`, never `innerHTML` (prevents XSS). Preserve line breaks with `white-space: pre-wrap`.
- The telemetry panel shows `telemetry` from the last response, and polls `/api/telemetry/summary` every 5 s **only while the panel is open**.
- Theme comes from CSS variables (`[data-theme=dark]`) and is saved in `localStorage`. Use the system font stack, an 8 px spacing scale, one accent color, and no icon fonts (Unicode symbols only).
- Below 900 px width, the telemetry panel collapses into a toggle button.
- `app.js` uses a single `api(path, opts)` helper that attaches the bearer token and, on a 401, clears it and shows the login view.

---

## 6. Local Test Checklist (Windows, Docker Desktop)

1. `copy .env.example .env`, then `docker compose version` (must be ≥ 2.24).
2. `docker compose up -d --build`. The first run downloads about 870 MB of models. Run `docker compose ps`: every service should be `healthy` or `running`, and `model-init` should show `exited (0)`.
3. `curl http://localhost/api/health` → `{"status":"ok","db":"ok"}` (if port 80 is busy, set `HTTP_PORT=8080`).
4. In the browser: register `alice`, start chats on each of the 3 models, and confirm multi-turn memory ("My name is Alice" … "What is my name?").
5. **Tenant isolation:** register `bob`, then GET alice's session ID with bob's token → **404**.
6. **Load balancing proof:** send 6 smol135 messages, then check `/api/telemetry/summary` → `workers` shows **2 different addresses**.
7. **Network isolation proof:** `docker compose exec edge wget -qO- -T 3 http://postgres:5432` and `http://model-lb/smol135/health` must **fail** (edge isn't on backend_net). `docker network inspect infergate_backend_net` shows `"Internal": true`.
8. **cgroups proof:** `docker stats --no-stream` shows MEM LIMIT = 512MiB, 1GiB, and so on.
9. **Persistence proof:** `docker compose down`, then `up -d`, and the chats are still there (`pg_data`). Run `docker compose down -v` only when you want a full reset.
10. Smoke-run benchmarks: `pip install -r bench/requirements.txt`, then `python bench/run_experiments.py --quick`.

> Local numbers are only for debugging. **The numbers in Report §5 must come from the GCP VM run.**

---

## 7. Benchmark Plan (Report §5 — real measurements only)

### 7.1 `bench/loadtest.py`
CLI: `--base-url http://localhost --model smol135 --concurrency 4 --requests 40 --max-tokens 128 --out results/X.csv --tag A_r2_c4`
- Setup (not timed): register or log in as `bench_user_{i}` for `i < concurrency`, then pre-create **one fresh session per request**. That keeps the prompt size constant and spreads load across tenants.
- Run: an `asyncio.Semaphore(concurrency)` sends a fixed prompt (`"Explain in three sentences why virtualization improves server utilization."`) with `temperature=0`, `seed=42`, and `max_tokens=128` (deterministic, comparable output). httpx timeout is 180 s.
- Per-request CSV row: `tag,ts_start,user,model,status_code,ok,client_latency_ms,gateway_latency_ms,inference_ms,completion_tokens,tokens_per_sec,worker_addr`.
- Summary row appended to `results/summary.csv`: `tag,model,replicas,concurrency,limits,noisy,n,errors,error_rate,throughput_rps,p50_ms,p95_ms,p99_ms,avg_tok_s,wall_s`.

### 7.2 `bench/stats_logger.py`
Runs in the background while a test runs: every 1 s it calls `docker stats --no-stream --format "{{json .}}"` and writes `ts,tag,container,cpu_pct,mem_used_mib,mem_limit_mib,mem_pct` to `results/stats_<tag>.csv`. It stops on a signal or file flag. `run_experiments.py` starts it with `subprocess.Popen` and terminates it afterwards.

### 7.3 `bench/run_experiments.py`: the experiment matrix
Uses `subprocess` to call `docker compose`, so it works on both Windows and Ubuntu. Before each scenario it waits until `/api/models` reports every model as `ok`, then sends 3 warm-up requests.

| Exp | Variable | Fixed | Matrix | Measures |
|---|---|---|---|---|
| **A: Horizontal scaling** | smol135 replicas 1 vs 2 (`up -d --scale worker-smol135=R` + `restart model-lb`) | limits ON, no noisy | concurrency ∈ {1,2,4,8}, requests = max(16, 4·c) | p50/p95 latency, throughput, error rate, per-replica distribution, CPU/RAM |
| **B: Noisy neighbor** | B0 no noisy · B1 noisy + limits ON · B2 noisy + limits OFF (unconstrained override) | smol135 replicas=1, c=4, 40 requests | 3 scenarios | latency inflation vs B0, CPU steal, noisy container memory (expect OOM-kill/containment in B1) |
| **C: Model comparison** | model ∈ {smol135, smol360, qwen05} | c=1, 10 requests, limits ON | 3 runs | latency, tok/s, RAM footprint per model |

Flags: `--quick` (c ∈ {1,2}, 6 requests, used locally), `--only A|B|C`, `--base-url`. After experiment B the script **restores** the constrained stack (`docker compose --profile noisy stop noisy && docker compose up -d`).

### 7.4 `bench/plot.py`
Reads `results/summary.csv` and `stats_*.csv` and writes PNGs: `A_latency_p95.png` (p95 vs concurrency, one line per replica count), `A_throughput.png`, `A_worker_split.png`, `B_latency.png` (grouped p50/p95 bars for B0/B1/B2), `B_cpu_timeline.png` (CPU% per container over time), `C_models.png` (tok/s and RAM per model).

> Run benchmarks **on the GCP VM itself** (`--base-url http://localhost`). The async load generator mostly waits on the network, so it uses very little CPU. Still, mention this as a limitation in the report.

---

## 8. GCP Deployment Contract (details are handled in the separate cloud conversation)

The VM needs Ubuntu 22.04 or 24.04 on `e2-standard-2`, a 30 GB disk, Docker Engine + the compose plugin (≥ 2.24), and a firewall rule allowing tcp:80. Then: `git clone`/`scp` the project → `cp .env.example .env` (set a strong password) → `docker compose up -d --build` → run §6 steps 3–9 against the VM's IP → `python3 bench/run_experiments.py` → copy `bench/results/` back for the report. **Stop the VM when you're not using it** to save credit.

---

## 9. Build Order for Coding Models (one phase per turn; verify before moving on)

| Phase | Files | Done when |
|---|---|---|
| 1. Infra skeleton | `.env.example`, `.gitattributes`, `.gitignore`, `scripts/download_models.sh`, `db/init.sql`, `nginx/*.conf`, `docker-compose.yml` (gateway/edge commented out) | `docker compose up -d` → workers healthy; `docker compose exec model-lb wget -qO- http://localhost/smol135/health` returns ok |
| 2. Gateway | `gateway/**` + enable gateway in compose | §6 steps 3, 5, 6 work through curl |
| 3. Frontend | `frontend/*` + enable edge | §6 step 4 works in the browser |
| 4. Isolation extras | `noisy/Dockerfile`, `docker-compose.unconstrained.yml` | §6 steps 7–9 pass; `--profile noisy` starts stress-ng |
| 5. Benchmarks | `bench/*` | `run_experiments.py --quick` writes CSVs and `plot.py` writes PNGs |
| 6. Docs | `README.md` | Covers quick start, architecture, and reproducing experiments |

---

## 10. Report Traceability (where each required report section gets its evidence)

| Report section | Source in this project |
|---|---|
| §2 Architecture + Network Topology | §2 mermaid diagram, service table, networks |
| §3 Flowchart / Pseudocode / State / ERD | §4.2 pseudocode; message lifecycle states (`pending → ok \| error \| timeout`); worker states (`loading → ready → busy(slots) → queued`); §3 schema |
| §4 Virtualization types | Container (Docker), Network (`frontend_net` / internal `backend_net` / `egress_net`), Storage (`pg_data`, read-only shared `models_data`), Server/resource (cgroups CPU/RAM limits) |
| §5 Experiments | `bench/results/*.csv` + PNGs from the GCP run (A, B, C) |
