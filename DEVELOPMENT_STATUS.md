# Sentinel development status

Milestones 1 and 2 complete locally on 2026-12-25. Milestone 3 has not started. Baseline [report](Sentinal_Report.md) and approved revisions in [AGENTS.md](AGENTS.md) apply. [Runbook](README.md) · [Lesson 1](docs/lessons/Lesson1.md)

| Milestone | State | Exit evidence or remaining scope |
|---|---|---|
| 1 Engineering foundation | Complete locally | Factory, environment, isolated lab, readiness, tests, CI definition and reviewed lesson |
| 2 PostgreSQL persistence | Complete locally | [Schema and ER diagram](docs/database.md), [Lesson 2](docs/lessons/Lesson2.md), revision 0001 and 43 passing PostgreSQL cases |
| 3 Authentication | Pending | Sessions, JWT, Argon2id, quotas, body limits and audit |
| 4 Account authorization | Pending | Ownership, eligibility, pagination and denials |
| 5 Transfers | Pending | Money, intents, locks, uncertain outcomes and independent reconciliation |
| 6 Loans and administration | Pending | Treasury, approvals, administrative audit and 11 routes |
| 7 Security assurance | Pending | 44 policy cells, fault injection, concurrency, dependency assessment and release gates |
| 8 Release | Pending | Fresh clone, performance, evidence and final lesson review |

## M1 scope and traceability

- M1 request items 1–4 and 7 implemented in src/sentinel, pyproject.toml, uv.lock, migrations and the foundation workflow. Python 3.12.16, FastAPI 0.168.5, SQLAlchemy 2.0.59, psycopg 3.3.11, Alembic 1.20.1 and pytest 9.2.0.
- Items 5–6 implemented with Compose, Dockerfile, docker/init.sql, exclusion files, .env.example and scripts/init_env.py. Only the API is published at 127.0.0.1:8000.
- Items 8–11 implemented with the api package, persistence/database.py and tests/test_foundation.py. The current allowlist is exactly GET /health. Remaining approved routes in report §9.2 are intentionally absent.
- Items 12–13 and DOC-01 covered by AGENTS.md, this record and Lesson 1. DOC-02 applies continuously.
- Report NFR-08 health behavior demonstrated. Partial evidence for NFR-03/04/07/09/10, AUTHZ-02, ERR-01, DATA-01, AVAIL-01 and TEST-01 only. No full MVP gate claimed.

## M1 historical local evidence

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

## M1 limitations at that milestone

The local .env and persistent DB volume belong together. Docker administrators can inspect environment values. The edge network allows outbound connectivity. No external service is required at application runtime. The health query tests access to a constant, not business schema readiness. Per-phase wait settings do not impose a total HTTP deadline. Compose waits for DB readiness but the API may still be starting. The Alembic environment has no standalone upgrade credentials or revision yet. No dependency vulnerability assessment, hosted CI result, production hardening, performance or financial correctness claim is included. No remaining local M1 blocker.

## M2 verification · PostgreSQL 16.16

Branch feat/financial-schema. Follow [the runbook](README.md#initialize-persistence-and-run-postgresql-tests) for separate host and container commands. All results below are local. The original report remains unchanged.

| Check | Observed result |
|---|---|
| Alembic heads and demo query | 0001. Nine business tables plus alembic_version owned by sentinel_migrator |
| Compose bootstrap and two forward runs | Both seed and read-only reconciliation passes. Two customer accounts totaling 15,000 cents and one treasury holding 100,000,000 cents |
| Isolated tmpfs PostgreSQL integration run | 43 passed in 2.24 s, no skips, warnings treated as errors. Includes empty → head → base → head, metadata comparison, seed repeat and drift, constraint failures, positive posting fixtures, transaction visibility, commit, rollback and grants |
| Host pytest -q -W error | 21 passed in 9.04 s. Host discovery excludes integration directories. CI now invokes both suites |
| Ruff lint and format, mypy, git diff --check | Passed. Mypy covered 14 source files |
| Runtime identity | Runtime, migrator and verifier lack superuser, role creation and database creation. API lacks admin, test, verifier and migration secrets |
| Rebuilt API | An immediate startup probe got an empty reply. After Uvicorn startup GET /health returned 200. Only loopback API published |

FR-01, DATA-02/03 and DOC-01/02 covered for M2. TXN-04, TXN-09, AUTH-02, AUDIT-01 and TXN-05/06 have persistence evidence only. The initial failed FK fixture also violated the 15-minute lifetime. Corrected the input and tested expiry separately. No SQLite substitution or demo downgrade.

Known limits include database-owner override, history-dependent deferred balance checks, local plaintext secret files, disabled credential markers pending M3, no HTTP financial commands or concurrent workload validation, and no observed hosted CI. Approval policy, canonical request fingerprinting and success-audit coupling still require application code. No outstanding local M2 blocker.
