# Sentinel engineering agreement

Read Sentinal_Report.md, DEVELOPMENT_STATUS.md and the relevant lesson before changing code. The approved revisions here and explicit user directions supersede the planning report. Work only on the authorized milestone. Stop at its boundary. Preserve unrelated work.

## Scope and architecture

- Local synthetic lab only. Never copy or run the vulnerable upstream service, scan external systems, use real financial data, expose PostgreSQL, enable public docs or add an unapproved route. No registration, AI, dashboard, microservices, public deployment or speculative abstractions.
- One modular FastAPI application, synchronous SQLAlchemy 2 and psycopg 3, PostgreSQL 16, Alembic and pytest. Keep the source package sentinel. Pin compatible versions in uv.lock and pin container digests and action revisions. Review updates deliberately.
- Follow SOLID pragmatically. Routers translate HTTP. Services own use cases. Pure domain rules know neither FastAPI nor SQLAlchemy. Persistence owns bound SQL. Compose real dependencies at the factory. Use small functions and narrow interfaces when needed. No generic repositories, second ORM or IoC framework. Share policy, parsing and error mapping. Keep verification expectations independent of implementation.
- Use snake_case verbs, PascalCase classes, UPPER_SNAKE_CASE constants, *_id, *_at and *_cents. Type public functions, prefer immutable values and timezone-aware UTC datetimes. Avoid Any, mutable defaults and misleading comments.

## Security and integrity

- Generate separate lab secrets. Never commit, echo or log credentials, request bodies, raw headers, database URLs, query inputs or tokens. Validate config at startup. Disable raw access logs. Restrict database roles. Treat CI output and exceptions as leak surfaces.
- Strict request and allowlisted response schemas. Deny by default, validate trusted roles and owner-filter queries. Never convert infrastructure failures into denials. Use safe typed errors and correlation IDs. Add actual 8 KiB receive limits before body operations. Bound DB waits, hashing work and pages.
- Future auth uses Argon2id and 15-minute HS256 JWTs with pinned verification, required claims and live database sessions. Commit login quotas independently and release connections during hashing. Frozen accounts remain readable but cannot participate in money movement. Inactive identities are ineligible.
- Future money uses bounded USD integer cents. Services own one transaction per financial attempt. No hidden commits. Use scoped successful intents, then loan locks where applicable, then stable ascending account locks. Revalidate eligibility, debit funds and check credit bounds. Movement, two offsetting entries, success audit and intent completion commit together. Return success only after confirmed commit. Roll back on error. Retry only known transient aborts with a fresh session, at most two total attempts. Recover uncertain outcomes using the same intent. Denial audit follows rollback. Reconcile independently in read-only Repeatable Read.
- Use reviewed Alembic migrations with a separate owner. Never reset non-disposable data. No changes to secrets, remote services or repository settings outside task scope.

## Change and release discipline

- Short branches from main such as feat/auth-sessions. Conventional Commits with scope and requirement references. Never push or publish without authorization.
- Write failing behavior tests for new controls. Verify legitimate and denied cases, safe errors and committed state. Use real PostgreSQL for database guarantees. Run README checks and relevant live tests. No required skips or errors. Final targets are 11 method/path pairs, 44 policy cells, six concurrent scenarios × 20 qualifying rounds × 10 requests and three isolated control-sensitivity checks. Never ship a weakened runtime.
- Review migrations, lock order, privileges, redaction, exception boundaries, dependency changes and evidence. Update DEVELOPMENT_STATUS.md and affected architecture decisions. Distinguish proposals from measured evidence. Never claim CI, security guarantees or benchmarks without observations.
- Every milestone requires a standalone docs/lessons/LessonX.md for a third-year CSE student. Update previous lessons when implementation changes. Review accuracy before completion. In order cover learning objectives, problem, CS fundamentals, architecture with Mermaid and trust boundaries, decisions and trade-offs, code walkthrough with paths/snippets and a full trace, internals, security analysis, real testing and debugging, interview preparation, exercises, revision notes and further reading. Include 10 conceptual, 5 project-specific and 5 scenario questions with detailed answers and follow-ups, 3–5 exercises and primary sources. Never defer this gate.
