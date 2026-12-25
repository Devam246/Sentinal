# Sentinel

Local security engineering lab. Milestone 4 adds atomic customer transfers. Read [status](DEVELOPMENT_STATUS.md), [Lesson 1](docs/lessons/Lesson1.md), [Lesson 2](docs/lessons/Lesson2.md), [Lesson 3](docs/lessons/Lesson3.md), [Lesson 4](docs/lessons/Lesson4.md) and [engineering rules](AGENTS.md).

## Run the local lab

Use Docker Desktop in Linux container mode with Compose v2 or newer and a Python interpreter for credential generation. Run from this directory. This workspace already has all four generated secret files. On a fresh clone run the first three commands once. Complete the persistence section before trying login.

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

Generated files are plaintext. Limit it to your local account, keep it out of shared folders and avoid printing expanded Compose configuration. Container administrators can inspect environment values. Compose injects the runtime database password and two independent keys from .env.auth into the API. Only offline provisioning and the local smoke client use the synthetic passwords from .env.customers. The database bootstrap runs on an empty volume once. Changing .env alone does not rotate an existing database password. Preserve the original file and volume together. The signing and limiter keys must each be 64 lowercase hexadecimal characters. Do not print or commit these files.

## Development checks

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

Expect Alembic head 0001. Host pytest discovery excludes integration directories. Run the separate PostgreSQL suite below as well. The container runs from src via PYTHONPATH.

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

Only on this isolated lab, after a successful request, exercise a real outage.

```powershell
docker compose stop db
try { curl.exe -i http://127.0.0.1:8000/health } finally { docker compose up -d --wait db }
curl.exe -i http://127.0.0.1:8000/health
docker compose logs api --tail 3
```

Expect a sanitized 503, then 200. Match the response header to the JSON log. A stale pooled connection can cause a transient 503 after a restart. Recheck readiness. Do not publish the database port for troubleshooting.

## Contract

The application reads SENTINEL_DB_PASSWORD (required, 32–128 alphanumeric characters), SENTINEL_DB_HOST (db by default, or localhost or 127.0.0.1), SENTINEL_DB_PORT (5432), SENTINEL_POOL_SIZE (5, range 1–10), SENTINEL_DB_TIMEOUT_SECONDS (3, range 2–10) and SENTINEL_LOG_LEVEL (INFO, WARNING or ERROR). Compose also injects SENTINEL_JWT_KEY and SENTINEL_LIMITER_KEY. POSTGRES_PASSWORD belongs to database bootstrap and never enters the API.

See [report §9](Sentinal_Report.md#9-rest-api-contracts) for the proposed final inventory. Current requests receive a server-generated X-Request-ID. Unknown routes return 404, unsupported methods 405, unavailable DB 503 and unexpected handler failures 500. No public schema, interactive docs, slash redirect or loan endpoints.

## Identity and account reads

Once migration and provisioning finish, use `uv run --locked python scripts/check_identity.py`. The script uses the local synthetic Alice credential in memory and prints only methods and status codes. It consumes one login attempt and leaves a revoked session and audit history. Expected sequence is 200, 200, 200, 404, 204, 401. Avoid running more than five times per minute.

| Method and route | Contract |
|---|---|
| GET /health | Public readiness. It does not check provisioning. |
| POST /api/v1/auth/login | JSON username and password only. Returns access_token, token_type, expires_in and account_id (null for admin). |
| POST /api/v1/auth/logout | One Authorization bearer token, empty body. Revokes only that session and returns 204. |
| GET /api/v1/accounts/{account_id} | Customer owner only. UUID, balance in cents, currency and active/frozen status. |
| GET /api/v1/accounts/{account_id}/transactions | Same ownership check. Descending entries with limit 1–100 (default 25) and optional positive before_id. Use next_before_id until null. |

Only use loopback and synthetic data. Send a single Authorization header with scheme Bearer on protected routes. Access lasts 900 seconds without refresh. Never put credentials or tokens in URLs, screenshots or command history. Missing or invalid authentication returns 401, wrong role 403, missing or unrelated account 404, invalid fields 422 and an exhausted quota 429 with Retry-After. Limit request bodies to 8192 bytes. Offline upgrades verify existing credentials without resetting them and remove login windows older than a day. No automatic credential rotation, rate-window scheduler or loan commands exist.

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
