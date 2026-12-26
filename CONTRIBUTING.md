# Contributing to Sentinel

Use a short branch from main, a focused Conventional Commit such as `feat(loans): enforce pending approval (TXN-06)`, and a reviewable change linked to requirements. Read [engineering rules](AGENTS.md) and the relevant lesson. Keep authorization in services and transactions explicit. Provide a failing behavior test first, then the fix and verified outcome. Update lessons and status when behavior changes. Never add real credentials, production data or test switches to the runtime.

## Local equivalent of the required checks

Use a fresh checkout, Python 3.12, uv 0.14.0 and Docker with Linux Compose v2. In PowerShell from the repository root run each command and stop on a nonzero exit. Generate local files once. Skip only the three generation commands if those four files already exist. Keep database volumes paired with their own secrets. The integration service provisions its own temporary database without starting the demo.

```powershell
uv sync --locked
uv pip check
uv run --locked ruff format --check .
uv run --locked ruff check .
uv run --locked mypy
uv run --locked alembic heads
uv audit --locked --no-dev
New-Item -ItemType Directory -Force reports
uv run --locked pytest -q -W error --junitxml=reports/host.xml
uv run --locked python scripts/init_env.py
uv run --locked python scripts/init_db_env.py
uv run --locked python scripts/init_auth_env.py
$dc = @('--env-file','.env','--env-file','.env.db','-f','compose.yaml','-f','compose.db.yaml','--profile','integration')
docker compose @dc config --quiet
docker compose @dc up --build --force-recreate --abort-on-container-exit --exit-code-from integration --attach integration integration pgtest
docker compose @dc cp integration:/tmp/integration.xml reports/integration.xml
uv run --locked python scripts/evidence.py
Get-Content reports/security.md
```

Do not reuse older XML after an unsuccessful run. Treat raw outputs as private, including reports/local.log and both JUnit files. Only reports/security.md and reports/security.json are intended for sharing. Refresh the [benchmark](docs/benchmark.md) separately for performance claims.

## Release review

- Confirm one Alembic head, forward migration, disposable downgrade and re-upgrade, seeding, restricted permissions, reconciliation and rollback. The integration fixture runs the database checks.
- Require no failures, errors, skips, absent required cases or unreviewed routes. Inspect [test function counts](tests/required.json) and scripts/evidence.py together. When adding tests, review the collection diff and update expectations explicitly. Counts alone cannot validate the quality of assertions.
- Inspect runtime advisory output. A failed lookup is an incomplete check. Resolve advisories and repeat checks. Review locked packages, image digests, third-party action release commits and permissions before updates.
- Review status, evidence and residual risks. Require an observed green hosted run on the release revision before claiming hosted success. No automatic release or deployment exists. Publishing and repository settings require owner authorization.
