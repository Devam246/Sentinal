# Sentinel

Local security engineering lab. Milestone 2 adds PostgreSQL persistence while retaining only GET /health. Read [status](DEVELOPMENT_STATUS.md), [Lesson 1](docs/lessons/Lesson1.md), [Lesson 2](docs/lessons/Lesson2.md) and [engineering rules](AGENTS.md).

## Run the local lab

Use Docker Desktop in Linux container mode with Compose v2 or newer and a Python interpreter for credential generation. Run from this directory. On this workspace .env already exists. On a fresh clone run the first command once.

```powershell
python scripts/init_env.py
docker compose config --quiet
docker compose up --build -d --wait
curl.exe -i --retry 5 --retry-connrefused http://127.0.0.1:8000/health
docker compose ps
```

Expect HTTP 200 and {"status":"ok"}. Compose waits for PostgreSQL startup. API process startup may take another moment. Use docker compose stop to stop the lab without dropping data. Use docker compose up -d --wait to restart.

The generated file is plaintext. Limit it to your local account, keep it out of shared folders and avoid printing expanded Compose configuration. Container administrators can inspect environment values. Compose injects only the runtime password into the API. The database bootstrap runs on an empty volume once. Changing .env alone does not rotate an existing database password. Preserve the original file and volume together. No signing key is needed yet.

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

Start the lab above first. Generate .env.db only once on a fresh clone using `python scripts/init_db_env.py`. This workspace already has both secret files. Keep them with their matching volume. Use the following PowerShell commands from the project root.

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

The application reads SENTINEL_DB_PASSWORD (required, 32–128 alphanumeric characters), SENTINEL_DB_HOST (db by default, or localhost or 127.0.0.1), SENTINEL_DB_PORT (5432), SENTINEL_POOL_SIZE (5, range 1–10), SENTINEL_DB_TIMEOUT_SECONDS (3, range 2–10) and SENTINEL_LOG_LEVEL (INFO, WARNING or ERROR). Compose sets only the password. The other values default inside the container. POSTGRES_PASSWORD belongs only to the database container.

See [report §9](Sentinal_Report.md#9-rest-api-contracts) for the proposed final inventory. Current requests receive a server-generated X-Request-ID. Unknown routes return 404, unsupported methods 405, unavailable DB 503 and unexpected handler failures 500. No public schema, interactive docs, slash redirect or business endpoints.
