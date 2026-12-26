# Lesson 1 — What does a healthy backend actually prove?

**Milestone 1 · Engineering foundation**  
Read with [the setup guide](../../README.md) and [verification record](../../DEVELOPMENT_STATUS.md). The executable example is a single GET /health endpoint in a local FastAPI service. This lesson describes the M1 snapshot. [Lesson 2](Lesson2.md) adds persistent identities and the database schema without adding business endpoints. [Lesson 3](Lesson3.md) expands the route inventory to five and adds required JWT and limiter keys. The M1 examples below describe the earlier two-secret startup.

## 1. Learning Objectives

After this lesson you should be able to draw the path from a local socket to PostgreSQL, explain how dependency injection separates wiring from HTTP policy, predict the result of a database outage, and defend the difference between an automated test and a live observation. You should also be able to reason about connection capacity, explain why a secret can leak through an exception, and reproduce the evidence without displaying credentials.

## 2. Problem Statement

Imagine the API process starts at 09:00. At 09:01 the database restarts. At 09:02 a monitoring client asks whether the service can answer a database-backed request. A hardcoded success response would still be green. A client that interpreted this as proof of availability could send work to an instance unable to complete it.

There are three separate questions. Is the process alive? Is PostgreSQL accepting connections? Can the application use its own restricted identity to execute a query? A crashed API answers none of them. A running API with a database authentication problem can answer the first while failing the third. Sentinel tests the third with SELECT 1. This is a point-in-time readiness observation.

Production traffic managers can stop directing work to unready instances. Restarting every live API instance during a shared database outage can instead amplify the outage by making them all reconnect. Sentinel has no traffic manager. You play that role by observing responses during an isolated restart.

The second problem is trustworthy diagnosis. A developer needs to associate a rejected request with a log event. A caller should never need database hostnames, credentials or SQL exception text to report an incident. We separate the information useful to both parties, a request identifier and a broad outcome, from internal details.

## 3. Computer Science Fundamentals

### Processes, memory and scheduling

A program is stored instructions. A process is a running instance with an address space, open file descriptors and operating-system scheduling state. Uvicorn and PostgreSQL run in separate containers. A Python variable cannot directly inspect the database's memory. Communication crosses a socket boundary. A thread is a schedulable execution path sharing process memory. A blocked thread waiting for database bytes occupies a worker slot even while using very little CPU.

