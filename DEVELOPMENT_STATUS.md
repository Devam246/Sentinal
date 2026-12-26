# Sentinel development status

Milestones 1-9 complete locally. User numbering supersedes the original roadmap. Historical entries describe their respective snapshots. Baseline [report](Sentinal_Report.md) and approved revisions in [AGENTS.md](AGENTS.md) apply. [Runbook](README.md) · [Lesson 1](docs/lessons/Lesson1.md)

| Milestone | State | Exit evidence or remaining scope |
|---|---|---|
| 1 Engineering foundation | Complete locally | Factory, environment, isolated lab, readiness, tests, CI definition and reviewed lesson |
| 2 PostgreSQL persistence | Complete locally | [Schema and ER diagram](docs/database.md), [Lesson 2](docs/lessons/Lesson2.md), revision 0001 and 43 passing PostgreSQL cases |
| 3 Authentication, authorization and accounts | Complete locally | [Lesson 3](docs/lessons/Lesson3.md), five routes, 20 access cases and evidence below |
| 4 Concurrency-safe transfer engine | Complete locally | [Lesson 4](docs/lessons/Lesson4.md), atomic posting, recovery and 80 contention rounds |
| 5 Loan management | Complete locally | [Lesson 5](docs/lessons/Lesson5.md), revision 0002, 11 routes |
| 6 Security hardening | Complete locally | Threat review and targeted fixes |
| 7 Verification | Complete locally | Matrix, sensitivity and reports |
| 8 Evaluation | Complete locally | Measured workload |
| 9 CI | Complete locally | Release gates |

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

## M3 verification · Authentication, authorization and account reads

