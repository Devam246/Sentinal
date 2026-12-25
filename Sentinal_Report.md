# Sentinel — Product Requirements and Software Design Report

**Project:** Sentinel — Financial Application Security & Verification  
**Author:** Devam Kharbanda, B.Tech CSE, NIT Delhi  
**Target:** Product/Application Security engineering; PayPal PCIS internship  
**Document status:** Proposed design, awaiting review and approval  
**Version:** 3.0 — 25 December 2026

> **Approval gate:** This document specifies the intended system. Do not implement or generate project files from this plan until it has been reviewed. All schedules, thresholds and acceptance metrics are targets, not claims about an implemented PostgreSQL system.

## Table of contents

1. [Product problem and positioning](#1-product-problem-and-positioning)
2. [Market and open-source comparison](#2-market-and-open-source-comparison)
3. [MVP scope and requirements](#3-mvp-scope-and-requirements)
4. [Technology selection and decisions](#4-technology-selection-and-decisions)
5. [High-level design (HLD)](#5-high-level-design-hld)
6. [Low-level design (LLD)](#6-low-level-design-lld)
7. [Repository and folder structure](#7-repository-and-folder-structure)
8. [Database design](#8-database-design)
9. [REST API contracts](#9-rest-api-contracts)
10. [Threat model and security design](#10-threat-model-and-security-design)
11. [Test strategy, evidence and release gates](#11-test-strategy-evidence-and-release-gates)
12. [Implementation roadmap](#12-implementation-roadmap)
13. [Risks, decisions and definition of done](#13-risks-decisions-and-definition-of-done)

---

## 1. Product problem and positioning

### 1.1 The actual problem

Financial applications must enforce not only conventional web security controls, but also **business invariants**: a user should not read someone else's private account, a transfer must only debit what the sender owns, a retry must not move money twice, and a simultaneous operation must not create or destroy funds. A feature can work correctly in happy-path testing while violating these properties.

A general security scan cannot, by itself, establish that the behavior matches the business's policy. For example, a syntactically valid response may contain data belonging to the wrong customer; a successful transfer response may conceal inconsistent database state. Conversely, an authentication rejection returned because a backend handler crashed is not proof that authentication is secure.

The engineering problem is therefore:

> How can a small financial service express its intended security properties, enforce them in the application and database, and continuously verify them with meaningful evidence before a change is released?

### 1.2 Proposed solution

Sentinel is a **security-by-design reference financial API plus an automated security assurance suite**. It is an educational application-security engineering project, not a payment processor, general vulnerability scanner, SIEM, commercial banking system or exploit framework.

The product contains two deliberately separate parts:

1. **Reference financial service:** a minimal API for local synthetic customers, their accounts, money transfers, loan requests and administrator approvals. It enforces identity, ownership, permissions, transaction invariants and auditability.
2. **Security verification suite:** a route/identity policy matrix and executable tests that compare observed API and database behavior to explicit requirements. It produces a traceable report, checks whether selected tests detect intentionally removed controls in isolated test fixtures, and prevents regressions in CI.

The intended workflow is:

```text
Security requirement → threat scenario → executable test → control in service
    → expected behavior and persisted-state checks → redacted evidence → CI gate
```

Example: a customer requests an account history. Sentinel verifies their identity, filters access to their account, returns only allowed fields, and tests that another authenticated customer receives a denial with no private data. A legitimate owner must still receive the expected history.

### 1.3 User personas

| Persona | Need | Product interaction |
|---|---|---|
| Customer Alice / Bob (synthetic) | Read own account, transfer simulated funds, request and view loans | Calls customer REST API using own token |
| Administrator (synthetic) | Review requests, approve a pending loan, inspect sanitized audit events | Calls explicitly privileged routes |
| Security engineer / developer | Know whether a change violates an access or money-movement invariant | Runs pytest suites and reviews evidence |
| Reviewer / recruiter | Understand the application's attack surface, controls, test quality and limitations | Reads threat model and reports; reproduces local demo |

### 1.4 Existing prototype and intended next step

A prior local FastAPI/SQLite prototype produced 33 passing unittest methods, 32 route/identity checks, 60 repeated concurrency trials involving 600 requests, and detected 3 of 3 intentionally weakened controls. Its evidence is useful as a feasibility demonstration only. It did not independently reproduce all VulnBank findings, use PostgreSQL, evaluate a real LLM, or execute remote CI.

The proposed implementation keeps the previous prototype's narrow scope, but targets PostgreSQL, typed migrations, explicit journal and session semantics, pytest, a documented API contract and reproducible network-level/database tests. **The previous SQLite results must not be presented as results for the new stack.** They will be rerun or superseded after implementation.

The original VulnBank commit inspected for scope was `125e85931916686a02cd564092caf7f8001c513f`. Sentinel will be a new implementation informed by that review, not a rebranded fork or a claim of repairing the entire upstream application. Any future reused source must retain applicable licensing, attribution and a record of changes.

### 1.5 What makes this resume-worthy

A reviewer will be able to inspect:

- A clear threat model connected to actual verification requirements.
- Secure code-level controls rather than only alerts produced by a scanner.
- Financial invariants enforced atomically, including competing requests and duplicate intents.
- Positive and negative authorization tests tied to the route inventory.
- A controlled demonstration that selected tests fail when the corresponding control is removed.
- Concise risk, evidence, mitigation and verification reports.

The core contribution is **engineering and proving security controls for a realistic, sharply bounded application**. Matrix-based authorization testing is established practice, not a novel invention.

---

## 2. Market and open-source comparison

| Existing solution | Primary purpose | What Sentinel adds in this scoped project | What Sentinel does not claim |
|---|---|---|---|
| [VulnBank](https://github.com/Commando-X/vuln-bank) | Intentionally insecure banking/web/API/LLM learning environment | A safe-by-design, much smaller service whose explicitly chosen controls and invariants are enforced and verified | Repair of the full upstream application or independent discovery of every documented issue |
| [OWASP ZAP](https://www.zaproxy.org/docs/docker/api-scan/) | Dynamic web/API security assessment, including API scans from supported definitions | Meaningful authenticated-role and resource-ownership expectations; assertions on committed balances, journals and authorization decisions | Better generic scanning, vulnerability discovery breadth or replacement of ZAP |
| [Schemathesis](https://schemathesis.readthedocs.io/en/stable/) | Schema-driven, property-based API testing, including stateful workflows | Domain-defined financial invariants and a controlled fixture with explicit expected decisions; test results tied to remediation | A superior schema fuzzer or general API-testing platform |
| [OWASP ASVS 5.0.0](https://github.com/OWASP/ASVS/releases) | Security verification requirements for applications | A concrete, traceable implementation and evidence set for selected applicable requirements | ASVS certification or complete compliance |
| [OWASP Authorization Testing Automation](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Testing_Automation.html) | Guidance for matrix-driven authorization regression tests | Application-specific policy matrix, ownership contexts, denial-state assertions and CI gating | A new authorization-testing method |

### 2.1 Design alternatives considered

- **Build an enhanced generic scanner:** too broad; difficult to demonstrate superior coverage; risks weak, noisy findings. Rejected.
- **Harden all VulnBank modules:** its merchant, GraphQL, card, billing, upload and AI surfaces significantly increase the attack surface. Rejected for the MVP.
- **Build a fully featured bank:** business feature count distracts from security engineering. Rejected.
- **Build a focused reference API with domain tests:** enables strong evidence and deep learning while controlling scope. Selected.

### 2.2 Positioning and success question

The verification suite complements existing security tooling by testing the application-specific rules that developers own. It will not compete with established scanners. The question to answer in a demo is: **Can we demonstrate that the specified controls work, and that our tests would notice their failure?**

---

## 3. MVP scope and requirements

### 3.1 Core workflows (must-have)

| Workflow | Actors | Completion criteria |
|---|---|---|
| A. Authentication and session lifecycle | Customer, admin | Login with seeded credentials; signed short-lived token; revoked, expired and inactive-user sessions rejected |
| B. Account and journal inquiry | Customer | Own account and paginated own journal visible; other identities cannot read private records |
| C. Transfer | Customer | Valid transfer commits exactly once per intent, preserves total funds and records matching journal entries |
| D. Loan request and approval | Customer, admin | Customer creates/reads own request; only admin can approve a pending loan; approval funds exactly once |
| E. Security evidence | Engineer, admin | Sanitized audit records, requirements-to-test matrix, machine-readable test report and CI pass/fail gate |

### 3.2 Scope freeze: what is not a feature

The MVP is API-only and must use an explicit route allowlist. No browser dashboard, profile or user-supplied HTML rendering will exist. Seed accounts offline; no public registration or password recovery. The following upstream feature families are excluded, not merely untested:

| Excluded surface | Representative upstream paths / modules | Why excluded |
|---|---|---|
| GraphQL | `/graphql`, `transaction_graphql.py` | Independent resolver, authorization and query-complexity surface |
| Merchant payments | `/merchant/*`, `/api/v1/merchants/*`, `/api/v1/payments/*` | Merchant identities, API keys, card/payment authorization |
| Virtual cards | `/api/virtual-cards/*` | Separate card lifecycle and funding rules |
| Bill payments | `/api/bill-categories`, `/api/billers/*`, `/api/bill-payments/*` | Third-party billing and settlement |
| Dashboard, bio and profile uploads | `/dashboard`, `/update_bio`, `/upload_profile_picture*` | Browser/XSS, file handling and remote fetching risks |
| Upstream password-reset routes | `/forgot-password`, `/reset-password`, versioned reset endpoints | Recovery flow requires mail/token abuse controls |
| Debug, environment and metadata routes | Debug/introspection, environment files, internal simulation routes | Not a feature of Sentinel; never register |
| Legacy parallel auth/transfer API | `/api/login`, `/api/check_balance`, `/api/transfer` | Single canonical API; no duplicated database path |
| Upstream AI endpoints | `/api/ai/*` | Deferred; do not expose any external LLM integration |

Routes in the table are illustrative paths from the pinned upstream, not a runtime guarantee. The exhaustive guarantee is the **exact equality of the new application's registered method/path pairs to the approved 11-route contract in Section 9**, excluding middleware-managed protocol handling where explicitly documented. Unknown or excluded paths must be absent from the route map and return 404. A local/offline OpenAPI artifact may be generated for documentation; interactive docs and schema routes stay disabled in the runtime profile. No root catch-all or reverse-proxy route will forward excluded paths.

### 3.3 Functional requirements

| ID | Priority | Requirement and acceptance condition |
|---|---|---|
| FR-01 | Must | Provide deterministic synthetic seed data: Alice, Bob, an administrator and the treasury account; no real financial or personal information. |
| AUTH-01 | Must | Verify password KDF and JWT signature, algorithm, issuer, audience, subject, session identifier, issued-at and expiry; invalid credentials or tokens rejected without internal exceptions being masked. |
| AUTH-02 | Must | Resolve role and active account status from the database, not caller-controlled claims, with explicit session revocation. |
| AUTHZ-01 | Must | Owner-scoped account and journal reads; non-owner receives a non-enumerating denial; customer cannot use admin operations. |
| AUTHZ-02 | Must | Every retained route and verb is included in a route/identity matrix. Unlisted routes fail the gate. |
| INJ-01 | Must | Parameter-bind all query values and allowlist any dynamic ordering/filter; no user-input-built SQL. |
| TXN-01 | Must | Parse positive two-decimal amounts into integer cents; reject unsupported currency, non-finite, malformed, negative, zero, oversized or over-precision values. |
| TXN-02 | Must | A valid transfer has a distinct, existing eligible recipient; debit and credit, movement row, journal, successful audit event and intent record commit atomically. |
| TXN-03 | Must | Under concurrent requests, balances cannot become negative, and no partial or duplicated movement may be committed. |
| TXN-04 | Must | Reconciliation verifies each account's opening balance plus posted journal deltas, and each monetary event has exactly two offsetting entries; includes loan disbursement. |
| TXN-05 | Must | A successful transfer or loan request with the same scoped idempotency key and canonical request returns the same result. Different request terms with the same key return conflict. |
| TXN-06 | Must | Only a pending loan can be approved. Concurrent/repeated approval may credit exactly once; the treasury is debited by the same amount. |
| DATA-01 | Must | Account, transaction, loan, audit, error and structured application logs never reveal passwords, password hashes, signing keys, raw JWTs, unrelated private records or internal errors. Browser/XSS remediation is explicitly out of scope. |
| AUDIT-01 | Must | Create attributable, redacted audit events for login, logout, sensitive authorization rejection and successful financial operations; operation success event is transactional with state mutation. |
| AVAIL-01 | Must | Cap actual request bodies, login attempts, page size, worker pool and DB waits; test limit responses. This is bounded resource protection, not internet-scale DDoS defense. |
| ERR-01 | Must | Map validation, authentication, authorization, conflict and unexpected infrastructure failures to distinct documented codes. An exception after partial write must rollback; never report it as a valid denial. |
| TEST-01 | Must | Execute requirement-mapped, positive/negative and database invariant tests; require route parity and no required skips/errors. |
| TEST-02 | Must | Verify that selected security regressions are detected in in-process temporary test fixtures; do not expose a deliberately weakened service. |
| REP-01 | Must | Produce reproducible test outcomes and a concise requirement/finding report with severity rationale, evidence, mitigation, verification and residual risk. |

### 3.4 Nice-to-have features (separate optional releases)

| ID | Feature | Explicit restriction |
|---|---|---|
| AI-01 | Read-only assistant context isolation | Local mock model first; authorized account context only; inspect outbound prompt/context and resulting output, not refusal alone |
| AI-02 | Tool authorization test | Deterministic backend permissions, no money-moving tool and no external credentials in the lab |
| OPT-01 | Small read-only report dashboard | Static report or local viewer, not a general analytics platform |
| OPT-02 | Schema-driven test integration | Schemathesis against the local owned API; do not rebuild a fuzzer |
| OPT-03 | Dependency and baseline scan enhancements | Pin and review selected scanner, run only against allowlisted local target; no third-party scanning |
| OPT-04 | Extended session and operational controls | Refresh rotation, MFA, production secrets rotation and distributed rate limiting require separate design |

No optional feature starts before the MVP acceptance gate passes.

### 3.5 Non-functional requirements and targets

Targets apply to a documented local machine and pinned database/application configuration. They are not service-level promises.

| ID | Attribute | Proposed measurable acceptance |
|---|---|---|
| NFR-01 | Security | 100% of approved route/identity policy cells evaluated; no unexpected route; all critical required tests pass |
| NFR-02 | Integrity | Zero invariant violations across 20 repetitions per concurrent scenario (10 simultaneous authenticated requests each); include full-balance transfers, same-intent transfers, and loan approvals |
| NFR-03 | Reproducibility | One documented local setup procedure from a fresh clone; pinned application dependencies and container digests; deterministic seed/reset and migrations |
| NFR-04 | Observability | Every mutation result has a server-generated request ID and structured audit/correlation metadata; no raw credentials in evidence |
| NFR-05 | Testability | Unit tests for pure domain rules; PostgreSQL integration tests for constraints and transactions; HTTP tests for public contracts; at least 3 selective control-sensitivity checks |
| NFR-06 | Performance | Measure p50/p95 for successful reads and transfers in the local harness; initial goals p95 < 250 ms reads and < 500 ms transfers at 10 concurrent clients, excluding setup and login hashing; report deviations rather than hiding them |
| NFR-07 | Capacity bounds | Request ≤ 8 KiB; lists max 100 entries; finite DB pool, connection/statement/lock timeouts; login quota before expensive password verification |
| NFR-08 | Availability/failure isolation | DB failure returns safe 503 or 500, never accidental authorization success or misleading 401; readiness failure distinguished from liveness where necessary |
| NFR-09 | Maintainability | Typed public functions, explicit service transaction boundaries, no duplicated authorization logic, migrations under version control, lint and targeted unit test gates |
| NFR-10 | Privacy/ethics | Local lab only; synthetic data; no real accounts, payment credentials, keys or third-party testing; no publicly exposed insecure baseline |

---

## 4. Technology selection and decisions

### 4.1 Recommended stack

| Layer | Choice | Engineering rationale |
|---|---|---|
| Language | Python 3.12 or supported compatible minor pinned at setup | JD-aligned, strong test/security tooling and approachable code |
| HTTP API | FastAPI, Pydantic v2, Uvicorn | Typed input/output models, dependency injection for security, generated offline OpenAPI contract |
| Database | PostgreSQL 16, latest supported patch available at implementation, pinned container digest | Row locking, constraints, transactions, realistic concurrency semantics; directly exercise the reviewer’s race-fix question |
| Data access | SQLAlchemy 2.x synchronous Session + psycopg 3 | Explicit transaction ownership and parameterized queries; typed repositories where domain logic warrants them |
| Migrations | Alembic | Reproducible schema and indexed constraints rather than ad hoc database initialization |
| Authentication | PyJWT + argon2-cffi; Argon2id password storage; HS256 for this single service with a generated high-entropy key | Use reviewed libraries; no homemade crypto or token parsing |
| Testing | pytest, httpx, YAML via safe parsing; real PostgreSQL integration fixture, concurrent HTTP harness | Small familiar test stack, no custom security engine |
| CI/quality | GitHub Actions, Ruff, mypy (targeted), pip-audit or equivalent dependency check | Reviewable CI; lint, type checking, security/dependency review and regression gate |
| Runtime/deployment | Docker Compose; non-root app container; isolated DB network; loopback binding for API | Reproducible local operation without Kubernetes, cloud expense or public exposure |
| Reports | JSON + Markdown plus JUnit XML | Machine- and reviewer-readable evidence; no custom dashboard required |
| Source control | Git; short feature branches and reviewed PRs | Each mitigation and associated test traceable in commit history |

Pin exact compatible versions and action/container hashes after an installation proof; avoid unverified version numbers in the plan. Separate development dependencies from runtime dependencies. A small sync FastAPI API is preferred over async complexity: synchronous DB access and worker threads are adequate for this controlled lab. No Redis, Kafka, Kubernetes, React, LLM provider or microservices in the MVP.

### 4.2 Architecture decision records (ADRs)

| ADR | Chosen decision | Alternative and reason not chosen |
|---|---|---|
| ADR-001 | Modular monolith | Microservices increase trust boundaries, distributed transaction risk and CI cost without helping scope |
| ADR-002 | PostgreSQL as authoritative store | SQLite prototype useful for local feasibility, but its writer serialization does not establish PostgreSQL concurrency guarantees |
| ADR-003 | Integer cents and one currency (USD, simulated) | Floats introduce rounding errors; multi-currency requires FX/settlement rules not needed here |
| ADR-004 | Authenticated bearer token + server-side session revocation | Pure stateless JWT makes immediate revocation harder; complex identity provider not needed in isolated lab |
| ADR-005 | Database-backed transaction and audit invariants | Redis locks / distributed coordinator unnecessary for one PostgreSQL system |
| ADR-006 | pytest + YAML policy data | Custom framework or programming language for business logic adds complexity and is not a differentiator |
| ADR-007 | Fresh API-only reference service | Forking all of VulnBank would require hardening many unrelated routes |
| ADR-008 | Fixed scoped idempotency records for successful commands | Inferring intent from identical amounts is incorrect: separate keys may represent legitimate separate payments |
| ADR-009 | Simple local reporting | A separate dashboard can be built only after evidence is correct |
| ADR-010 | Ordered account row locking, one unit of work | Conditional debit alone is also valid for a single balance guard; ordered locking makes the multi-account operation and treasury rules explicit |

---

## 5. High-level design (HLD)

### 5.1 System context

```mermaid
flowchart TB
    C[Local synthetic customer]
    A[Local synthetic administrator]
    E[Engineer / CI runner]
    subgraph LAB[Isolated local lab]
      API[FastAPI reference service]
      AUTH[Identity and access module]
      PAY[Transfers and loans module]
      AUD[Audit and security policy]
      DB[(PostgreSQL)]
      T[pytest verification suite]
      R[JSON / Markdown / JUnit evidence]
      API --> AUTH
      API --> PAY
      API --> AUD
      AUTH --> DB
      PAY --> DB
      AUD --> DB
      T -->|Approved local HTTP calls| API
      T -->|Test-only read/reconciliation| DB
      T --> R
    end
    C -->|Bearer token| API
    A -->|Bearer token| API
    E --> T
    R -->|Review and CI result| E
```

The DB and verification fixture are isolated from the public internet. Test harness database privileges are separate from runtime privileges and never exposed through the application. Normal API users do not issue database queries.

### 5.2 Runtime components

| Component | Responsibilities | Must not do |
|---|---|---|
| HTTP transport | Parse requests, assign request ID, enforce body limits, invoke dependencies, serialize allowlisted responses | Decide business permissions independently or commit SQL |
| Security module | Password hashing, JWT decode/issue, session lookup, current principal, roles and shared policy | Trust roles or owner IDs supplied by caller |
| Accounts module | Lookup owner-scoped accounts and journals, validate account eligibility | Expose treasury, private metadata or arbitrary cross-account reads |
| Payments module | Transfer validation, intent resolution, stable account locking, debit/credit, journal and audit orchestration | Split one transfer across independent commits |
| Loans module | Request, view, admin review, pending-to-approved transition, treasury funding | Allow customer approval or repeat credit |
| Persistence module | Connection pool, unit of work, repositories, schema migrations | Make hidden commits in repository methods |
| Audit module | Typed events and safe projection, transactional success events, denied-attempt event handling | Store raw request bodies, tokens, passwords or secrets |
| Verification and reporting | Validate route manifest, execute unit/HTTP/DB tests, build evidence, decide CI outcome | Scan external domains or modify production data |

### 5.3 Read path versus write path

- **Read:** bearer token → validated principal → domain authorization/owner-scoped query → explicit response DTO. Use tight filters and bounded pagination.
- **Write:** bearer token → strict input model → domain checks and idempotency/state transition → one database unit of work → movement, journal and audit → commit → response. Returned success must correspond to committed state.
- **Verification:** deterministic fixture → actual API call via HTTP → response assertions → independent read-only DB assertion → normalized test status. Errors and timeouts are never silently converted into passes.

### 5.4 Deployment and scaling boundaries

The MVP uses one API process or a measured fixed worker count, one PostgreSQL instance, no public ingress and no external calls. For concurrency experiments, explicitly set worker/thread pool and verify requests overlap on the server. The DB remains the concurrency authority even if more worker processes are later added.

Scale only after profiling. Multiple API replicas could share PostgreSQL and the same session and limiter tables; connection budgets must be shared. Horizontal database sharding and distributed financial transactions are out of scope.

---

## 6. Low-level design (LLD)

### 6.1 Separation of concerns and SOLID

| Practice | Application |
|---|---|
| Single responsibility | Routers transport, services coordinate business rules, repositories persist, security utilities verify credentials, reporting formats evidence |
| Open/closed | Add a workflow through a new service, typed route and requirement/matrix entry instead of modifying a generic condition tree |
| Liskov substitution | Test doubles implement the same narrow interface and failure behavior; never substitute an in-memory mock for PostgreSQL integrity tests |
| Interface segregation | Small repository methods: find owned account, lock eligible accounts, insert movement, append audit; no universal CRUD manager |
| Dependency inversion | Service receives its UoW/repositories, session provider and clock via dependency injection; no global shared SQLAlchemy Session |
| DRY / KISS / YAGNI | Centralize identity and error mapping; implement only owned domain logic; do not introduce a custom IoC container, ORMs over ORMs or microservices |

### 6.2 Conceptual classes/interfaces

These are design responsibilities and method contracts, not implementation code.

| Class / module | Key interface | Contract |
|---|---|---|
| Principal | user_id, role, session_id | Constructed only after verification of token and live database state |
| Money | from_decimal_string(value, currency); cents | Immutable, exact integer cents; rejects invalid amount |
| PasswordHasher | hash(password), verify(password, encoded) | Argon2id library; unknown user uses dummy hash with equivalent verification cost |
| TokenService | issue(user, session), verify(token) | Algorithm pinned; required claims checked; no silent fallback |
| SessionRepository | create, get_active, revoke | Session is associated with authenticated user; no raw token persisted |
| AuthService | login, logout, require_principal | Generic login failure, bounded attempts, session issuance/revocation |
| AuthorizationPolicy | require_customer, require_admin, require_owner | Deny by default; policy evaluated from trusted principal and DB data |
| AccountRepository | find_owned, lock_for_movement, adjust_balance | Queries bound; ordered row locks; no hidden commits |
| MovementRepository | create, append_entries, list_for_owner | Stores movement and exactly two intended journal entries |
| IdempotencyRepository | reserve_or_get, complete | Unique scoped intent; no committed incomplete reservations |
| TransferService | execute(principal, command, intent_key) | Owns one unit of work; all-or-nothing effect; replay stable |
| LoanService | request, get_owned, list_pending, approve | Role and state transitions explicit; approval commits entire disbursement |
| AuditRepository | append_event, list_events | Allowlisted fields, no secrets, append-only application permission |
| UnitOfWork | begin, commit, rollback | One Session scoped to operation; rollback and release on exception |
| EvidenceReporter | read_results, render | Consume pytest JUnit/outcome metadata; not a second test runner |

### 6.3 Authentication sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant H as HTTP route
    participant S as Auth service
    participant D as Database
    C->>H: POST login
    H->>S: Strict credential input
    S->>D: Atomically consume login quota
    S->>D: Lookup normalized username
    S->>S: Verify Argon2id hash or dummy hash
    alt Valid active user
      S->>D: Create session + audit event
      D-->>S: Commit
      S-->>H: Signed short-lived bearer token
      H-->>C: 200 token, own account identifier
    else Invalid credentials
      S->>D: Sanitized failed-login event
      H-->>C: 401 generic failure
    end
```

Authentication and authorization are separate. All protected operations validate the bearer token's signature and required claims, then load a non-revoked session and active user. Admin status comes from the database. Never accept authorization from a request's role field or a JWT role string. Logout revokes the current session; a subsequent protected request is denied. An operation already admitted before revocation may finish; stronger cancellation/linearization for in-flight operations is explicitly beyond the MVP.

### 6.4 Transfer sequence and concurrency

```mermaid
sequenceDiagram
    participant C as Customer
    participant S as TransferService
    participant D as PostgreSQL
    C->>S: recipient, amount, Idempotency-Key
    S->>S: Verify identity, role and command
    S->>D: BEGIN and reserve scoped intent
    alt Same key, original terms, committed
      D-->>S: Original movement ID
      S-->>C: Same result (replayed)
    else New intent
      S->>D: Lock source and destination rows in ID order
      S->>D: Verify ownership, active accounts and funds
      S->>D: Conditional debit and credit
      S->>D: Insert movement + 2 journal entries
      S->>D: Complete intent + successful audit event
      D-->>S: COMMIT
      S-->>C: 201 movement
    else Same key but different terms
      S-->>C: 409 intent conflict
    end
```

**Transaction rules:**

1. The source account is derived from the authenticated customer, never taken from client input. The recipient is an eligible existing customer account distinct from the sender.
2. Canonicalize the exact requested amount, currency and recipient. Reserve the unique (user, operation, idempotency key) record in the same database transaction as the successful effect.
3. For a new operation, lock both accounts in ascending immutable account-ID order and revalidate state and limits inside the transaction. Use a conditional debit requiring sufficient balance; check exactly one affected row. Credit must affect exactly one row.
4. Insert a movement record and balanced signed journal entries. Complete intent record and insert a successful audit event before commit.
5. Map semantic denial to a documented error. Any exception or unexpected row count rolls back all writes. Do not return success until commit finishes.
6. If the database aborts due to deadlock, serialization failure or lock timeout, retry the entire transaction only for explicitly transient errors, bounded to at most two attempts with jitter. An ambiguous client retry must reuse the same intent key; do not reissue an unkeyed mutation.
7. For a duplicate committed intent with matching terms, return the original immutable resource; if terms differ return 409. Successful records remain retained in this lab. Failed operations roll back their reservation; the same key can be retried after resolving the failure. No committed pending intent is allowed.

PostgreSQL Read Committed plus row locks and the qualifying conditional debit protect this scoped operation when all write paths follow the same protocol. Ordered acquisition reduces deadlock risk; timeouts/retries handle remaining transient failures. The database is the authority, not a Python lock. This is validated against real PostgreSQL, not inferred from the SQLite prototype. See [PostgreSQL transaction isolation](https://www.postgresql.org/docs/16/transaction-iso.html) and [explicit locking](https://www.postgresql.org/docs/16/explicit-locking.html).

### 6.5 Loan lifecycle and treasury

```mermaid
stateDiagram-v2
    [*] --> PENDING: Customer requests
    PENDING --> APPROVED: Authorized admin and successful funding transaction
    APPROVED --> [*]
```

The admin route obtains the pending loan row under a lock, validates the current state, then locks treasury and customer's account in consistent ascending ID order. It conditionally debits the treasury and credits the borrower; the loan state, one unique loan-disbursement movement, two journal entries and successful audit event commit together. The treasury is pre-funded with synthetic money. Insufficient treasury funds returns 409 and leaves the request pending. A second or concurrent approval returns 409, without a second credit. No repayment, interest or underwriting exists; this is a simulated authorization/state-machine example.

### 6.6 Error and transaction discipline

Domain exceptions carry safe codes, not HTTP responses. A central transport mapper converts them into the API contract in Section 9. Do not catch blanket exceptions as token failures. Validation and expected conflicts are non-500 outcomes; unexpected exceptions return generic error and correlation ID. The unit of work always rolls back and closes. Log exception class and correlation metadata without request bodies or raw tracebacks in client responses or evidence.

Success audit events participate in the financial transaction (if audit insertion fails, rollback the money movement). Rejected security events are written separately after any rollback with safe codes; if that secondary write fails, deny/fail closed and record a sanitized operational alert. This is not immutable or externally tamper-evident auditing.

---

## 7. Repository and folder structure

Proposed structure only; no files below are created during planning.

```text
sentinel/
├── README.md
├── pyproject.toml                       # metadata, Ruff and pytest config
├── requirements.lock                    # version-pinned, reproducible dependencies
├── .env.example                         # names and safe placeholders only
├── .gitignore
├── compose.yaml                         # isolated lab, API loopback only
├── Dockerfile                           # non-root and minimal runtime image
├── alembic.ini
├── migrations/
│   ├── env.py
│   └── versions/                        # versioned schema and constraints
├── src/
│   └── sentinel/
│       ├── main.py                      # app factory, explicit route registration
│       ├── config.py                    # validated environment, safe defaults
│       ├── api/
│       │   ├── routers/
│       │   │   ├── health.py
│       │   │   ├── auth.py
│       │   │   ├── accounts.py
│       │   │   ├── transfers.py
│       │   │   ├── loans.py
│       │   │   └── admin.py
│       │   ├── schemas/                  # request / response DTOs per module
│       │   ├── dependencies.py           # principal, session, UoW providers
│       │   ├── middleware.py             # request ID, body limits, safe headers
│       │   └── errors.py                 # exception-to-HTTP mapper
│       ├── domain/
│       │   ├── money.py                  # exact cents value object
│       │   ├── models.py                 # principal, account/loan/movement concepts
│       │   ├── policies.py               # permissions and workflow guards
│       │   └── errors.py                 # typed domain exceptions
│       ├── application/
│       │   ├── auth_service.py
│       │   ├── account_service.py
│       │   ├── transfer_service.py
│       │   ├── loan_service.py
│       │   └── audit_service.py
│       ├── security/
│       │   ├── passwords.py
│       │   ├── tokens.py
│       │   ├── sessions.py
│       │   ├── rate_limit.py
│       │   └── redaction.py
│       └── persistence/
│           ├── engine.py
│           ├── models.py                 # SQLAlchemy mapped tables
│           ├── unit_of_work.py
│           └── repositories/             # narrowly scoped repository modules
├── tests/
│   ├── conftest.py                       # deterministic fixtures and DB lifecycle
│   ├── unit/                             # domain rules, hashing/token validation, error mapping
│   ├── integration/                      # PostgreSQL, transactions, migrations
│   ├── api/                              # positive / negative HTTP tests
│   ├── security/
│   │   ├── access_matrix.yml
│   │   ├── test_route_inventory.py
│   │   ├── test_authorization.py
│   │   ├── test_security_regressions.py
│   │   ├── test_financial_concurrency.py
│   │   └── test_control_sensitivity.py
│   └── fixtures/                        # synthetic users and scenarios
├── scripts/
│   ├── seed_demo.py                     # local-only, generated credentials
│   ├── export_openapi.py                 # offline artifact, no public docs route
│   ├── reconcile.py                     # independent read-only database invariant checks
│   ├── run_concurrency.py               # repeatable authenticated local scenarios
│   └── generate_report.py               # consume test results, no generic scanner
├── docs/
│   ├── architecture.md
│   ├── threat_model.md
│   ├── requirements_traceability.md
│   ├── api_contract.md
│   ├── decisions/                       # ADRs and known limitations
│   └── assessment_report.md
├── reports/                             # sanitized generated evidence, no data dump
└── .github/workflows/
    └── security-regression.yml
```

Dependencies flow inward: API → application services → domain and narrow persistence interfaces; implementations and infrastructure are composed by the app factory. Domain code never imports FastAPI or HTTP response objects. Keep interfaces proportionate: no generic repository base class is necessary. Repositories are shared only where useful.

---

## 8. Database design

### 8.1 ER diagram

```mermaid
erDiagram
    USERS ||--o{ SESSIONS : authenticates
    USERS o|--o| ACCOUNTS : owns
    USERS ||--o{ IDEMPOTENCY_RECORDS : submits
    USERS o|--o{ AUDIT_EVENTS : performs
    ACCOUNTS ||--o{ LOANS : requests
    ACCOUNTS ||--o{ MOVEMENTS : debits
    ACCOUNTS ||--o{ MOVEMENTS : credits
    LOANS o|--o| MOVEMENTS : funded_by
    MOVEMENTS ||--|{ JOURNAL_ENTRIES : posts
    ACCOUNTS ||--o{ JOURNAL_ENTRIES : records
    USERS o|--o{ LOANS : approves
```

Foreign keys use RESTRICT by default for financial history; avoid cascading deletes on recorded events. Primary IDs are UUIDs for public entities (application-generated or PostgreSQL-supported generation) and BIGINT identity for journal/audit pagination. UUIDs reduce predictable enumeration but do not replace authorization. Timestamps use TIMESTAMPTZ, UTC. All monetary columns are BIGINT cents with explicit bounds, e.g. max transaction 100,000,000 cents (simulated USD 1,000,000.00); max balance 1,000,000,000,000 cents. No floats. A single seeded treasury account is internal and not client-addressable.

### 8.2 Tables and constraints

#### users

| Column | Type / constraint | Purpose |
|---|---|---|
| id | UUID PK | Durable principal identity |
| username_normalized | VARCHAR(64), UNIQUE NOT NULL | Canonical synthetic login identifier |
| password_hash | TEXT NOT NULL | Encoded Argon2id hash including salt and parameters |
| role | VARCHAR(16) CHECK IN ('customer','admin') | Authoritative permission role |
| active | BOOLEAN NOT NULL DEFAULT true | Disabled identities cannot authenticate |
| created_at | TIMESTAMPTZ NOT NULL | Creation time |

Username normalization is fixed at seed/login (ASCII case-folding and length/pattern validation); reject unsupported forms. Do not permit a role from a public request. Admins are provisioned offline.

#### sessions

| Column | Type / constraint | Purpose |
|---|---|---|
| id | UUID PK | Server-generated session identifier (JWT jti) |
| user_id | UUID FK users NOT NULL | Token subject binding |
| issued_at | TIMESTAMPTZ NOT NULL | Issuance |
| expires_at | TIMESTAMPTZ NOT NULL, expires_at > issued_at | Max session lifetime |
| revoked_at | TIMESTAMPTZ NULL | Explicit logout/revocation |

Index: (user_id, expires_at). JWT access token is never stored; session identifier is not a credential by itself. Expired sessions can be cleaned on a documented job. The API verifies signature/claims before looking up the session.

#### accounts

| Column | Type / constraint | Purpose |
|---|---|---|
| id | UUID PK | Account identifier |
| owner_user_id | UUID FK users, UNIQUE, nullable only for treasury | One account per synthetic customer |
| kind | VARCHAR(16), CHECK customer/treasury | Internal account kind |
| currency | CHAR(3), CHECK currency = 'USD' | Fixed MVP currency |
| opening_cents | BIGINT NOT NULL, CHECK 0 ≤ value ≤ max_balance | Immutable seeded opening balance |
| balance_cents | BIGINT NOT NULL, CHECK 0 ≤ value ≤ max_balance | Current materialized balance |
| status | VARCHAR(16), CHECK active/frozen | Eligibility for new movements |
| created_at | TIMESTAMPTZ NOT NULL | Creation time |

Conditional check pairs customer account with non-null owner and treasury with null owner. One treasury account enforced with a partial unique index for kind = treasury. Account ownership is immutable for the demo. Seed process sets opening balance equal to initial balance.

#### loans

| Column | Type / constraint | Purpose |
|---|---|---|
| id | UUID PK | Loan request identifier |
| account_id | UUID FK accounts NOT NULL | Applicant account |
| requested_cents | BIGINT > 0, ≤ max_tx | Validated loan amount |
| currency | CHAR(3), CHECK USD | Currency |
| status | VARCHAR(16), CHECK pending/approved, DEFAULT pending | State machine |
| requested_at | TIMESTAMPTZ NOT NULL | Creation |
| approved_by | UUID FK users NULL | Admin actor |
| approved_at | TIMESTAMPTZ NULL | Approval time |

Check that approved fields are both null in pending state and both non-null in approved state. Index (status, requested_at, id) for admin queue and (account_id, requested_at, id) for owner access. Role validation remains service policy, not inferred solely from the FK.

#### movements

| Column | Type / constraint | Purpose |
|---|---|---|
| id | UUID PK | Transfer/disbursement reference |
| kind | VARCHAR(24), CHECK transfer/loan_disbursement | Type |
| source_account_id | UUID FK accounts NOT NULL | Debit account |
| destination_account_id | UUID FK accounts NOT NULL | Credit account |
| amount_cents | BIGINT NOT NULL, CHECK 0 < value ≤ max_tx | Exact positive amount |
| currency | CHAR(3), CHECK USD | Currency |
| loan_id | UUID FK loans UNIQUE, nullable | Exactly one disbursement per loan; only applicable to loan kind |
| created_by | UUID FK users NOT NULL | Initiating customer or approving admin |
| created_at | TIMESTAMPTZ NOT NULL | Commit time reference |

Check source differs from destination; loan reference required only for disbursement. Index source/destination with created_at; immutable after creation. The service checks that currencies and account kinds are compatible.

#### journal_entries

| Column | Type / constraint | Purpose |
|---|---|---|
| id | BIGINT generated identity PK | Stable pagination |
| movement_id | UUID FK movements NOT NULL | Monetary event |
| account_id | UUID FK accounts NOT NULL | Affected account |
| delta_cents | BIGINT NOT NULL, CHECK nonzero and bounded | Negative debit or positive credit |
| created_at | TIMESTAMPTZ NOT NULL | Recorded time |
| UNIQUE(movement_id, account_id) | unique constraint | One journal entry for each participating account |

Index (account_id, id DESC), and movement_id. A row-level CHECK cannot enforce a cross-row sum. Transactional service logic inserts exactly one negative and one positive matching the movement. Independent reconciliation checks cardinality and amount; an additional deferred constraint trigger is an optional hardening step, not an MVP claim. Runtime DB role has no update/delete privilege on journal entries and movements.

#### idempotency_records

| Column | Type / constraint | Purpose |
|---|---|---|
| actor_user_id | UUID FK users NOT NULL | Owner of intent |
| operation | VARCHAR(32), CHECK transfer/loan_request | Scope |
| key | VARCHAR(128) NOT NULL | Client-generated high-entropy intent, opaque |
| request_hash | CHAR(64) NOT NULL | SHA-256 of canonical validated command, not a password hash |
| movement_id | UUID FK movements NULL | Reference for transfer success |
| loan_id | UUID FK loans NULL | Reference for loan request success |
| http_status | SMALLINT NULL | Original success status |
| created_at | TIMESTAMPTZ NOT NULL | Reservation time |
| PK(actor_user_id, operation, key) | Composite PK | Concurrency-safe uniqueness |

The first transaction reserves the key. Unique conflicts wait for the earlier transaction, then read the completed record in a new statement under Read Committed. Pending records are only intermediate uncommitted state. Exactly one result reference of the correct operation kind must be set upon completion; implement a transaction-end check in the service and integration tests. All successful records retained in MVP. Store no raw body or token.

#### audit_events

| Column | Type / constraint | Purpose |
|---|---|---|
| id | BIGINT generated identity PK | Ordered log event |
| request_id | UUID NOT NULL | Server-generated correlation ID |
| actor_user_id | UUID FK users NULL | Null for unknown/anonymous |
| action | VARCHAR(48) NOT NULL | Allowlisted action enum |
| outcome | VARCHAR(16), CHECK success/denied/error | Safe event result |
| target_type | VARCHAR(24) NULL | Allowlisted resource type |
| target_id | UUID NULL | Relevant synthetic object |
| reason_code | VARCHAR(48) NULL | Safe domain category only |
| created_at | TIMESTAMPTZ NOT NULL | UTC event time |

Indexes (created_at, id), request_id, actor_user_id. No arbitrary JSON payloads, password, raw request headers or token. Runtime role can insert and select only; administrative API returns a bounded allowlisted projection. No claim of tamper-proof log storage against privileged database operators.

#### login_windows

| Column | Type / constraint | Purpose |
|---|---|---|
| scope | VARCHAR(16), CHECK global/client/identity | Limiter dimension |
| key_digest | CHAR(64) | HMAC of normalized client or synthetic identity; fixed key for global scope |
| window_start | TIMESTAMPTZ | Fixed window boundary |
| count | INTEGER CHECK count ≥ 0 | Atomically incremented attempts |
| PK(scope, key_digest, window_start) | Composite PK | Shared quota across workers |

Index window_start for bounded cleanup. Proposed quotas: 5 attempts/min per normalized identity, 20/min per client and 100/min lab-wide; configure/test centrally. Consume global bucket first, cap table cardinality and expire old windows; unknown usernames consume quota too. Fixed-window bursts and targeted lockout remain known limits. Do not trust forwarded IP headers in the direct loopback lab. No secret material or plaintext usernames stored in the limiter.

### 8.3 Integrity invariants and independent reconciliation

For each account A:

```text
balance(A) = opening(A) + SUM(journal.delta for A)
balance(A) >= 0
```

For each posted movement M:

```text
count(entries for M) = 2
debit.entry.account = M.source
credit.entry.account = M.destination
debit.delta = -M.amount
credit.delta = +M.amount
sum(entries for M) = 0
```

All accounts including treasury obey total conservation during transfers and disbursements. Loan creation changes no money. An approved loan has exactly one disbursement; a pending loan has none. An intent key has at most one completed resource and matching request fingerprint. Test failure must preserve balances, movements, journal, state, and success audit count from before the attempted operation.

### 8.4 Schema and privilege lifecycle

- Migration owner: separate DB role that can create/alter schema. Runtime application role is not owner, superuser or migration role.
- Runtime role: narrowly scoped select/insert/update permissions required for each table; no deletes/updates for append-only history. Cleanup jobs use explicit bounded operations/role as appropriate.
- Tests: disposable database with migration and test-only read privileges; no shared user databases, no production credentials.
- Development fixtures generate secrets at setup; local backups contain synthetic data only. No destructive reset command outside the disposable test profile.

---

## 9. REST API contracts

### 9.1 Conventions

- Base path `/api/v1`; `GET /health` remains separate. Exactly 11 registered method/path pairs.
- JSON, UTF-8. Reject unexpected fields and wrong types; strict amount string accepted, not JSON float. Client Content-Type for body operations is application/json. Body cap 8 KiB, max list size 100 (default 25).
- All protected routes require `Authorization: Bearer <access_token>`. The server owns source/identity. No cookie auth, CORS wildcard or CSRF-exposed browser app.
- Token lifetime: 15 minutes; no refresh token in MVP. Logout revokes session and subsequent operations fail authentication. Re-login required.
- ID fields are UUID strings except journal/audit integer IDs. Timestamps UTC ISO 8601. Use canonical USD decimal strings in input, output cents as integer plus currency.
- POST transfer and loan request require opaque `Idempotency-Key`, 16–128 URL-safe ASCII characters; for replays, canonical typed fields rather than raw JSON whitespace determine equivalence. The response includes `Idempotency-Replayed: true` only on replay, with original successful status and stable IDs.
- All errors use safe code, message and request ID. A request ID header is returned on all normal API responses. Cache-Control: no-store; X-Content-Type-Options: nosniff.
- In the local API-only profile, OpenAPI export is a file, not a registered route. No alternate slash alias redirection; expected methods are explicitly registered. A request to a known route with wrong verb returns 405; disabled route returns 404.

### 9.2 Endpoint catalog and permission matrix

O = owner/customer A; B = authenticated non-owner/customer B for resource A. For caller-scoped commands B acts as its own valid customer. Each case starts from a suitable isolated fixture. Public login uses valid synthetic credentials, regardless of any existing token; invalid login is tested separately.

| # | Method and canonical path | Anonymous | O | B | Admin |
|---:|---|---:|---:|---:|---:|
| 1 | GET /health | 200 | 200 | 200 | 200 |
| 2 | POST /api/v1/auth/login | 200 | 200 | 200 | 200 |
| 3 | POST /api/v1/auth/logout | 401 | 204 | 204 | 204 |
| 4 | GET /api/v1/accounts/{account_id} | 401 | 200 | 404 | 403 |
| 5 | GET /api/v1/accounts/{account_id}/transactions | 401 | 200 | 404 | 403 |
| 6 | POST /api/v1/transfers | 401 | 201 | 201 | 403 |
| 7 | POST /api/v1/loans | 401 | 201 | 201 | 403 |
| 8 | GET /api/v1/loans/{loan_id} | 401 | 200 | 404 | 403 |
| 9 | GET /api/v1/admin/loans | 401 | 403 | 403 | 200 |
| 10 | POST /api/v1/admin/loans/{loan_id}/approve | 401 | 403 | 403 | 200 |
| 11 | GET /api/v1/admin/audit | 401 | 403 | 403 | 200 |

This yields 44 core matrix cells for a healthy seeded system (11 × 4), plus independent boundary, state, token, invalid-method, exclusion and negative-role tests. Authentication is evaluated before business validation for the matrix's valid request fixtures. Invalid input order on malformed requests must be documented by contract tests; do not assert a single code for every malformed input.

### 9.3 Detailed endpoint specifications

#### 1. GET /health

- Access: all. Returns 200 `{"status":"ok"}` if the service can perform a lightweight database health check; 503 with safe failure body otherwise.
- Inputs: none. Do not expose database host, versions, config or stack traces.
- Evidence: healthy response and forced unavailable DB behavior.

#### 2. POST /api/v1/auth/login

- Access: public. Input: `username` (1–64 characters, normalized allowed ASCII), `password` (1–128 characters, never trimmed).
- Validates rate quota, credential hash, active user. All credential failures get identical public 401 code; never reveal whether username exists. Session creation and successful event commit together.
- Success 200:
```json
{
  "access_token": "<synthetic JWT>",
  "token_type": "bearer",
  "expires_in": 900,
  "account_id": "11111111-1111-4111-8111-111111111111"
}
```
- account_id is the authenticated customer's account identifier; null for admin. Missing eligible customer account is a configuration failure, not token issue.
- Errors: 400 malformed JSON, 422 schema, 401 invalid credentials, 429 quota (Retry-After), 503 DB failure.
- Logging: no credential, token or body echo. Documented dummy verification for unknown username.

#### 3. POST /api/v1/auth/logout

- Access: authenticated active principal. No body. Revoke only current session; transactional logout audit event.
- Success: 204 no body. Reuse of revoked token on protected route returns 401 (including repeated logout).
- Error: 401 / 503. No arbitrary session identifier supplied by caller.

#### 4. GET /api/v1/accounts/{account_id}

- Access: customer owner. Path account_id UUID. Query constrained by owner_user_id and kind.
- Success 200:
```json
{
  "account_id": "11111111-1111-4111-8111-111111111111",
  "currency": "USD",
  "balance_cents": 10000,
  "status": "active"
}
```
- Errors: 401, 403 for wrong role, 404 for missing or non-owned account (same message), 422 malformed UUID. No treasury or other customer data.

#### 5. GET /api/v1/accounts/{account_id}/transactions?limit=25&before_id=123

- Access: owner only. limit 1–100; optional positive BIGINT before_id for descending journal ID cursor. Cursor does not grant identity or access. Always apply account ownership and account filter.
- Success 200:
```json
{
  "items": [
    {"entry_id": 42, "movement_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
     "kind": "transfer", "delta_cents": -1000, "currency": "USD",
     "created_at": "2026-12-25T00:00:00Z"}
  ],
  "next_before_id": 42
}
```
- Return next_before_id only when further entries exist; otherwise null. No recipient password, username or unrelated ledger state. Same auth/validation errors as account endpoint.

#### 6. POST /api/v1/transfers

- Access: authenticated customer, source account resolved server-side. Required intent header. Request fields:
```json
{
  "recipient_account_id": "22222222-2222-4222-8222-222222222222",
  "amount": "10.00",
  "currency": "USD"
}
```
- Amount syntax: unsigned base-10 digit string with optionally 1 or 2 fractional digits, no scientific notation, whitespace, extra precision or float type. Canonicalize to integer cents; reject zero/max rules. Reject source/client privilege fields via strict DTO.
- Success 201:
```json
{
  "movement_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  "amount_cents": 1000,
  "currency": "USD",
  "status": "posted"
}
```
- Same key and canonical request: return original 201 with replay header true, no new event.
- Errors: 400 malformed body/missing key, 401, 403, 404 invalid/missing eligible recipient (do not expose private metadata), 409 insufficient funds/intent conflict/frozen account, 422 invalid amount, currency or same account, 503 transient failure after bounded retry. Rejected operations never change balances or journal.

#### 7. POST /api/v1/loans

- Access: customer. Required intent header. Request `{"amount":"25.00","currency":"USD"}`. Same monetary validation and canonical intent semantics as transfer.
- Success 201: `{"loan_id":"<UUID>","amount_cents":2500,"currency":"USD","status":"pending"}`.
- The request does not credit funds. Same key/terms returns original creation result (pending at creation); use GET for current status. Conflicting terms return 409. Errors: 400 / 401 / 403 / 409 / 422 / 503.

#### 8. GET /api/v1/loans/{loan_id}

- Access: applicant customer only. Admin reads summarized queue via separate route. Loan lookup joins or filters through trusted account owner.
- Success 200: loan_id, amount_cents, currency, status, requested_at, approved_at (null if pending).
- Errors: 401, 403 wrong role, 404 missing/not owned, 422 invalid UUID, 503.

#### 9. GET /api/v1/admin/loans?status=pending&limit=25&before_id=...

- Access: active administrator. Status allowlist pending/approved (default pending); stable UUID cursor ordered by ID descending (document that this ordering is not chronological); limit 1–100.
- Success 200: items containing loan_id, account_id, amount_cents, currency, status, requested_at, approved_at; next_before_id nullable UUID. No credential/private profile fields.
- 401 / 403 / 422 / 503. This listing is for synthetic approval queue only, no general customer search.

#### 10. POST /api/v1/admin/loans/{loan_id}/approve

- Access: active administrator; no body. Conditional pending-state transition; exactly one treasury disbursement.
- Success 200: `{"loan_id":"<UUID>","status":"approved","movement_id":"<UUID>"}`.
- 401 / 403 / 404 missing / 409 non-pending or insufficient treasury / 422 invalid UUID / 503. No caller-provided amount or account; derive from locked loan. Repeated approval is a 409 conflict while GET admin queue can retrieve current state. It has no second financial effect.

#### 11. GET /api/v1/admin/audit?limit=25&before_id=123

- Access: administrator; limit 1–100, positive integer cursor.
- Success 200: items containing id, request_id, actor_user_id (nullable), action, outcome, target_type, target_id, reason_code, created_at; next_before_id nullable. Never include raw headers, input, JWT secret/key or stack traces.
- Errors: 401 / 403 / 422 / 503.

### 9.4 Uniform errors

```json
{
  "error": {
    "code": "INSUFFICIENT_FUNDS",
    "message": "Transfer cannot be completed.",
    "request_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
  }
}
```

| HTTP | Example safe codes | Meaning |
|---:|---|---|
| 400 | MALFORMED_REQUEST, IDEMPOTENCY_KEY_REQUIRED | Request format/header invalid |
| 401 | INVALID_AUTHENTICATION | Missing, expired, invalid or revoked authentication |
| 403 | FORBIDDEN | Authenticated but role lacks operation permission |
| 404 | RESOURCE_NOT_FOUND | Missing or deliberately concealed non-owned resource; unregistered route |
| 405 | METHOD_NOT_ALLOWED | Known path, unsupported verb |
| 409 | INSUFFICIENT_FUNDS, INTENT_CONFLICT, LOAN_NOT_PENDING, ACCOUNT_UNAVAILABLE | State/business conflict |
| 413 | REQUEST_TOO_LARGE | Body bound exceeded |
| 415 | UNSUPPORTED_MEDIA_TYPE | Body is not supported JSON |
| 422 | INVALID_INPUT | Strict field or domain validation error |
| 429 | RATE_LIMITED | Login quota exhausted; Retry-After header |
| 500 | INTERNAL_ERROR | Unexpected application/DB invariant error, rollback |
| 503 | SERVICE_UNAVAILABLE | Temporary dependency/connection/lock failure after bounded retries |

Validation response must not echo password, token or arbitrary raw user input. Stable codes make tests meaningful. Negative authorization evidence requires both an expected status **and** data/state assertions where applicable.

---

## 10. Threat model and security design

### 10.1 Trust boundaries and assets

| Asset / boundary | Security concern | Control |
|---|---|---|
| Client → API | Forged identity, wrong role, large or malformed requests | Token/role validation, strict DTO, request bounds |
| API → PostgreSQL | Unsafe query construction, account manipulation, race conditions | Parameter binding, limited DB roles, atomic ordered writes and constraints |
| Account ownership | Cross-customer disclosure/modification | Owner-scoped lookups and identity-derived source |
| Admin approval | Untrusted administrator claim or duplicate approval | Trusted server-side role and locked state transition |
| Session credentials | Leakage, stolen or revoked token | Argon2id storage, verified JWT, short expiry, revocation, safe logs |
| Journal and audit | Inconsistent balance, repudiation, sensitive content | Transactional journal/audit, immutable app-level permissions, sanitized projection |
| CI → disposable DB | Unsafe inherited workflow, secrets, accidentally public lab | New limited-permission CI, no external secrets, clean disposable service |
| Future AI boundary | Unauthorized context sent to model or tool | Excluded from MVP; later inspect context before model calls and enforce backend authorization |

### 10.2 STRIDE mapping

| Category | Representative risk | Requirement IDs |
|---|---|---|
| Spoofing | Invalid or revoked authentication is accepted | AUTH-01, AUTH-02 |
| Tampering | Transfer changes state without legitimate funds or intent | INJ-01, TXN-01–06 |
| Repudiation | No attributable record of sensitive outcome | AUDIT-01, TXN-04 |
| Information disclosure | Unauthorized account data, token or internal error exposed | AUTHZ-01, DATA-01, ERR-01 |
| Denial of service | Unbounded login work, request payload or database wait | AVAIL-01 |
| Elevation of privilege | Customer invokes admin operation | AUTH-02, AUTHZ-02 |

### 10.3 Concrete controls

- Use Argon2id with a reviewed configuration and benchmark it on the target machine; start with OWASP's 19 MiB, 2 iterations, parallelism 1 minimum example from its [Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html). Adjust through measurement rather than invent own cryptography.
- Use secure random signing key of at least 32 bytes for the single trusted HS256 service; use pinned algorithm and required claims, validate issuer/audience and exact subject/session binding; no unsigned tokens or header-chosen verification algorithm. No raw tokens or keys in logs. [OWASP REST Security guidance](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).
- Authenticate before privileged operation; authorized owner filtering is performed inside the relevant database query/service. Permissions cannot be overridden by request body.
- Enforce body size while receiving bytes, not only from Content-Length; restrict request parsing/depth where needed; finite DB and request timeouts; bounded list queries; database-backed login quota across workers. Apply a small concurrency cap to limit expensive password verification; no claim of DDoS resistance.
- Keep non-root runtime, no Docker socket mounts, network-isolated PostgreSQL, no host-exposed DB port, API loopback only, generated test-only secrets, no debug server/tracebacks. A network-facing service would require TLS, ingress and production threat review; not part of this lab.
- Run lint, dependency scan with fixed database/tool version recorded, and manual review of query construction, role checks, redaction and high-risk workflow changes. Do not claim exhaustive SQL-injection or dependency-risk coverage from one negative test.
- Report security concerns only against approved local synthetic fixtures. Do not scan or probe PayPal, real banks or any external target.

### 10.4 Optional AI security design (after core)

One authenticated read-only summary endpoint may be designed later. A trusted backend builds a permitted account projection, then a local mock model receives it. Assert on the actual outbound context as well as the final response using synthetic per-user canary values; verify no unrelated account value is present. Unauthorized context must not be sent merely because the resulting model response refuses. An unauthenticated caller is denied before retrieval. Any tool adapter uses the same backend permission system and cannot move money. External model testing, prompt-injection robustness and hosted-provider assessment are separate, optional work with explicit budgets and no real user data.

---

## 11. Test strategy, evidence and release gates

### 11.1 Test pyramid and coverage

| Layer | Coverage | Test design |
|---|---|---|
| Unit | Exact Money conversion, canonical intent hash, permission rules, token claim checks, error mapping and redaction | Deterministic pure tests, injected clock where useful |
| PostgreSQL integration | Migration, FKs/check/unique constraints, roles, locks, rollback, reconciliation | Fresh migrated database; no SQLite or mocked DB substitute for these tests |
| HTTP contract | 11 routes × 4 identities (44 matrix cells), successful and denied flows, errors and pagination | Parameterized pytest using explicit YAML policy; isolated fixture per scenario |
| Concurrency | Full-balance distinct intents, same-intent retry, simultaneous loan approval, opposite-direction transfer | Fixed server worker/pool config; actual network loopback clients synchronized; overlap instrumentation and committed DB assertions |
| Security regression | Expired/wrong-signature/unsupported-algorithm/missing-claim tokens, revoked session, inactive user, non-owner, malformed input, denied admin, missing recipient, forced internal error | Use local synthetic tokens and controlled fault fixtures; response and persisted-state assertions |
| Control sensitivity | Selective in-process tests where a control is temporarily replaced/removed | Run unchanged case → expected measurement → isolated mutation must cause specific assertion failure; do not expose weakened server |
| CI / packaging | Exact route allowlist, migration, tests, dependency review, artifact sanitization | Pinned Actions; least privileges; no secrets or inherited upstream deployment workflows |

### 11.2 Concurrency acceptance examples

| Scenario | Fixture and invariant |
|---|---|
| Full-balance competition | Alice starts at 10,000 cents; 10 distinct intents of 10,000. Exactly one success; nine defined conflicts, no negative balance; two journal entries; total funds conserved |
| Same successful intent | 10 concurrent matching requests for a 1,000-cent transfer with one key. One actual debit/credit; all successful responses share ID; one non-replay, nine replay outcomes |
| Repeated loan approval | Ten simultaneous admin approvals. Exactly one approval, nine conflicts; one treasury debit and borrower credit; exactly one disbursement movement, two journal entries |
| Opposite-direction transfers | Concurrent valid requests from Alice to Bob and Bob to Alice with enough funds; account lock order remains stable; final balances/journals reconcile; record any transient retry |

Repeat at least 20 rounds for the first three (60 trials, 600 concurrent requests target), plus a separate opposite-direction test. Instrument request overlap without weakening the service. A synchronized client barrier alone is not proof of concurrent server execution; record actual overlap or validate with a controlled harness. Report failures honestly; numbers do not prove general distributed scalability.

### 11.3 Route and identity verification

- Enumerate actual framework route map (method and normalized path); fail if missing or unexpected route, including automatic docs/static/catch-all routes.
- Compare to manifest exactly. Every policy row uses known fixture IDs, permitted or denied expectations, and legitimate positive counterpart.
- Exercise representative upstream-excluded paths and wrong methods, verify 404/405 as documented.
- A denial test checks response code and absence of private data; for attempted mutations it also confirms no change to financial state.
- Confirm an allowed actor can perform the operation; an app that denies everyone is not secure by design.
- Treat unexpected 500/503, timeouts, fixture problems, skipped required tests and unexpected redirects as test errors/failures rather than passes.

### 11.4 Baseline and controlled comparison

No upstream vulnerable baseline is required to be run. The project is a fresh implementation and the earlier review is a design input, not proof of remediation in VulnBank. Demonstrate detection sensitivity with at least three temporary control mutations isolated inside test processes (e.g., identity verification, monetary validation, audit emission), and require the appropriate assertions to fail. Do not ship a weakened service. Any future source assessment finding is labeled documented, independently confirmed or unconfirmed.

| Test class | Unmodified Sentinel | Controlled test-only mutation |
|---|---|---|
| Legitimate use | Pass | No requirement to fail |
| Selected targeted regression assertion | Pass | Fails for the specified reason |
| Infrastructure error | Invalid run | Invalid run |

This demonstrates that selected tests have signal; it is not a comprehensive mutation score or claim that all vulnerabilities are covered.

### 11.5 Evidence format

Each result carries run ID, commit SHA, test ID, requirement ID, route/method, fixture version, identity category, expected outcome, actual safe outcome, status (pass/fail/error/skip), sanitized state assertion and duration. Include environment metadata, DB/version, server worker count, and isolation level.

Finding record example (illustrative, not a discovered vulnerability):

| Field | Example |
|---|---|
| Finding | AUTHZ-01 / owner isolation |
| Impact | Other-customer transaction history could expose private financial behavior |
| Severity | Assess from actual data sensitivity and reachable actor; use a stated rationale, not invented CVSS |
| Evidence | Redacted response metadata and fixture-state assertion |
| Root cause | Confirmed code location or unknown |
| Remediation | Owner-scoped query and centralized policy |
| Verification | Positive owner test and negative other-user test; no data leak |
| Residual risk | Untested surfaces explicitly excluded |

Use pytest/JUnit as source of truth; generate JSON/Markdown from result metadata rather than invent a test orchestrator. Count distinct tests, matrix cells, repeat trials and HTTP requests separately. Include denominator of applicable requirements and route-policy cells, remaining known gaps and raw sanitized test output. Do not label this report an OWASP certification.

### 11.6 CI pipeline

1. Checkout with pinned action revision and no persistent credentials.
2. Set up supported Python and locked dependencies; run lint and targeted type checking.
3. Provision isolated PostgreSQL service and migration role, apply Alembic migrations, then run tests using distinct restricted runtime role.
4. Run unit and API/integration tests; ensure route manifest equality and required tests have no skip/error.
5. Run bounded concurrency and selected control-sensitivity tests in the lab; reject unexpected failures.
6. Run dependency check and report review; block unresolved known critical/high issues in directly used core packages unless documented, justified and reviewed.
7. Generate sanitized JUnit and assessment artifacts; no production credentials, external calls, cloud deployment or inherited workflows.

Use a branch-protection rule requiring the security job when remote GitHub configuration is authorized. Remote CI remains unverified until a successful workflow run is actually observed.

---

## 12. Implementation roadmap

### 12.1 Phase plan and gates

Estimated core: **64 planned hours, 72 hours including contingency (allow 64–76 hours)**. Scope deliberately excludes optional AI, dashboards and scanning integrations. Central workload below totals 64 planned working hours plus 8 hours contingency (72 hours). At 5 focused hours/day this is roughly 14–15 study/work days. Estimates assume a working Docker/PostgreSQL environment; stop and revise the plan if prerequisite setup fails. Do not parallelize money features before the schema and auth contracts stabilize.

| Phase | Hours | Work | Exit gate |
|---|---:|---|---|
| 0. Review and lab safety | 4 | Approve this scope/API; pin tool/dependency versions; create isolated Compose config, generated secrets, restricted roles; no unsafe upstream service | Scope signed off; DB/API loopback; documented safe startup |
| 1. Schema, app skeleton and migrations | 9 | Initialize modular structure, typed configuration, app factory, DB/UoW, Alembic migrations, deterministic seed and health | Fresh DB migration and rollback/fixture checks pass; route inventory matches planned registration stage |
| 2. Identity and access | 12 | Argon2id, JWT claims, sessions/logout, rate limits, account/loan owner query policies, error mapping, security headers | Auth/ownership matrix for implemented routes passes; revoked/invalid/role tests meaningful |
| 3. Financial domain | 15 | Money value object, idempotency, balanced journal, treasury, transfer, loan state machine; ordered locks and constraints | Legitimate use, rollback, idempotency, concurrency and reconciliation tests pass against PostgreSQL |
| 4. Data protection and bounded resources | 7 | Audit event schema/projections, failed-auth/denial paths, redaction, actual body cap, pagination/timeout enforcement, permissions review | DATA/AUDIT/AVAIL/ERR tests pass; no internal errors masked as authentication |
| 5. Security verification and CI | 11 | Complete 44-cell matrix, route equality, exclusion checks, test-only control sensitivity, repeated network-level concurrency, dependency review, GitHub workflow | All required tests pass; expected control mutations detected; no errors/skips; sanitized evidence |
| 6. Documentation, release and interview demo | 6 | Reconcile requirements, results, architecture, known limitations, reproducible README and demo walkthrough; review resume claims | Clean reproduction, verified results and reviewer sign-off |
| Contingency | 8 | DB/setup issues, dependency compatibility, concurrency flakiness, fixing uncovered risks | Cut only optional scope; never skip required control verification |
| **Total central estimate** | **72** | **MVP, with contingency** | **Release only after all required gates** |

Optional post-MVP AI extension: 8–12 additional hours for read-only mock-context data isolation and tool-permission policy tests; hosted model evaluation not promised. If the project must fit a 30–40 hour timeline, remove loan workflow and treasury before implementation, revise route count, schema, requirements and matrix accordingly. Do not retain routes without controls.

### 12.2 Suggested implementation order within the phases

1. Write failing requirement/contract tests **before** introducing each new security control.
2. Implement the smallest correct positive workflow with explicit input/output DTOs.
3. Add ownership/role denial and persisted-state checks.
4. Fix any security and transaction failures in the same tracked work item.
5. Run targeted tests, then full mandatory suite before merging.
6. Review SQL and error boundaries, transaction scope, secret handling, migration and documentation.
7. Add evidence report and commit message linking requirement ID.
8. Reproduce from a fresh clone and record measured results.

### 12.3 Git and review practice

- Small feature branches, e.g. `feat/auth-session`, `feat/atomic-transfers`, `test/access-matrix`; one security concern per PR.
- Keep migrations reviewable and avoid destructive resets outside test fixtures.
- Each security fix should include regression coverage and a plain-language impact explanation. Use commit history to distinguish implementation from verification.
- Use GitHub issues with requirement ID, acceptance criteria, test and known risks.
- Review all AI-generated code as normal untrusted code; document productive use of AI assistance without claiming independent authorship for code not understood.

### 12.4 Demonstration sequence

1. Local safe lab startup and route inventory.
2. Authenticate Alice, read her own synthetic account and transfer valid funds.
3. Verify the non-owner and non-admin denial scenarios, with no private output or state change.
4. Demonstrate concurrent transfer and loan approval outcomes with journal reconciliation.
5. Run security regression tests and inspect controlled mutation-detection evidence.
6. Show CI gate and redacted risk/verification report, explicitly identify excluded risks.

---

## 13. Risks, decisions and definition of done

### 13.1 Risk register

| Risk | Impact | Mitigation |
|---|---|---|
| Scope creep into banking/merchant/card/AI features | Missed deadline and untested attack surface | Frozen 11-route allowlist; new route requires updated threat model/matrix/budget |
| False green tests | Misleading security claim | Positive counterpart, data/state assertions, error distinction, selective mutation checks |
| SQLite results confused with PostgreSQL | Unsupported concurrency claim | Re-run real PostgreSQL tests; cite environment for each metric |
| Incorrect DB locking or journal semantics | Money creation, overdraft or duplicate credit | Ordered account locks, conditional updates, unique keys, rollback and separate reconciliation |
| Dependency incompatibility or vulnerabilities | Build failure/security gaps | Locked supported versions, early setup proof, separate contingency, CI review |
| Secret exposure in logs/reports | Privacy and credential compromise | Synthetic data, redaction, projection, output review, no real API keys |
| Application-level journal not tamper-proof | Overclaim accounting/compliance | Clarify DB privilege limits and separate stronger immutability/production review |
| User-session/limiter complexity | Overengineering | Minimal revocation and quotas, no refresh/MFA/external provider; known boundaries documented |
| Tests do not execute concurrently | Race test false negative | Fixed worker/pool settings and overlap instrumentation; repeat network-level scenarios |
| Review and learning time underestimated | Rushed work | 8-hour buffer, remove optional work; do not skip gates |

### 13.2 Definition of done (MVP)

- [ ] Scope approved; explicit 11 routes registered, no forbidden or legacy product surfaces.
- [ ] Isolated loopback service, no external dependencies or real user data.
- [ ] PostgreSQL schema migrations and limited runtime privileges verified.
- [ ] Auth/account/admin policies and session lifecycle complete.
- [ ] All transfer and loan state/journal invariants verified on PostgreSQL.
- [ ] Every required policy cell passes; legitimate cases work and negative outcomes preserve data/state.
- [ ] No required skipped, errored or unexpected failing tests.
- [ ] At least three selected control mutations caught by explicit assertion failure.
- [ ] Repeat concurrency evidence includes environment, denominator, overlap and results.
- [ ] Testable body/quota limits, sanitized errors and audit data verified.
- [ ] Dependency review complete; relevant risks addressed or justified.
- [ ] Clean reproduction from fresh clone; CI workflow observed green once authorized.
- [ ] Reviewer-ready reports list actual results, limitations and original contribution.
- [ ] Resume wording uses only measured outcomes and describes the actual implemented scope.

### 13.3 Expected portfolio deliverables

- Source repository with clear attribution and reviewable commits.
- HLD/LLD, ADRs, threat model, schema migration and offline API contract.
- Security requirements traceability, route matrix and tested controls.
- Sanitized results and independent invariant reconciliation.
- Short reproducible demo and CI evidence.

Potential resume bullets **after implementation and personal reproduction**:

- Designed and implemented a security-hardened financial reference API with verified session lifecycle, owner-scoped authorization, parameterized queries and atomic PostgreSQL transactions.
- Enforced transaction and loan-disbursement integrity using ordered row locks, idempotency and reconciled journals, validating [measured count] concurrent trials.
- Built security regression tests covering [verified routes/identities] and validated the sensitivity of [verified count] controls; enforced required tests in CI.

The strongest interview discussion is the reason for each control, evidence of its effectiveness, and where the guarantees stop. Do not claim that the whole of VulnBank was repaired, that ASVS compliance was certified, or that the service is production-ready.

### 13.4 Final approval decisions

Approve or revise these before implementation:

1. **Product scope**: original API-only security demonstration rather than full upstream fork.
2. **Stack**: FastAPI + PostgreSQL, sync SQLAlchemy/psycopg, pytest, Docker and GitHub Actions.
3. **Financial workflows**: transfers and treasury-funded loan approval; 11 routes total.
4. **Security lifecycle**: short-lived JWT and DB-backed session revocation; no public registration/recovery.
5. **Effort**: 72-hour central core estimate; optional AI after the MVP.
6. **Safety**: isolated local lab and synthetic data only; no internet-facing deployment or external target scanning.

---

## References and standards

- [Commando-X/vuln-bank, inspected commit](https://github.com/Commando-X/vuln-bank/commit/125e85931916686a02cd564092caf7f8001c513f): upstream educational reference and scope discussion.
- [OWASP Application Security Verification Standard 5.0.0](https://github.com/OWASP/ASVS): selected verification requirements; use the stable 5.0.0 release in implementation.
- [OWASP Authorization Testing Automation Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Testing_Automation.html): route/role policy matrix approach.
- [OWASP Password Storage Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html): reviewed password KDF guidance.
- [OWASP REST Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html): authentication, tokens and REST security.
- [PostgreSQL 16 — transaction isolation](https://www.postgresql.org/docs/16/transaction-iso.html) and [explicit locking](https://www.postgresql.org/docs/16/explicit-locking.html): concurrency rationale and locking tradeoffs.
- [FastAPI dependency injection](https://fastapi.tiangolo.com/tutorial/dependencies/): explicit shared security dependencies.
- [SQLAlchemy 2.0 session transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html): transaction demarcation and session lifecycle.
- [ZAP API Scan](https://www.zaproxy.org/docs/docker/api-scan/) and [Schemathesis](https://schemathesis.readthedocs.io/en/stable/): comparisons with established assessment and API testing tools.
- Prior Sentinel prototype local evidence: `Sentinel/docs/RESULTS.md` and `Sentinel/docs/UPSTREAM_REVIEW.md` in the previously delivered project archive. Historical results are explicitly not results from the proposed new implementation.

**End of planning report. Implementation remains gated on approval.**
