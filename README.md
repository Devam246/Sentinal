# Sentinel

**A financial API security lab for studying authorization, retries and concurrent writes.**

When ten clients try to spend the same balance, one successful response is only part of the evidence. Sentinel also checks the committed balance of every account, the direction and amount of both journal entries, the intent record and the attributable audit event.

The project uses Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL 16, Alembic and pytest. It runs locally with synthetic identities and simulated USD. There is no real lending, settlement, repayment, scoring or public deployment.

## Verified locally

| Evidence | Observed result |
|---|---|
| [Regression suite](docs/verification.md) | 93 host and 163 PostgreSQL cases passed with zero failures, skips or errors |
| [Authorization policy](tests/contract.py) | 11 registered method/path pairs, 44/44 identity cells, 29 excluded-path checks |
| [Control sensitivity](tests/test_sensitivity.py) | 3/3 direct guard changes detected in isolated host tests |
| [Benchmark](docs/benchmark.md) | 120 verified ten-client trials, 1,200 HTTP requests and zero reconciliation discrepancies |
| [Review](docs/review.md) | Conditional pass for the scoped project. Hosted CI remains unobserved |

The benchmark includes 360 expected business conflicts and 200 controlled rollback errors. Its requests are separate from the 256 regression cases. These are local observations with disposable PostgreSQL. No certification or production performance claim is made.

## Explore the project

- [Architecture, sequences and decisions](docs/architecture.md) and [database ER diagram](docs/database.md)
- [API contract and examples](docs/api.md) and [security assessment](docs/security.md)
- [Reproduce the release checks](CONTRIBUTING.md), [machine-readable results](docs/verification.json) and [workflow](.github/workflows/foundation.yml)
- [Contributions, resume bullets and 20 interview questions](docs/portfolio.md)
- [Milestone history and lessons](DEVELOPMENT_STATUS.md), [engineering standards](AGENTS.md) and [original proposal](Sentinal_Report.md)

