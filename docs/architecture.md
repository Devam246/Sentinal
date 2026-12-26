# Sentinel architecture

[API](api.md) · [ER diagram and storage contract](database.md) · [Threat model](security.md) · [Evaluation](benchmark.md)

## High-level design

A single FastAPI process serves a local synthetic customer and administrator API. PostgreSQL owns session state, throttling, monetary state and history. No external financial integration participates in a commit.

```mermaid
flowchart LR
    C[Customer] -->|Loopback HTTP| API
    A[Administrator] -->|Loopback HTTP| API
    subgraph Lab
        API[FastAPI runtime] -->|Restricted SQL| DB[(PostgreSQL 16)]
        Owner[Offline migrator] -->|Schema and seed| DB
        Reader[Verifier] -->|Read-only snapshot| DB
    end
    subgraph Disposable tests
        Client[pytest and HTTPX] --> Server[Local Uvicorn]
        Server --> TestDB[(sentinel_test)]
        Assertions[Independent checks] --> TestDB
    end
```

Compose binds the demo API to 127.0.0.1:8000. Database services have no host port. The isolated integration profile runs migrations and synthetic fixtures on tmpfs. Owner and verifier are separate from runtime. Local operator, environment files and Docker access are trusted. The API has an edge network, so this design does not guarantee outbound isolation.

## Low-level components

```mermaid
flowchart TD
    Factory[main.create_app] --> Bounds[Correlation and InputBounds]
    Bounds --> Router[Identity, transfer and loan routers]
    Router --> Principal[principal_dependency]
    Principal --> Auth[access.authenticate]
    Router --> Services[Application use cases]
    Services --> Rules[Domain guards and money]
    Services --> Shared[financial.run, reserve and post]
    Shared --> Unit[database.unit_of_work]
    Unit --> Tables[SQLAlchemy Core tables]
    Tables --> DB[(PostgreSQL)]
    Auth --> DB
    Verifier[reconcile] --> DB
```

| Component | Responsibility | Boundary |
|---|---|---|
| [Factory](../src/sentinel/main.py) | Validates settings, injects the engine and keys, registers routers and exception handlers | No automatic docs or slash aliases |
| [Transport](../src/sentinel/api) | Byte budget, JSON syntax, schema projection, correlation and error mapping | Caller input stays outside trust decisions |
| [Security](../src/sentinel/security) and [access](../src/sentinel/application/access.py) | Argon2id, quotas, JWT checks, live roles and sessions | No password hashing while holding a login database connection |
| [Domain](../src/sentinel/domain) | Amount, role and transition guards | No framework or database imports |
| [Application](../src/sentinel/application) | Coordinates use cases and explicit SQLAlchemy queries | Each financial attempt owns a fresh session |
| [Persistence](../src/sentinel/persistence) | Engine, tables, provisioning, reconciliation | Schema ownership reserved for migrations |

The application layer uses direct bound SQLAlchemy expressions. There is no generic repository interface. Authorization predicates live beside reads. Stored grants, uniqueness and triggers independently restrict invalid writes.

## Identity and read sequence

```mermaid
sequenceDiagram
    participant C as Client
    participant S as Sentinel
    participant P as PostgreSQL
    C->>S: Login
    S->>P: Consume quotas and commit
    S->>P: Fetch credential record
    S->>S: Verify Argon2id after releasing connection
    S->>P: Recheck identity, create session and audit
    P-->>S: Commit
    S-->>C: Access token and account reference
    C->>S: Read with bearer token
    S->>S: Verify signature and required claims
    S->>P: Resolve active session and database role
    S->>P: Owner-filtered read
    S-->>C: Projected result or concealed 404
```

Logout marks that session revoked. Requests admitted before revocation can finish. Application code rechecks active customer eligibility for posting, without locking user administration rows.

## Financial write sequence

```mermaid
sequenceDiagram
    participant C as Caller
    participant S as Service
    participant P as PostgreSQL
    C->>S: Authorized command
    alt Transfer or loan request
        S->>P: Reserve actor, operation and key
        P-->>S: New reservation or existing result
    else Administrator approval
        S->>P: Lock loan and require pending
    end
    opt New command
        alt Request only
            S->>P: Lock owned account and insert pending loan
        else Transfer or disbursement
            S->>P: Lock accounts by ascending UUID
            S->>P: Guarded balances, movement and two journal legs
        end
        S->>P: Complete intent or transition loan, append success audit
    end
    S->>P: Commit with deferred checks
    P-->>S: Confirm or abort
    S-->>C: Receipt, conflict or safe failure
```

A replay returns a stored creation result without posting again. A mismatched fingerprint aborts. Approval locks the existing loan before reading its terms. A loan has at most one linked movement and approved rows cannot reopen. Different loans contend on treasury. The ordered protocol reduces cycles across shared accounts. It cannot promise universal deadlock freedom.

## Decision records

These are implemented decisions. Numbers refer to [the original proposal](../Sentinal_Report.md#42-architecture-decision-records-adrs).

| ADR | Decision and consequence |
|---|---|
| 001 and 007 | One fresh, API-only monolith. A single transaction can cover both legs. No inherited dashboard or legacy route compatibility. |
| 002 and 005 | PostgreSQL 16 plus restricted roles and deferred constraints. Tests require real PostgreSQL. No distributed coordinator. |
| 003 | Integer USD cents. One currency and fixed limits avoid ambiguous scale. FX and lending economics are outside scope. |
| 004 | HS256 access token plus a live session lookup. Revocation costs a database read. An unavailable database blocks protected work. |
| 006 | A Python policy table replaces the proposed YAML file. Standard pytest parameterization avoids a parser dependency. |
| 008 | Successful intents persist per actor and operation. A second independent payment needs a fresh key. Storage grows over time. |
| 009 | JUnit reduced to JSON and Markdown. Aggregate reports protect diagnostics but lose case-level details. |
| 010 | Read Committed with ascending UUID locks and guarded updates. Contended accounts limit throughput. |
| 011 | Administrative queue uses descending request time and UUID plus exact loan lookup. This replaces random UUID-only ordering and supports recovery after uncertain commits. |

## Limits and future work

The demo assumes one account per customer, one treasury and no concurrent user-administration workflow. Repeated history sums during commit warrant testing on longer ledgers. Proposed work includes per-case evidence, stronger integration sensitivity checks, queueing measurements and explicit identity-change semantics before any administrative expansion. No production deployment, real money handling, repayment, external identity system or security certification is implied.