An event loop tracks work that can proceed while other work waits. An async function can yield execution at an await. Calling a blocking database driver directly on that loop would delay unrelated requests. Sentinel uses an async middleware and a regular def health endpoint. FastAPI can dispatch that synchronous endpoint to a worker. SQLAlchemy then performs blocking I/O there. This design still needs bounds because workers and database connections are finite. [FastAPI concurrency guide](https://fastapi.tiangolo.com/async/)

### From bytes to a response

An IP address selects a network destination. A TCP port identifies a listening endpoint there. The kernel tracks a TCP byte stream, while HTTP supplies meaning such as a method, path, headers and response status. In this lab the client connects to 127.0.0.1 port 8000. Docker forwards the connection to port 8000 inside the API container. The server listens on all interfaces inside that namespace. Only loopback is published on the host. These are two separate decisions. [Docker port publishing](https://docs.docker.com/engine/network/port-publishing/)

The name db resolves on the private Compose network. Inside the API container, 127.0.0.1 belongs to the API container itself. It would usually point to the wrong destination for PostgreSQL. A network namespace gives a process its own view of interfaces and routes. Containers also isolate files and process views. Docker Desktop runs Linux containers via a Linux environment on Windows.

### SQL, transactions and connection pools

A relational database stores data in tables and executes SQL statements. SELECT 1 computes one constant without requiring a table. It still requires a working database session. It cannot discover a missing accounts table. SQLAlchemy's Engine coordinates a driver and pool. A checked-out Connection is a temporary handle to a database session. Establishing a new physical session costs socket setup, authentication and server resources. A pool can lend an existing session to a later request.

In this implementation a connection is acquired with a context manager. A SELECT can cause a transaction to begin implicitly. On context exit, outstanding transactional state is cleaned up and a reusable connection can return to the pool. There is no financial commit. A broken connection may instead be discarded. A pool of five means up to five concurrent checkouts per engine with overflow disabled. It does not mean startup opens five connections. [SQLAlchemy pooling](https://docs.sqlalchemy.org/en/20/core/pooling.html)

### Configuration, types and reproducibility

Environment variables arrive as strings. Writing an int annotation documents an expectation. The Settings model converts and validates input at runtime. Mypy checks compatible uses of types before execution. Neither tool can prove that a configured password is valid at the server. A live query supplies additional evidence.

A dependency range expresses what upgrades may be considered. A lock file records the selected versions and artifacts. The resolver also considers transitive packages pulled in by direct dependencies. A locked sync refuses an outdated resolution. Container digests identify selected images independently of movable tags. This improves repeatability but creates a responsibility to review security updates. [uv locking and syncing](https://docs.astral.sh/uv/concepts/projects/sync/)

## 4. System Design and Architecture

```mermaid
flowchart LR
    C[Local caller] -->|Loopback HTTP| U[Uvicorn]
    subgraph API[Non-root API container]
        U --> M[Correlation and errors]
        M --> H[FastAPI health route]
        H --> P[Injected probe]
        P --> E[SQLAlchemy pool and psycopg]
        M --> L[JSON application log]
    end
    subgraph Private[Private database network]
        D[(PostgreSQL 16)]
    end
    E -->|Runtime login| D
    D --> V[Named data volume]
```

The client controls the incoming bytes. The API chooses its own request ID and its own constant query. A second boundary separates the API identity from the PostgreSQL bootstrap administrator. A third exists between application memory and durable output such as logs. A private network reduces exposure but cannot replace database privileges.

The factory is the composition root, meaning the one place that knows how to assemble concrete collaborators. During startup it creates the engine and passes a zero-argument callable to the router. During a request the router decides which HTTP result corresponds to a boolean. The persistence module knows how to query PostgreSQL without knowing HTTP status codes.

```mermaid
sequenceDiagram
    participant C as Client
    participant M as Middleware
    participant H as Health handler
    participant P as Pool and driver
    participant D as PostgreSQL
    C->>M: GET /health
    M->>M: Assign UUID
    M->>H: Dispatch
    H->>P: Invoke probe
    P->>D: SELECT 1
    alt Query successful
        D-->>P: Scalar 1
        P-->>H: True
        H-->>M: 200 status ok
    else Database unavailable
        P-->>H: False
        H-->>M: Handled 503
    end
    M->>M: Set headers and log safe fields
    M-->>C: JSON and request ID
```

Scalability is bounded by threads and pooled connections. Reliability comes from releasing resources and distinguishing unavailable dependencies from healthy ones. Maintainability comes from testing the HTTP contract without requiring a database for every case. The single database remains a shared failure point.

## 5. Architectural Decisions and Trade-offs

| Decision | Reason and cost | When another choice wins |
|---|---|---|
| Modular monolith | One deployable process keeps control flow easy to inspect. All features share its failure domain. | Independent deployment and ownership requirements can justify services later. |
| Factory with callable probe | Tests can replace a single behavior. Startup wiring is slightly more explicit. | An interface becomes useful if a dependency acquires several related operations. |
| Synchronous driver | Straight-line SQL is approachable. Waiting occupies a worker. | Measure worker saturation before adopting a fully asynchronous database path. |
| Real PostgreSQL | Exercises the intended driver, network and role model. Requires container startup. | Pure policy tests can inject a probe and run without database infrastructure. |
| One readiness endpoint | Tests the dependency the future API needs. Each request consumes database capacity. | Production orchestrators may require a separate cheap liveness check and probe rate controls. |
| One non-owner runtime login | Limits schema capabilities. Bootstrap credentials still exist in the DB environment. | Managed secrets, rotation and separate migration identities suit longer-lived deployments. |
| Restricted logs | Four fields are easy to audit. Several root causes produce the same status. | Add reviewed internal categories when operational diagnosis demands them. |
| Alembic scaffold only | Establishes revision discovery without inventing business tables. M1 had no upgrade runner. | M2 now supplies revision 0001 and a migration connection. |

## 6. Codebase Walkthrough

### Provisioning and startup

- `pyproject.toml` declares runtime and development requirements, Ruff rules, pytest discovery and strict mypy targets. `uv.lock` records the resolution. The container installs only runtime dependencies. `.python-version` selects the 3.12 line.
- `scripts/init_env.py` reads no credentials. It creates a root .env exclusively and writes two independently generated 32-byte random values as hex. Exclusive creation rejects a second invocation. POSIX creation mode requests owner-only access. Windows permissions depend on the directory ACL. `.env.example` documents variable names without usable values.
- `compose.yaml` passes POSTGRES_PASSWORD only to db. Both services receive SENTINEL_DB_PASSWORD because PostgreSQL must provision the login and the API must use it. `docker/init.sql` obtains the value through psql and quotes it as a literal. It creates sentinel_runtime, revokes public database privileges on sentinel and grants CONNECT to the runtime role. The image processes this script when initializing an empty data directory.
- `Dockerfile` builds a locked virtual environment, copies src, sets the import path, switches to UID 10001 and launches Uvicorn with a factory reference. `.dockerignore` keeps unrelated files out of the build context. The Compose API filesystem is read-only and Linux capabilities are dropped.
- `alembic.ini` locates migrations. `migrations/env.py` accepts an explicitly supplied Connection, configures Alembic and runs migrations in its transaction context. Without that supplied object it refuses to run. `migrations/script.py.mako` is the Alembic revision template. M2 added revision 0001.
- `.github/workflows/foundation.yml` defines read-only checkout, locked installation, lint, format, types, revision discovery and tests. [Lesson 9](Lesson9.md) adds runtime advisory and sanitized evidence gates. A local pass does not establish that a hosted runner has succeeded.

### Application code

In `src/sentinel/config.py`, Settings subclasses BaseSettings. The environment prefix maps db_port to SENTINEL_DB_PORT. For example,

```python
db_port: int = Field(default=5432, ge=1, le=65535)
```

The lower and upper limits reject impossible destination ports. load_settings() converts configuration validation failures to a generic startup error. SecretStr masks ordinary model representations. The generated-password format is checked separately. The application reads injected environment values, never a file selected by the caller.

In `src/sentinel/main.py`, create_app accepts an optional probe and returns a FastAPI application. The normal path builds a URL object so that connection fields remain separate. It then binds the engine once.

```python
probe = partial(check_database, engine)
```

partial supplies the first argument ahead of time. The router can now call probe() without knowing that an engine exists. Test injection occurs in Python code only. An HTTP parameter cannot select the fake probe. The nested lifespan function yields while the app is active and disposes the engine during shutdown. The factory disables public schema and docs paths, disables slash redirects, installs middleware and handlers, then explicitly includes the health router.

In `src/sentinel/persistence/database.py`, build_engine receives a URL, timeout and pool size. It returns an Engine with zero overflow, bounded pool and connection waits, server statement and lock settings, and hidden SQL parameters. check_database receives that engine and returns a boolean.

```python
with engine.connect() as connection:
    result: object = connection.scalar(text("SELECT 1"))
    return result == 1
```

The object annotation forces callers to reason about a dynamically typed scalar. Comparing against the expected constant yields a bool. SQLAlchemyError produces False. This broad database category can include misconfiguration. A persistent 503 merits investigation even if the server is running.

In `src/sentinel/api/health.py`, health_router accepts the callable and returns an APIRouter. Its nested health method raises HTTPException with status 503 on a false result and otherwise returns the typed success dictionary. The HTTP translation lives here.

In `src/sentinel/api/errors.py`, handle_http maps validation failures, known HTTP exceptions and unexpected cases. error_response builds the fixed code, message and request_id envelope. Unknown status codes currently map to 500. Extend the table before adding future endpoints. The 405 path preserves Allow so a client can discover the permitted method.

In `src/sentinel/api/middleware.py`, correlate receives a Request and downstream callable. It assigns a UUID, awaits dispatch, converts unexpected pre-response exceptions to 500, writes safe headers, logs status and returns the response. Logging uses the registered route template. An unmatched path produces a null route instead of the caller's input. The package __init__.py files mark module boundaries without startup side effects.

### Trace one real failure

During the final database stop, a GET reached correlate, which generated `8f6a4428-3f1a-48a5-9691-51aa8945ff40`. The database probe failed. The handler raised 503 and the error mapper returned SERVICE_UNAVAILABLE. The header and body contained the same ID. The next successful observation after recovery used a different ID. We cannot tell from the safe response alone whether the failure happened at connection acquisition or query execution.

## 7. Internals and Under-the-Hood Behavior

Uvicorn parses HTTP bytes into ASGI events. ASGI is the calling convention between the server and Python application. The scope describes a connection, receive provides incoming events, and send emits outgoing events. FastAPI builds higher-level request and response objects. A router matches a path and method before invoking an endpoint. A path mismatch leads to 404, while a recognized path with an unsupported method leads to 405.

A worker executing health requests a connection from the pool. When no connection is idle and the pool can still grow, psycopg establishes a PostgreSQL session. PostgreSQL authenticates the login, processes the statement and returns one row. The scalar method takes the first column of the first row. A constant query needs neither a table scan nor an index lookup. This explains why the endpoint works before migrations.

The default pool timeout is three seconds in Sentinel. With five occupied connections a sixth checkout can wait for a return and can time out. A connection attempt has its own timeout. The server statement limit is 3000 milliseconds by default and its lock wait limit is 1000 milliseconds. These limits cover different phases. Adding them mechanically does not give a guaranteed end-to-end response deadline. DNS, scheduling and stalled communication also matter. Four workers with separate default engines could check out 4 × 5 = 20 connections. Reserve additional server capacity for administrative work before increasing worker count.

After PostgreSQL restarts, an idle pooled socket can be stale. An attempted query can fail before the pool replaces that connection. An optional pre-ping checks a connection when borrowing it but adds work and cannot protect against a failure occurring later. The readiness statement itself performs a round trip, so this implementation avoids a second routine ping.

## 8. Security Analysis

| Threat | Implemented defense | Remaining exposure |
|---|---|---|
| Unnecessary discoverable endpoints | Explicit registration and disabled public docs, schema and redirects | Route hiding cannot enforce permissions on a registered endpoint |
| Caller-controlled log content | Server UUID, registered route template, fixed JSON keys, disabled Uvicorn access logs | Other server or platform diagnostics require their own review |
| Password disclosure | Generated values, excluded build context and Git paths, masked configuration and fixed public errors | The local file and Docker environment are readable to sufficiently privileged users |
| Excessive database power | Separate runtime login and no published DB port | A compromised API can use whatever permissions the runtime role has |
| Resource consumption | Fixed pool maximum and bounded database waits | There is no general inbound rate limit or total request deadline |
| Supply-chain drift | Locked packages, pinned images and CI action revisions | Pins need review and updates. Compatibility checks do not audit vulnerabilities |

These concerns relate to OWASP API4 resource consumption, API8 security misconfiguration and API9 inventory management. Treat the mapping as a design aid. No compliance evaluation was performed. [OWASP API Security](https://owasp.org/API-Security/) and [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)

A server-generated UUID is a correlation label. Anyone who knows it still has no permission to access private records. A second subtlety is that an error handler can only choose a new HTTP status before a response starts. A later streaming failure would need separate telemetry. This milestone serves small JSON responses.

## 9. Testing and Debugging

Run the commands in the [README](../../README.md). The final repeated local pytest run with warnings promoted to errors produced **21 passed in 7.73 seconds**. That duration measures one test invocation on this machine. It is not a latency benchmark.

In `tests/test_foundation.py`, environment gives each test a random synthetic value and clears optional overrides. pytest restores prior variables after the test. anyio_backend selects asyncio. api_client enters the app lifespan and sends requests through HTTPX ASGITransport. This exercises application dispatch without a listening TCP server.

| Tests | Count | What they establish and where evidence stops |
|---|---:|---|
| test_invalid_settings_fail_closed | 8 | Rejected settings prevent app creation. No proof of credential strength. |
| test_secret_repr | 1 | The model representation excludes the clear value. Explicit extraction remains possible. |
| test_inventory_and_headers | 1 | Actual included route, offline schema, response, security headers and fresh ID. Depends on the locked FastAPI router representation. |
| test_unregistered | 7 | Listed excluded paths return 404 without redirect. Route inspection complements these samples. |
| test_wrong_method | 1 | POST receives 405 and Allow GET. Other methods are outside this specific test. |
| test_database_failure | 1 | Injected False maps to safe 503. No network is involved. |
| test_redacted_exception_and_log | 1 | A marker placed in headers, query and exception stays out of the response and captured application log. It does not exercise every logger. |
| test_real_engine_closed_loopback_port | 1 | A bound, non-listening loopback port exercises the actual driver failure path. Successful PostgreSQL access requires separate evidence. |

The live Compose run supplied that missing evidence. GET /health returned 200. Stopping only the database produced 503. Restarting it restored 200. POST /health returned 405. The setup also returned 404 for /docs, /redoc, /openapi.json, /health/ and /api/v1/transfers.

**Debugging order.** If the client reports connection refused, check docker compose ps and API startup before debugging SQL. If HTTP 503 arrives, the API responded. Check database readiness, service name and whether the persistent volume was initialized with different credentials. Avoid printing configuration values. If 500 occurs, reproduce with a synthetic probe and inspect the request ID. If CI disagrees with local results, compare the lock, Python version, OS and test environment. Never weaken an assertion to hide an infrastructure problem.

## 10. Interview Preparation

### Conceptual questions

1. **What is a process?** A process is an execution environment containing memory, handles and scheduling state. Separate API and database processes exchange messages instead of sharing Python objects. **Follow-up — Can threads share a pool?** Threads in one process can use a thread-safe engine. A checked-out connection should remain scoped to one operation.

2. **What distinguishes a port from an IP address?** The address selects a network destination and the port identifies a transport endpoint there. This is why two servers can use different ports on one host. **Follow-up — Can two containers both listen on 8000?** Yes, independent network namespaces permit that. Publishing both to the same host address and port would conflict.

3. **Why does HTTP need framing if TCP delivers data reliably?** TCP provides ordered bytes. Application protocols must define where requests and responses end because individual reads can split or combine messages. **Follow-up — Who handles that here?** Uvicorn parses HTTP before FastAPI sees the request.

4. **What is middleware?** It wraps downstream request processing so cross-cutting behavior can run once around many handlers. Sentinel assigns an ID before routing and sets headers afterward. **Follow-up — Can it recover every failure?** No. A crash or already-started response limits what can be changed.

5. **How does dependency injection improve testing?** A caller supplies a capability rather than forcing a handler to construct it. A false probe deterministically reaches the unavailable branch. **Follow-up — What does that omit?** Driver, network and permission behavior still require live checks.

6. **Why pair runtime validation with static typing?** Static checks catch incompatible operations in inspected code. Runtime validation handles external data whose actual value was unknown during analysis. **Follow-up — Can either verify a DB login?** Only an actual connection attempt demonstrates acceptance.

7. **What does a connection pool optimize?** Reuse amortizes authentication and setup costs across requests. A bound prevents arbitrary connection growth. **Follow-up — What if the pool is too small?** Queueing increases latency even when PostgreSQL has spare capacity. Measure checkout waits before tuning.

8. **What is least privilege?** Grant only the actions required for an identity's current duties. The health probe requires database access without application schema creation. **Follow-up — Why check the public role?** Effective privileges can come from shared grants even without direct grants.

9. **Why distinguish liveness from readiness?** Liveness asks whether the process can make progress. Readiness asks whether it should receive work. **Follow-up — What is the cost of confusing them?** A database outage might trigger pointless application restarts and additional connection attempts.

10. **What does a dependency lock guarantee?** It records a concrete resolution for supported environments and lets installation check consistency against the declaration. **Follow-up — Is locked software safe?** A pinned version may have a known flaw. Review advisories and test upgrades independently.

### Project-specific questions

11. **Why use a factory in Sentinel?** create_app validates configuration at startup, wires a single engine and registers routes explicitly. Independent tests can assemble different probe behavior. **Follow-up — Is every resource isolated per app?** The logger is process-wide. The factory avoids attaching duplicate handlers.

12. **Why is SELECT 1 stronger than checking the DB container state?** It traverses the application driver and runtime identity to obtain a database result. A process status alone cannot validate that path. **Follow-up — Does it prove schema readiness?** No. Add a targeted migration readiness check if the application later depends on specific tables.

13. **Why does the API listen on all container interfaces?** Docker forwards host traffic to the container interface. Binding exclusively to the container's own loopback could prevent that. **Follow-up — What constrains host exposure?** The Compose publication explicitly names 127.0.0.1 and db has no published port.

14. **Why test the actual router and offline schema separately?** A route may exist while excluded from documentation. Checking registered behavior catches a hidden endpoint that a schema-only comparison can miss. **Follow-up — What must change on framework upgrade?** Revalidate how included routers expose effective routes and test duplicate and hidden routes.

15. **Why does the API lack the administrator password?** A future application defect should have limited authority. Separating credentials constrains what a compromised runtime can request. **Follow-up — Who will run migrations?** M2 now supplies sentinel_migrator to Alembic through the offline runner.

### Scenario and system design questions

16. **The database is healthy but the API returns 503. What do you inspect?** Start with the API's network path, runtime login and pool availability. Server readiness can succeed with different credentials. Check whether the volume predates the current generated environment. **Follow-up — Should you delete the volume?** Preserve it. Establish the mismatch and use a controlled credential recovery plan.

17. **Five workers each use a pool of five. PostgreSQL permits only twenty application sessions. What happens?** Potential demand reaches 25. Under load some attempts can fail even if every worker respects its local limit. **Follow-up — What would you change?** Budget connections globally, leave operational headroom, reduce per-worker demand and measure queueing.

18. **An exception contains a secret. How would you test containment?** Use a fresh synthetic marker, trigger a controlled failure, assert a safe 500 and check both the public body and captured logs. **Follow-up — Why inspect CI output too?** Tracebacks and failed assertion diagnostics can persist outside the application.

19. **A client supplies the same request ID repeatedly. How should the service respond?** Generate a fresh identifier for each arrival. Otherwise unrelated requests can be mixed in diagnostics. **Follow-up — Would a request ID prevent duplicate payments?** No. A future intent key represents a business command across multiple requests.

20. **A database restart leaves one failed request after recovery. Is the design broken?** A cached connection can refer to an invalid server session. Verify whether a fresh checkout succeeds and whether stale connections are discarded. **Follow-up — Would you retry all future writes?** No. An acknowledgement can be lost after commit. Future financial commands require durable intent-based recovery.

## 11. Hands-on Exercises

1. Draw the two network paths and label each address, port and identity. Compare with docker compose ps. Explain why 5432/tcp without a host mapping is expected.
2. Add a temporary local test assigning an out-of-range pool size. Predict the startup outcome before running it. Confirm that no password appears in the exception.
3. With a disposable test app, inject a probe that alternates True and False. Assert 200 then 503 and two distinct IDs. Explain why this does not establish database recovery.
4. Repeat the README outage drill in the isolated lab. Record only status and correlation IDs. Restore the database and explain how the result differs from a refused API connection.
5. Calculate the maximum engine checkouts with three processes, a pool of four and zero overflow. Reserve two additional administrative connections. Explain why 14 available sessions would leave no extra margin under those assumptions.

## 12. Revision Notes

- **Readiness** is evidence of a dependency path at an instant. **Liveness** concerns process progress.
- **Engine** owns driver configuration and pooling. **Connection** is a temporary checkout. **Transaction** groups database work.
- **Composition root** is where dependencies are selected. **Middleware** surrounds handler dispatch.
- Remember the complete chain from host loopback through Docker, Uvicorn, FastAPI, worker, pool and PostgreSQL.
- Common mistakes include confusing container loopback with another service, counting schema paths as the entire router, treating pooled connections as permanently valid and assuming masked values are encrypted.
- Interview talking point — explain exactly why the 200 → 503 → 200 observation adds evidence beyond a fake probe and what it still cannot prove.

## 13. Further Reading

- [ASGI HTTP specification](https://asgi.readthedocs.io/en/latest/specs/www.html) for scope and message boundaries.
- [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/) for resource ownership during startup and shutdown.
- [PostgreSQL 16 pg_isready](https://www.postgresql.org/docs/16/app-pg-isready.html) for interpreting server readiness.
- [SQLAlchemy connection management](https://docs.sqlalchemy.org/en/20/core/connections.html) for checkout and implicit transactions.
- [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html) for the revision graph introduced in the next milestone.
- [HTTPX transports](https://www.python-httpx.org/advanced/transports/) for what an in-process ASGI test exercises.
- [pytest monkeypatch](https://docs.pytest.org/en/stable/how-to/monkeypatch.html) for reversible environment changes.