To run only the test suite, start with [the verification procedure](CONTRIBUTING.md#local-equivalent-of-the-required-checks). To explore the persistent demo, follow the steps below, including database initialization before login.

## Run the local lab

Use Docker Desktop in Linux container mode with Compose v2 or newer and a Python interpreter for credential generation. Run from this directory. On a fresh clone run the first three commands once. Complete the persistence section before trying login.

```powershell
python scripts/init_env.py
python scripts/init_db_env.py
python scripts/init_auth_env.py
docker compose config --quiet
docker compose up --build -d --wait
curl.exe -i --retry 5 --retry-all-errors http://127.0.0.1:8000/health
docker compose ps
```

Expect HTTP 200 and {"status":"ok"}. Compose waits for PostgreSQL startup. API process startup may take another moment. Use docker compose stop to stop the lab without dropping data. Use docker compose up -d --wait to restart.

Generated files are plaintext. Restrict access to your local account, keep these files out of shared folders and avoid printing expanded Compose configuration. Container administrators can inspect environment values. Compose injects the runtime database password and two independent keys from .env.auth into the API. Only offline provisioning and the local smoke client use the synthetic passwords from .env.customers. The database bootstrap runs on an empty volume once. Changing .env alone does not rotate an existing database password. Preserve the original file and volume together. The signing and limiter keys must each be 64 lowercase hexadecimal characters. Do not print or commit these files.

## Development checks

For the complete local release gate, including JUnit, OSV and artifact checks, follow [CONTRIBUTING.md](CONTRIBUTING.md).

Use uv 0.14.0 on PATH. For the project-local Windows installation in this workspace, first run the following in PowerShell.

```powershell
$env:PATH="$PWD\.tools\bin;$env:PATH"
$env:UV_PYTHON_INSTALL_DIR="$PWD\.tools\python"
$env:UV_CACHE_DIR="$PWD\.tools\cache"
```

For a fresh clone with uv installed globally skip the block above. Python 3.12 is selected by .python-version.

```powershell
uv sync --locked
uv pip check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy
uv run --locked pytest -q
uv run --locked alembic heads
```

Expect Alembic head 0002. Host pytest discovery excludes integration directories. Run the separate PostgreSQL suite below as well. The container runs from src via PYTHONPATH.

## Initialize persistence and run PostgreSQL tests

Start the lab above first. Preserve the generated files with the volume. Use the following PowerShell commands from the project root.

```powershell
$dc = @('--env-file','.env','--env-file','.env.db','-f','compose.yaml','-f','compose.db.yaml')
docker compose @dc --profile persistence build migrate
docker compose @dc --profile persistence run --rm --no-deps bootstrap
docker compose @dc --profile persistence run --rm --no-deps migrate
docker compose @dc --profile integration up --build --force-recreate --abort-on-container-exit --exit-code-from integration --attach integration integration pgtest
```

Stop on any failed command. Bootstrap creates missing roles without changing existing passwords. Migrate upgrades, seeds and reconciles the persistent demo. The final command recreates only the isolated test services, uses tmpfs and exits with pytest's result. No host database port or SQLite fallback. See [database architecture and ER diagram](docs/database.md).

## Live recovery check

Optional on the isolated demo after a successful request. This deliberately interrupts database access.

```powershell
docker compose stop db
try { curl.exe -i http://127.0.0.1:8000/health } finally { docker compose up -d --wait db }
curl.exe -i http://127.0.0.1:8000/health
docker compose logs api --tail 3
```

Expect a sanitized 503, then 200. Match the response header to the JSON log. A stale pooled connection can cause a transient 503 after a restart. Recheck readiness. Do not publish the database port for troubleshooting.

## Contract

The application reads SENTINEL_DB_PASSWORD (required, 32–128 alphanumeric characters), SENTINEL_DB_HOST (db by default, or localhost or 127.0.0.1), SENTINEL_DB_PORT (5432), SENTINEL_POOL_SIZE (5, range 1–10), SENTINEL_DB_TIMEOUT_SECONDS (3, range 2–10) and SENTINEL_LOG_LEVEL (INFO, WARNING or ERROR). Compose also injects SENTINEL_JWT_KEY and SENTINEL_LIMITER_KEY. POSTGRES_PASSWORD belongs to database bootstrap and never enters the API.

See the [implemented API](docs/api.md) for the 11 routes. Responses carry a server-generated X-Request-ID. An unmatched path normally returns 404 and an unsupported method 405. Input checks can run before routing. The runtime disables interactive docs, public schema and slash redirects.

## Identity and account reads

Once migration and provisioning finish, use `uv run --locked python scripts/check_identity.py`. The script uses the local synthetic Alice credential in memory and prints only methods and status codes. It consumes one login attempt and leaves a revoked session and audit history. Expected sequence is 200, 200, 200, 404, 204, 401. Avoid running more than five times per minute.

| Method and route | Contract |
|---|---|
| GET /health | Public readiness. It does not check provisioning. |
| POST /api/v1/auth/login | JSON username and password only. Returns access_token, token_type, expires_in and account_id (null for admin). |
| POST /api/v1/auth/logout | One Authorization bearer token, empty body. Revokes only that session and returns 204. |
| GET /api/v1/accounts/{account_id} | Customer owner only. UUID, balance in cents, currency and active/frozen status. |
| GET /api/v1/accounts/{account_id}/transactions | Same ownership check. Descending entries with limit 1–100 (default 25) and optional positive before_id. Use next_before_id until null. |

Only use loopback and synthetic data. Send a single Authorization header with scheme Bearer on protected routes. Access lasts 900 seconds without refresh. Never put credentials or tokens in URLs, screenshots or command history. Missing or invalid authentication returns 401, wrong role 403, missing or unrelated account 404, invalid fields 422 and an exhausted quota 429 with Retry-After. Limit request bodies to 8192 bytes. Offline upgrades verify existing credentials without resetting them and remove login windows older than a day. No automatic credential rotation or rate-window scheduler exists.

## Customer transfers

POST `/api/v1/transfers` takes one authenticated customer bearer header, JSON content type and exactly one `Idempotency-Key` of 16–128 ASCII letters, digits, underscores or hyphens. Generate an independent random value such as secrets.token_hex(16) once per intended payment. Keep it with the original request until the outcome is resolved. Never send a source account or role.

```json
{
  "recipient_account_id": "00000000-0000-0000-0000-00000000000c",
  "amount": "10.00",
  "currency": "USD"
}
```

This example targets the seeded Bob account. A successful request changes persistent demo balances. Run the [disposable integration suite](#initialize-persistence-and-run-postgresql-tests) to exercise transfers without changing the demo. The suite starts Uvicorn inside the test container, issues real loopback HTTP requests and inspects PostgreSQL independently.

- Accepted amounts are positive decimal strings up to 1,000,000.00 with at most two fractional digits and no redundant leading zeros. A JSON number is rejected.
- A 201 receipt contains movement_id, amount_cents, currency and status posted. Same customer, key and canonical terms replay the original 201 with Idempotency-Replayed set to true. A different customer has an independent scope. Keys persist for the lab lifetime.
- 400 covers malformed or missing intent headers, 401 invalid sessions, 403 non-customers, 404 unavailable recipients, 409 business conflicts and 422 invalid fields or self-transfers. A frozen sender gets 409. Unknown, treasury, inactive and frozen recipients share 404.
- On a timeout, lost response or 503 OUTCOME_UNKNOWN, retry with the same key and terms. A new key authorizes a separate payment. A reported 409 INTENT_CONFLICT means the key is already bound to different terms. A confirmed rollback leaves no reservation.

See [Lesson 4](docs/lessons/Lesson4.md) for lock ordering, error recovery, test evidence and limitations.

## Synthetic loans

Apply migrations before starting the updated API. All five routes below require a live session. These commands change the local lab only. Use the disposable integration profile above for repeatable tests.

| Method and path | Caller and contract |
|---|---|
| POST /api/v1/loans | Customer with active account. Same key and money rules as transfers, separate operation scope. Send only `{"amount":"25.00","currency":"USD"}`. Returns 201 with loan_id, amount_cents, currency and pending status. No funds move. |
| GET /api/v1/loans/{loan_id} | Customer owner. Current status, amount and timestamps. Foreign and missing IDs both return 404. |
| GET /api/v1/admin/loans | Administrator. Defaults to pending. Filter by status pending or approved. Use `?loan_id=<uuid>` alone to find either state and its nullable movement_id. Newest requested_at first, then descending UUID. |
| POST /api/v1/admin/loans/{loan_id}/approve | Administrator. Empty body and no query parameters. Returns 200 with loan_id, approved status and movement_id. A repeat yields 409 LOAN_NOT_PENDING. Insufficient funds, ineligible accounts and balance overflow also yield 409. |
| GET /api/v1/admin/audit | Administrator. Sanitized events by descending numeric ID. |

Both administrator lists accept limit 1-100 (default 25). Pass next_before_id back as before_id until null. Queue cursors use loan UUIDs. Audit cursors use positive integers.

Replay creation with the original key and terms after a lost response. A replay preserves the original pending receipt even after approval. A different amount on that key yields 409. After an uncertain approval, inspect the exact loan and its movement before deciding whether to retry the same loan ID. A pending read can race a still-running transaction. Never create another loan to recover an approval.