Branch feat/auth-sessions. [Security reasoning, tests and limitations](docs/lessons/Lesson3.md) · [Live demo](README.md#identity-and-account-reads). No new schema revision was needed. M3 includes owner reads under the user's expanded scope.

| Evidence | Local outcome |
|---|---|
| pytest -q -W error | 39 passed in 8.94 s. Includes M1 regressions, configuration, input bounds, Argon2id and token tests |
| Compose isolated pgtest and integration | 55 passed in 8.84 s on real PostgreSQL 16. Includes 43 persistence regressions and 12 access cases. Four parameterized matrix cases exercise 20 cells within these totals |
| Ruff, format, mypy, lock and package verification | Passed. 25 typed files and 43 compatible installed host packages |
| API and database | Five registered routes. No public schema. Migrate ran twice. Three distinct Argon2id hashes confirmed. No privileged or demo-password variables in API |
| Live loopback smoke | Login 200, owner account 200, owner history 200, other account 404, logout 204, post-logout read 401. One revoked session, four audit events, zero movements. Health 200 after initial startup retries |
| Safe output | Generated secret values and JWT pattern absent from inspected API logs. Tests assert exact denial bodies, safe exception outputs and projected journal fields |
| Quotas | Committed failed attempts, client/global limits, 5 of 10 concurrent identity attempts admitted in fixed-window test. 429 carries Retry-After |
| Local hashing observation | 92.78 ms median across ten sequential Windows host verifications, 19 MiB, two iterations and parallelism one. No production sizing claim |

AUTH-01, AUTH-02, AUTH-03, AUTH-04 and AUTHZ-01 covered for current surfaces. AUTHZ-02 20/20 currently applicable cells, 20/44 eventual coverage. AUTHZ-03 covers inactive users and frozen reads. DATA-01, AUDIT-01, AVAIL-01 and ERR-01 verified for selected identity paths only. DOC-01/02 reviewed. No skipped tests or local blockers. Hosted CI unverified. No money-moving endpoints or account mutations. Rate cleanup is offline, quota windows allow boundary bursts, and logout does not cancel requests already admitted.

## M4 verification · Concurrency-safe customer transfers

Local branch feat/atomic-transfers from b0018fd. Report §§6.4, 8 and 9.3, with the approved destination limit, uniform recipient concealment and uncertain-outcome policy. [Runbook](README.md#customer-transfers) · [Lesson 4](docs/lessons/Lesson4.md) · [Tests](tests/integration/test_transfers.py)

| Check | Final local observation |
|---|---|
| Host pytest -q -W error | 64 passed in 8.58 s including 25 amount parser cases |
| Disposable PostgreSQL 16 integration | 98 passed in 42.40 s including 43 transfer tests and 55 regression tests. No skips or errors |
| Ruff, format, strict mypy, uv lock --check --offline, uv pip check, git diff --check | Passed. 28 typed files. Alembic revision 0001 unchanged |
| Policy coverage | Six registered routes. Anonymous 401, admin 403, Alice and Bob 201 on eligible transfers. 24 applicable identity cells across all six routes |
| Failure handling | Six database-trigger failures including deferred commit rejection, real lock timeout, injected deadlock and serialization SQLSTATEs, two simulated commit acknowledgement failures. Each verified from separate connections |
| Demo smoke | Rebuilt API. Readiness 200 after startup retries, anonymous POST 401, persistent movements 0. Successful financial tests ran only on isolated pgtest |

One loopback Uvicorn process, runtime pool 5 with zero overflow, Read Committed, one-second lock timeout and three-second statement timeout. Every race held one account in a separate PostgreSQL transaction until at least two runtime backends were observed waiting on locks. Each round reset only sentinel_test, then checked all balances, journal pairing, scoped results and attributable success audits on committed state.

| Scenario | Rounds × clients | Required outcome observed per round |
|---|---|---|
| Full balance, distinct keys | 20 × 10 | 1 posted, 9 insufficient funds |
| Identical intent | 20 × 10 | 1 posting, 9 replays, one movement ID |
| Opposite directions | 20 × 10 | 10 distinct postings, starting balances restored |
| Destination near maximum | 20 × 10 | 1 posting, 9 balance-limit conflicts |

80 qualifying rounds, 800 requests and zero observed invariant violations. A separate two-request same-key/different-terms race produced one 201 and one 409. Request counts are included in pytest cases. These are correctness observations under controlled contention, not throughput benchmarks or a general proof of deadlock freedom.

TXN-01–05 and TXN-07–10 covered for transfers only, plus the transfer-specific AUTHZ, AUDIT, ERR and rollback checks. TXN-06 and loan-specific requirements remain pending. DOC-01/02 reviewed. No new dependency, migration, public debug route or distributed coordinator. Hosted CI not observed. Crash durability, concurrent administrative identity changes and live network partition behavior remain unverified. No outstanding local M4 blocker.

## M5 Loan management

TXN-01 through TXN-06, AUTHZ-01, AUDIT-01 and ERR-01 applied to the five additional routes. [Contract](README.md#synthetic-loans) and [reviewed lesson](docs/lessons/Lesson5.md). One shared posting protocol. Loan lock precedes ordered account locks. Revision 0002 guards initial state. Chronological queue with ID tie-break and exact-ID recovery replaces the original UUID-only ordering. No new dependencies or real lending.

Local locked sync and compatibility passed, Ruff clean, formatting 57 files, mypy 33 files, Alembic head 0002, host pytest 64 passed. Full disposable PostgreSQL run with warnings as errors passed 119/119 in 56.48s. Checked 20 rounds each of ten competing requests (one new and nine replays) and approvals (one 200 and nine 409), alongside the 80 transfer rounds. Also verified distinct loans sharing scarce treasury, SQL transition rejection, eligibility, authorization, rollback at deferred audit, reconciliation and simulated lost acknowledgements. No timing benchmark inferred. No remote CI or actual network fault observed. No local M5 blocker.

## M6 · [Reviewed lesson](docs/lessons/Lesson6.md)

[Security review](docs/security.md) covers input ambiguity H1/H2 and residual risks. Four red tests before the change. Locked sync, pip check, Ruff, mypy and Alembic head passed. Host 68/68 and isolated PostgreSQL 119/119 in 53.58s. Runtime uv audit --locked --no-dev queried OSV after sandbox DNS failure and found no known issues across 26 packages. No ASVS certification or external application testing.

## M7 · [Reviewed lesson](docs/lessons/Lesson7.md)

[JUnit summary](docs/verification.md) and [JSON](docs/verification.json). 93 host + 163 integration passed, 0 failures, skips or errors. Contract inventory 11 routes, 44/44 authorization cells, 29 absent paths and 3/3 direct guard changes detected. Independent negative report checks rejected one missing matrix case and one skipped sensitivity check. Ruff and mypy clean. Counts are overlapping subsets. No service with weakened controls.

## M8 · [Reviewed lesson](docs/lessons/Lesson8.md)

[Benchmark](docs/benchmark.md) and [observations](docs/benchmark.json) cover NFR-02/06. 120/120 verified trials, 1200 calls, peak five runtime leases every round. 640 successes, 360 expected conflicts and 200 controlled rollback errors, no unexpected responses or observed transient SQLSTATEs. Pytest benchmark 1 passed in 35.78s. Ruff and mypy passed. Local tmpfs and loopback measurements only.

## M9 · [Reviewed lesson](docs/lessons/Lesson9.md)

[Workflow](.github/workflows/foundation.yml) and [release procedure](CONTRIBUTING.md) implement locked quality, PostgreSQL, security and sanitized report gates. Checked official release tags for checkout v7.0.1, setup-uv v10.4.2 and upload-artifact v7.0.2. GitHub API reported verified commits. Clean file export of the working candidate (not a remote clone), new virtual environment and credentials, existing uv download cache, separate Compose project. Locked install 43 packages, pip check, Ruff, mypy 35 files, head 0002, host pytest 93/93 (10.78s), Docker PostgreSQL 163/163 (65.77s), no skips, failures or errors. Runtime OSV audit returned no known issues in 26 packages. Aggregate JSON matched M7 byte-for-byte locally. The gate now checks reviewed multiplicity across 66 test functions. Raw reports stay private. No hosted Actions run, artifact upload, push or settings change observed or attempted.
