# Sentinel development status

Milestone 1 complete locally on 2026-12-25. No later milestone started. Baseline [report](Sentinal_Report.md) and approved revisions in [AGENTS.md](AGENTS.md) apply. [Runbook](README.md) · [Lesson 1](docs/lessons/Lesson1.md)

| Milestone | State | Exit evidence or remaining scope |
|---|---|---|
| 1 Engineering foundation | Complete locally | Factory, environment, isolated lab, readiness, tests, CI definition and reviewed lesson |
| 2 PostgreSQL persistence | Pending | Nine tables, migrations, owner and verification roles, seed, constraints and reconciliation |
| 3 Authentication | Pending | Sessions, JWT, Argon2id, quotas, body limits and audit |
| 4 Account authorization | Pending | Ownership, eligibility, pagination and denials |
| 5 Transfers | Pending | Money, intents, locks, uncertain outcomes and independent reconciliation |
| 6 Loans and administration | Pending | Treasury, approvals, administrative audit and 11 routes |
| 7 Security assurance | Pending | 44 policy cells, fault injection, concurrency, dependency assessment and release gates |
| 8 Release | Pending | Fresh clone, performance, evidence and final lesson review |

## Scope and traceability

- M1 request items 1–4 and 7 implemented in src/sentinel, pyproject.toml, uv.lock, migrations and the foundation workflow. Python 3.12.16, FastAPI 0.168.5, SQLAlchemy 2.0.59, psycopg 3.3.11, Alembic 1.20.1 and pytest 9.2.0.
- Items 5–6 implemented with Compose, Dockerfile, docker/init.sql, exclusion files, .env.example and scripts/init_env.py. Only the API is published at 127.0.0.1:8000.
- Items 8–11 implemented with the api package, persistence/database.py and tests/test_foundation.py. The current allowlist is exactly GET /health. Remaining approved routes in report §9.2 are intentionally absent.
- Items 12–13 and DOC-01 covered by AGENTS.md, this record and Lesson 1. DOC-02 applies continuously.
- Report NFR-08 health behavior demonstrated. Partial evidence for NFR-03/04/07/09/10, AUTHZ-02, ERR-01, DATA-01, AVAIL-01 and TEST-01 only. No full MVP gate claimed.

## Observed local evidence

Windows PowerShell and Docker Desktop Linux engine 29.5.3, Compose 5.1.4, PostgreSQL 16.16. No remote workflow run or commit SHA.

| Command or check | Result |
|---|---|
| git init -b main and git check-ignore | main initialized. .env, .tools and .venv excluded |
| uv sync --locked --offline, uv lock --check --offline and uv pip check | Resolution current, 38 installed packages compatible on Windows |
| ruff check . and ruff format --check . | Passed |
| mypy | Strict check passed for 10 source files |
| pytest -q -W error | 21 passed, zero skips or warnings, final repeated run 7.73 s |
| alembic heads | Exit 0, no revisions as intended |
| Isolated generator check | Two distinct 64-character values, second creation rejected |
| docker compose config --quiet and docker compose up --build -d --wait | Passed, final image built and started |
| docker compose ps and docker compose exec -T api id | Only loopback API mapping, no DB host mapping, UID and GID 10001 |
| PostgreSQL role query and API environment assertion | Runtime lacks superuser, CREATEDB, CREATEROLE and public schema CREATE. Bootstrap password variable absent from API |
| curl.exe live HTTP with docker compose stop db and docker compose up -d --wait db | GET /health 200 → 503 → 200. Matched response header and body IDs on failure and correlated application log in recovery testing |
| Live HTTP route checks | POST /health 405 with Allow GET. /docs, /redoc, /openapi.json, /health/ and /api/v1/transfers returned 404 |

## Limitations

The local .env and persistent DB volume belong together. Docker administrators can inspect environment values. The edge network allows outbound connectivity. No external service is required at application runtime. The health query tests access to a constant, not business schema readiness. Per-phase wait settings do not impose a total HTTP deadline. Compose waits for DB readiness but the API may still be starting. The Alembic environment has no standalone upgrade credentials or revision yet. No dependency vulnerability assessment, hosted CI result, production hardening, performance or financial correctness claim is included. No remaining local M1 blocker.
