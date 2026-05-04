# Loan Eligibility Testing System

A production-grade FastAPI service with a complete multi-tier test suite.
**Everything — app, tests, and load tests — runs inside Docker Compose.**

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────┐
│                  Loan Eligibility System                         │
│                                                                  │
│  ┌──────────┐   POST /process          ┌───────────────────┐     │
│  │  Client  │ ────────────────────────▶│   FastAPI App     │     │
│  │(test/    │   POST /eligibility      │   (port 8000)     │     │
│  │ Locust)  │ ◀────────────────────────│                   │     │
│  └──────────┘   GET  /eligibility/{u}  └──────┬─────┬──────┘     │
│                 GET  /health                  │     │            │
│                                        writes │     │ reads      │
│                                  ┌────────────┘     └──────────┐ │
│                                  ▼                             ▼ │
│                       ┌─────────────────┐       ┌───────────────┐│
│                       │   PostgreSQL    │       │     Redis     ││
│                       │  (port 5432)    │       │  (port 6379)  ││
│                       └─────────────────┘       └───────────────┘│
└──────────────────────────────────────────────────────────────────┘

Docker Compose services
────────────────────────────────────────
postgres       always-on
redis          always-on
app            always-on  (depends on postgres + redis healthy)
test           profile: test   (runs pytest; depends on app healthy)
locust         profile: perf   (Locust web UI; depends on app healthy)
locust-ci      profile: perf-ci (headless Locust for CI)
```

---

## Quick Start

### 1 — Copy the env file and start the base stack

```bash
cp .env.example .env
docker compose up -d --build
```

The stack is ready when:
```bash
docker compose ps
# app shows "healthy"
```

Or poll it directly:
```bash
curl http://localhost:8000/health
# {"status":"ok","postgres":"ok","redis":"ok"}
```

---

### 2 — Run the test suite

All test commands go through the `test` service.
The first call builds the image if needed and waits for `app` to be healthy.

```bash
# Run the full suite (all categories except Locust)
docker compose run --rm test

# Unit tests only — no running stack needed for the logic tests themselves,
# but the service is started anyway because test depends_on app.
# Use --no-cov for fastest feedback:
docker compose run --rm test pytest tests/unit/ -v --no-cov

# Integration tests
docker compose run --rm test pytest tests/integration/ -v

# E2E scenarios
docker compose run --rm test pytest tests/e2e/ -v

# Auth tests
docker compose run --rm test pytest tests/auth/ -v

# Contract (JSON Schema) tests
docker compose run --rm test pytest tests/contract/ -v

# Chaos / resilience tests (uses ASGI mocking — still starts app for live tests)
docker compose run --rm test pytest tests/chaos/ -v

# Concurrency / scalability tests
docker compose run --rm test pytest tests/scalability/ -v

# Run by marker
docker compose run --rm test pytest tests/ -m integration
docker compose run --rm test pytest tests/ -m "e2e or contract"
docker compose run --rm test pytest tests/ -m "not (scalability or performance)"

# Stop on first failure
docker compose run --rm test pytest tests/ -x

# Quiet output
docker compose run --rm test pytest tests/ -m "not performance" -q --no-cov
```

HTML reports are written to `./reports/` on the host (bind-mounted from the container).

---

### 3 — Run Locust performance tests

**Interactive web UI** (configure users/RPS in the browser at http://localhost:8089):

```bash
docker compose --profile perf up -d locust
# open http://localhost:8089
# configure: host already set to http://app:8000

# Stop when done
docker compose --profile perf down
```

**Headless / CI mode** (50 users, 5/s spawn, 60 s run, HTML report saved):

```bash
docker compose --profile perf-ci run --rm locust-ci
# report saved to ./reports/locust_report.html
```

**Spike test:**

```bash
docker compose --profile perf run --rm locust \
  locust -f locust/scenarios/spike_test.py --host http://app:8000 --headless \
  --users 100 --spawn-rate 10 --run-time 60s
```

**Soak test (5 min):**

```bash
docker compose --profile perf run --rm locust \
  locust -f locust/scenarios/soak_test.py --host http://app:8000 --headless \
  --users 20 --spawn-rate 2 --run-time 300s
```

---

### 4 — Tear down

```bash
docker compose down -v    # stops everything and removes the postgres volume
```

---

## Test category descriptions

| Category | Path | Stack needed | Description |
|---|---|---|---|
| `unit` | `tests/unit/` | No* | Pure eligibility logic + Pydantic validation. Runs in milliseconds. |
| `integration` | `tests/integration/` | Yes | Real HTTP against the live service; asserts DB state via asyncpg. |
| `e2e` | `tests/e2e/` | Yes | Four named lifecycle scenarios: eligible → cache → re-evaluation. |
| `auth` | `tests/auth/` | Yes | Missing / wrong / tampered / injected keys; HTTP header case-sensitivity. |
| `contract` | `tests/contract/` | Yes | jsonschema for every response shape + eligible/failed_reasons invariants. |
| `mocks` | `tests/mocks/` | No* | FakeUpstreamClient + respx mocking + pytest-mock for DB faults. |
| `chaos` | `tests/chaos/` | Partial | ASGI transport + monkeypatching: Redis timeout, Postgres down, malformed body. |
| `scalability` | `tests/scalability/` | Yes | 50–200 concurrent asyncio.gather; p95 < 1 s; Redis one-write assertion. |
| `performance` | `locust/` | Yes | Locust HttpUser with task weights; spike & soak shapes. |

\* The test container still starts the full stack because `test` has `depends_on: app`. Pure-Python tests just ignore the network.

---

## Eligibility rules

A loan is **ELIGIBLE** only when **all** conditions hold:

| Rule | Threshold |
|---|---|
| CIBIL score | ≥ 700 |
| Annual income | ≥ ₹3,00,000 |
| LTV ratio | `loan_amount / annual_income ≤ 0.4` |
| FOIR | `existing_emis / (annual_income / 12) ≤ 0.5` |
| Age | 21 – 60 (inclusive) |
| Employment | `SALARIED` or `SELF_EMPLOYED` |

---

## API reference

| Method | Path | Auth | Description |
|---|---|---|---|
| `POST` | `/process` | X-API-Key | Submit a loan application (201 / 409 / 401 / 422) |
| `POST` | `/eligibility` | X-API-Key | Evaluate latest application; result cached in Redis (200 / 404) |
| `GET` | `/eligibility/{username}` | X-API-Key | Return cached or freshly computed result with `source` field |
| `GET` | `/health` | — | Liveness + postgres + redis health |

---

## Environment variables

| Variable | Default in `.env` | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://postgres:postgres@postgres:5432/loandb` | SQLAlchemy async DSN (app service) |
| `REDIS_URL` | `redis://redis:6379` | Redis DSN (app service) |
| `API_KEY` | `dev-api-key-change-in-prod` | Static API key |
| `DEBUG` | `false` | Enable SQLAlchemy echo |
| `REDIS_TTL` | `300` | Eligibility cache TTL in seconds |

The `test` service injects its own connection strings directly in `docker-compose.yml`
(`BASE_URL`, `TEST_DATABASE_URL`, `TEST_REDIS_URL`) — no `.env` edits needed for tests.

---

## Locust report interpretation

After a Locust run, open `reports/locust_report.html`:

- **RPS** — Target > 50 sustained under 50 users
- **p95 response time** — Target < 500 ms for all endpoints
- **Failure %** — Target < 1 % (4xx are only counted as failures when `resp.failure()` is explicitly called)
- **Charts tab** — In the soak test, watch for steadily rising p99 (memory / connection leak signal)
