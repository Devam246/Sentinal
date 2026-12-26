# Lesson 3 — From a password to one customer's journal

[Runbook](../../README.md#identity-and-account-reads) · [Persistence model](../database.md) · [Recorded evidence](../../DEVELOPMENT_STATUS.md)

This milestone includes the owner reads previously assigned to M4. At M3 Sentinel had five routes. [Lesson 4](Lesson4.md) adds the transfer command and shares principal_dependency between routers. Loans remain outside the implementation. The accounts are pre-provisioned synthetic records.

## 1. Learning Objectives

After studying this lesson you should be able to explain why a valid signature alone cannot authorize a read, draw the transactions that make a failed login count without creating a session, predict which failures return 401, 403, 404, 500 or 503, and test revocation with two simultaneous sessions. You should be able to explain why an account ID and a pagination cursor are both untrusted selectors.

## 2. Problem Statement

Alice signs in on two devices. She wants to sign out of one, keep the second working and ensure Bob cannot read her account even if he knows its identifier. Suppose an administrator disables Alice after a token has been issued. Which component learns about that change? What happens if the database cannot answer?

Three questions arise at different times. Login asks whether a claimant knows the credential. Authentication on later requests asks whether the presented session still belongs to a valid identity. Authorization asks whether that identity may perform this operation on this object. An implementation can answer the first two correctly while disclosing another customer's journal.

There is also a resource problem. Password hashing should cost real work. A burst of failed attempts can consume CPU, memory and worker time. If quota consumption and successful login share one transaction, rolling back a rejected login might erase the very attempt the limiter needs to remember. Finally, if a database outage returns 401, investigators and clients may wrongly infer a credential failure. The design must make each of these cases observable without disclosing credentials.

## 3. Computer Science Fundamentals

### Password hashing, salts and memory

A password verifier stores a derived value and enough public parameters to check a later attempt. A salt is fresh random input for one stored hash. It makes independent encodings of the same password differ. The application passes the original password to the library without trimming or changing case. Only the username is normalized, after restricting its alphabet.

The Argon2id library fills and revisits memory as part of deriving the verifier. Sentinel requests 19,456 KiB per operation, two passes and parallelism one. The encoded string includes the variant, parameters, salt and derived value. The salt can be stored with the hash. A signing key has different secrecy requirements. The encoded verifier still needs protection because someone with a copy can test guesses offline. [OWASP password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) and [argon2-cffi API](https://argon2-cffi.readthedocs.io/en/stable/api.html)

A counting semaphore starts with two permits. A verifier takes a permit and returns it on exit, including exceptions. Two simultaneous verifications require about 38 MiB in configured Argon2 work memory per process, plus library and Python overhead. Waiting threads still use worker slots. A process-local semaphore cannot coordinate multiple processes. The PostgreSQL limiter provides a different shared bound.

### Bearer tokens, integrity and expiration

The client sends a token in the Authorization header on each protected HTTP request. Possession is sufficient to present it. An ordinary signed JWT has a header, payload and signature. Base64url is a reversible encoding. The payload must contain no passwords or account balances. HS256 uses a shared secret with HMAC-SHA-256 to authenticate the encoded header and payload. A holder of the signing key can also mint tokens, so this key stays inside a single trust boundary. [RFC 8725](https://www.rfc-editor.org/rfc/rfc8725.html)

| Claim | Sentinel meaning | Failure prevented |
|---|---|---|
| iss | sentinel | Accepting another issuer's token |
| aud | sentinel-api, exactly one string | Using a token meant for another recipient |
| sub | UUID of the user | Ambiguous identity binding |
| jti | UUID of the particular session | Confusing two logins by the same user |
| iat | Integer UTC epoch seconds at issuance | Accepting a future issue time |
| exp | Integer epoch seconds exactly 900 later | Accepting an expired or overlong credential |

At the expiration instant the credential is invalid. The API clock checks token times and PostgreSQL checks session times. This requires synchronized clocks. No refresh credential is issued. A random opaque database-backed token would be simpler for one service. The signed format lets this project exercise issuer, audience and algorithm policy while retaining database revocation. It incurs both token processing and a live database lookup.

### Relational authorization and pagination

An account UUID identifies a row. It does not confer the right to see that row. If Alice asks for account X, the database must match X, Alice's verified user ID and customer kind together. An empty result can mean missing, another owner or treasury. Returning the same 404 makes these outcomes indistinguishable in the public response.

A journal page uses descending entry IDs. After returning IDs 42 and 39, the next query asks for IDs less than 39. It reapplies ownership and account filters. Fetching limit + 1 lets the service decide whether another page exists without counting every row. The compound index on account_id and id supports this access pattern. Identity numbers can have gaps and do not define strict commit order. Separate pages do not share a snapshot.

### Atomic counters and fixed windows

The database clock selects the current minute. The counter key is (scope, digest, window start). A keyed digest separates stored identifiers from raw usernames and addresses. Distinct prefixes separate identity, client and global input domains. A different secret is used for JWTs. A digest remains linkable across windows and is not anonymous.

Consider count = 4 with a limit of 5. Two independent reads could both see 4 and both admit an attempt. A PostgreSQL conflict update performs the increment with the condition count < limit on the conflicting row. One reaches 5 and the other receives no returned row. The transaction commits the consumed counters before hashing. [PostgreSQL INSERT](https://www.postgresql.org/docs/16/sql-insert.html)

## 4. System Design and Architecture

```mermaid
flowchart LR
    C[Local client] --> M[Correlation and body limits]
    M --> R[Strict FastAPI routes]
    R --> L[Login service]
    R --> P[Shared bearer dependency]
    P --> T[JWT validation]
    P --> S[Live session and role]
    S --> O[Customer policy and owner filter]
    L --> Q[Database quota]
    L --> H[Bounded Argon2id]
    L --> A[Session and audit]
    O --> DB[(PostgreSQL)]
    S --> DB
    Q --> DB
    A --> DB
    R --> E[Safe denial handler]
    E --> DB
```

The client controls headers, body, URL and query values. Only the server selects signing keys, credential records and the principal. The API has runtime DB access. The offline migration tool provisions password hashes separately. A different reader login verifies committed state in tests. Operational logs form another data boundary and retain a route template, status, event name and correlation ID.

```mermaid
sequenceDiagram
    participant C as Client
    participant A as API
    participant D as Database
    participant H as Argon2id
    C->>A: JSON credentials
    A->>D: Consume minute counters and commit
    A->>D: Read verifier and release connection
    A->>H: Check actual or dummy hash
    H-->>A: Match or mismatch
    alt Credential accepted
        A->>D: Recheck active identity and hash
        A->>D: Insert session and success audit
        A->>A: Sign token
        A->>D: Commit
        A-->>C: 200 with token
    else Credential denied
        A->>D: Independent sanitized denial event
        A-->>C: Generic 401
    end
    C->>A: GET account with bearer token
    A->>A: Verify signature and claims
    A->>D: Resolve live session and current role
    A->>D: Restrict by owner and account
    A-->>C: Projected account or safe denial
```

The quota transaction must finish before hashing. The credential lookup also releases its connection. This prevents slow verification from monopolizing the database pool. The API repeats the credential-state check afterward because the first lookup can become stale. Already admitted requests may finish after a later revocation. Stronger cancellation of in-flight work is outside this design.

## 5. Architectural Decisions and Trade-offs

| Decision | Reason | Cost or alternative |
|---|---|---|
| Argon2id with a two-slot gate | Bounds concurrent work and uses library-generated salts. | Queued threads can still experience delay. Tune from measurements for a different deployment. |
| Generic denial plus dummy hash | Unknown and wrong credentials follow comparable verification paths and return equal public messages. | Extra work for unknown users. Equal timing is not guaranteed. |
| Signed JWT and stored session | Reject invalid token claims and support immediate rejection of subsequent requests after logout. | Every valid request needs PostgreSQL. An opaque handle simplifies a single-service deployment. |
| Database role on each request | Changes apply without waiting for an old token to expire. | Adds a lookup. Cached roles introduce a staleness policy. |
| Single shared principal dependency | Header parsing, token validation and identity binding behave consistently. | Omitting a dependency on a future route would be dangerous. Route inventory and matrix tests guard this. |
| Customer guard plus SQL ownership | Handles role-level and object-level decisions separately. | History first checks account visibility, then filters the journal again. A more complex join could reduce round trips. |
| Database fixed windows | Atomic and shared without a new service. | Global counter contention, minute-boundary bursts and deliberate lockout remain possible. |
| Success audit inside mutation | A missing required success record prevents a session state change from committing. | Login and logout depend on audit availability. Denial audit failures generate a safe alert while denial stands. |
| Frozen account remains readable | Owners can inspect their records while movement eligibility is restricted. | Transfers and loan disbursements enforce this in M4 and M5. An inactive user cannot authenticate. |

## 6. Codebase Walkthrough

### Secret provisioning and factory

`scripts/init_auth_env.py` uses exclusive creation for .env.auth and .env.customers. Each value comes from token_hex(32). The first file supplies signing and limiter keys to the API. The second supplies demo passwords to the offline tools and local smoke client. Docker and Git exclude both files. Local file permissions and administrator access still matter.

`src/sentinel/config.py` adds two SecretStr settings. load_settings checks the hex encoding, lengths and independence from each other and the runtime database password. Encoding checks do not establish entropy. The generator supplies randomness. `src/sentinel/main.py` decodes each hex string into 32 bytes, registers the identity router and associates the engine with the denial handler. Integration tests can inject their runtime engine. The lifespan disposes only an engine the factory owns.

`src/sentinel/persistence/lab.py` invokes provision_passwords after seed in the same upgrade transaction. The function in `security/passwords.py` accepts the three named synthetic credentials, replaces a disabled marker with a fresh encoding and verifies existing hashes on rerun. A mismatch aborts rather than rotating a credential silently. The upgrade also removes limiter rows older than one day. There is no periodic scheduler.

### HTTP transport

In `src/sentinel/api/middleware.py`, InputBounds consumes ASGI chunks and checks the running byte count before extending its buffer. The limit of 8192 bytes applies even without Content-Length. A small replay callable feeds accepted bytes to FastAPI. The middleware rejects incompatible login media types, unexpected bodies on account/logout routes and unknown or duplicated account query keys. correlate adds safe headers and maps unexpected failures to 500 and operational database failures to 503.

`api/identity.py` contains Strict, Credentials, LoginResult, Account, Entry and Page. The common model rejects extra fields and unintended type coercions. Credentials accepts an ASCII handle of 1–64 characters and an untrimmed password of 1–128 characters. LoginResult returns the bearer value once and hides it from normal model repr. Account and Entry project only approved response fields. Page carries entries and a nullable cursor. A missing customer account is an internal integrity error. Admin login legitimately returns a null account ID.

identity_router closes over the engine and keys. Its current dependency requires a single bearer header and rejects ambiguous credentials. The login handler passes the direct connection address to the service. The logout handler returns an empty 204. Account and history handlers validate the response shape after invoking the use case. No handler accepts a role, source identity or session ID in a command body.

### Login and admission

In `security/quota.py`, window_time obtains the PostgreSQL clock. consume always attempts global, client and normalized identity buckets in that order. Each successful increment has a bounded value. The conflict update includes these argument fragments

```text
set_={"count": windows.c.count + 1},
where=windows.c.count < limit,
```

A failed bucket breaks out of the loop. Limited is raised after the transaction context exits, preserving earlier increments. This is why a sixth rejected attempt in the same window leaves global and client counters at six and the identity counter at five. Retry-After reports seconds to the next minute.

In `security/passwords.py`, matches accepts an encoded verifier or None and a password. Unknown identities use a process-local dummy hash. Only VerifyMismatchError is an ordinary mismatch. A bad stored encoding signals an internal problem. The verification gate is the following context.

```python
with _slots:
    try:
        valid = hasher.verify(_dummy if encoded is None else encoded, password)
    except VerifyMismatchError:
        return False
```

In `application/access.py`, login normalizes the username, consumes quota, reads just the needed credential fields and calls matches outside the database context. It rechecks the user, activity and unchanged hash. For customers it retrieves exactly one account. It generates a fresh UUID and whole-second UTC issue time. The session, success audit and signing operation share a unit of work. The tuple containing token and account ID leaves the function only after commit.

### Protected reads and logout

`security/tokens.py` issue constructs exactly six claims. verify checks token size, ASCII, the pinned algorithm, issuer, strict audience, mandatory claims, exact integer types, 900-second lifetime and UUID fields. It catches PyJWT's InvalidTokenError. Unexpected errors propagate. Extra claims, including role, fail the closed claim contract.

`domain/access.py` defines a frozen Principal and distinct denial categories. require_customer checks the trusted role. `application/access.py` authenticate verifies the token and then joins sessions to users. These are argument fragments from the eligibility query.

```text
users.c.id == actor,
users.c.active,
sessions.c.id == sid,
sessions.c.revoked_at.is_(None),
```

The join supplies the session-user link. Database time also checks issuance and expiration. A missing eligible session raises Unauthenticated. A failed SQL query propagates to the infrastructure handler.

owned_account first enforces the role and then selects only allowed fields using the account ID, principal user ID and customer kind together. history first distinguishes inaccessible accounts from legitimately empty histories. It then reapplies ownership in its journal query and returns at most the requested page size. logout updates only the bound unrevoked session and uses RETURNING to check that a row changed. A repeated attempt cannot create another successful logout event.

audit writes the request UUID, optional trusted actor, action, outcome and safe reason. In `api/errors.py`, handle_denial maps domain categories to safe HTTP codes and writes a separate event. A secondary audit outage emits denial_audit_failed with a request ID. error_response and handle_http avoid echoing raw validation input.

### Complete execution trace

The live `scripts/check_identity.py` run read Alice's synthetic password locally and POSTed to the loopback service. Successful admission produced 200 and a session. The client kept the bearer token in memory. The account and history reads returned 200. The same bearer applied to Bob's ID produced no owner match, so the API returned the exact 404 envelope and wrote an authorization denial. Logout updated one session and inserted its successful event in a single transaction. A final GET still carried the same signed token. The database predicate excluded the revoked session, giving 401 and a separate denial event. The script printed only methods and statuses.

## 7. Internals and Under-the-Hood Behavior

FastAPI resolves the shared dependency before invoking the protected route. Uvicorn supplies the connection address. Proxy headers are disabled in this lab. Synchronous dependencies and handlers run in worker threads while the async middleware receives bytes. Worker threads share the engine. They do not share a mutable SQLAlchemy Session. A pooled connection should be returned before an expensive CPU or memory-bound phase.

On a valid token the database looks up the session by its primary key and joins through user_id. The optimizer can choose a scan for a tiny fixture. The query checks both IDs because a valid UUID alone establishes no relationship. An active user whose role changes is represented by the new role on the next request. A frozen financial account has a different status column entirely.

The logout update includes revoked_at IS NULL. If two requests are admitted while the session is live, one can update first. Under Read Committed the competing update can wait and then find that the row no longer satisfies the condition. The application checks the returned ID before writing success. This is the intended concurrency behavior. The tests demonstrate sequential repeat rejection and separate-session survival, without claiming a simultaneous logout benchmark.

The success path inserts an audit event before commit. If insertion fails, the session change rolls back. On an authorization denial there is no successful state change to preserve. Starting another short transaction gives the denial a chance to survive. If PostgreSQL itself is unavailable, the operational logger is the remaining signal. These records are restricted, not tamper-proof against a database owner.

## 8. Security Analysis

| Threat | Defense and residual risk |
|---|---|
| Credential discovery | Generic 401 and dummy hash for unknown names. Timing differences and deliberate quota exhaustion remain possible. |
| Misused token | Pinned algorithm, exact claims, current session and user checks. A stolen valid bearer remains usable until it expires or is revoked. |
| Broken object-level authorization | Owner-filtered account and journal queries, identical missing and foreign responses. Future routes must apply equivalent checks. |
| Broken function-level authorization | Customer-only policy excludes administrators from customer reads. An administrator has no general customer browsing capability. |
| Resource consumption | Received-byte bound, capped lists, database limits, fixed windows and two hashing slots. These do not guarantee availability under sustained traffic. |
| Sensitive logging | No raw access log, fixed error envelopes, projected audit fields and synthetic canary checks. Debuggers, operator access and external monitoring systems require separate controls. |
| Trust in client state | Input rejects unexpected role and ownership fields. The current database role determines access. Direct database administrators remain trusted. |

The public API returns 401 for an invalid login or invalid session, 403 for an authenticated wrong role and 404 for concealed objects. The 429 status is a quota decision. A malformed credential record or programming defect should surface as 500. An operational database outage maps to 503. An application that always returns 401 could pass a status-only denial test while being completely unusable. Every denial test needs a positive counterpart.

The deployment uses loopback HTTP, synthetic identities and plaintext local secret files. Do not expose it externally. A network-facing design would need transport protection, secret lifecycle management and additional abuse controls. This work addresses selected OWASP API1, API2, API4 and API5 concerns without claiming certification. [OWASP API Security](https://owasp.org/API-Security/) and [OWASP Authentication guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html)

## 9. Testing and Debugging

The [runbook](../../README.md) separates host tests, disposable PostgreSQL tests and the live smoke client. A unit test can isolate a claim rule. An ASGI request verifies routing and response shape. A PostgreSQL query through the independent reader checks what was committed. Only the live client additionally traverses the actual Docker port and Uvicorn process.

| Route | Anonymous | Alice | Bob | Admin |
|---|---:|---:|---:|---:|
| Health | 200 | 200 | 200 | 200 |
| Login with valid submitted credentials | 200 | 200 | 200 | 200 |
| Logout | 401 | 204 | 204 | 204 |
| Alice account | 401 | 200 | 404 | 403 |
| Alice history | 401 | 200 | 404 | 403 |

The login row exercises a public route with valid credentials regardless of the pre-existing header. The account rows hold the target fixed. Each matrix parameter runs several requests, so 20 cells are included in four pytest cases. Do not add 20 again to the pytest count.

- `tests/test_tokens.py` first verifies a valid token, then varies one aspect such as key, algorithm, audience, expiry or claim shape. The algorithm case signs with the same test key under a different algorithm, isolating the allowlist decision.
- `tests/test_inputs.py` checks missing and reused keys, independent salts, invalid verifier handling, input types, unsupported media types, unexpected ownership fields and a chunked body that crosses 8192 bytes.
- `tests/test_foundation.py` compares the actual five method/path pairs and offline schema with the expected inventory while retaining readiness and safe exception cases.
- `tests/integration/test_access.py` uses separate owner, runtime and reader connections. test_matrix checks the whole denial document including the correlation ID. Any additional account data fails equality. test_session_isolation_and_binding exercises a mismatched subject, missing session, expired token, expired database record, repeated header and a second live session.
- test_identity_changes changes the database while retaining the original token, demonstrating disablement, current role evaluation and frozen read access. test_populated_history inserts two balanced test-only records in the isolated cluster, checks pagination, the exact field set and cross-owner denial, then restores the fixture. No application payment operation is involved.
- test_audit_and_enumeration compares wrong and unknown credentials, retrieves events by request ID and searches selected logs and records for synthetic secrets. test_internal_errors forces audit and token failures and checks rollback and distinct 500/503 outcomes. These controlled failures supplement the live readiness test from M1.
- test_failed_attempts_commit remembers how often the password function ran. The sixth attempt stops before hashing. test_other_buckets covers the client and global dimensions. test_concurrent_quota submits ten attempts using eight threads, with five admitted for one identity. Freezing the minute removes accidental rollover while retaining real PostgreSQL writes.

Local evidence was 39 host tests in 8.94 seconds and 55 PostgreSQL integration tests in 8.84 seconds, including the 43 persistence regressions. The smoke sequence returned 200, 200, 200, 404, 204 and 401. All three demo verifiers had distinct Argon2id encodings. The live reader check found four audit outcomes and one revoked session. Generated credentials and JWT-shaped text were absent from inspected API logs. Ten sequential host verifications had a 92.78 ms median. This small sample is not an API latency or throughput target.

For debugging, begin with status and request ID. For 401 check session state and clocks using trusted tooling without pasting the bearer into a public decoder. For 403 inspect the authoritative role. For 404 compare an allowed owner request and confirm the target belongs to that owner. For 429 respect Retry-After. For 500 or 503 investigate application configuration, provisioning, database readiness and the relevant safe operational event before assuming a credential problem.

## 10. Interview Preparation

### Conceptual questions

1. **How do authentication and authorization differ?** Authentication establishes a principal. Authorization checks an action on an object for that principal. **Follow-up — Can Bob have a valid token and still receive 404?** Yes. The account lookup conceals unrelated resources even from authenticated users.

2. **Why salt passwords?** Independent salts cause equal passwords to have different encodings and discourage reuse of precomputed work across identities. **Follow-up — Must the salt be secret?** No. The encoded verifier includes it, while the verifier still needs protection from disclosure.

3. **Why is Argon2id expensive?** Its configured memory and repeated processing make each guess consume resources. **Follow-up — Why cap concurrency?** Legitimate and hostile login attempts both incur cost. Unbounded simultaneous work can consume the application's memory budget.

4. **Is a signed JWT confidential?** Its payload can be decoded without knowing the signing key. The signature authenticates the covered bytes. **Follow-up — What belongs in the payload?** Minimal identifiers and validation metadata. Private profiles and passwords stay outside it.

5. **Why check issuer and audience separately?** Issuer identifies the trusted source. Audience identifies the intended recipient. **Follow-up — Why validate both with one service?** It makes token boundaries explicit and reduces accidental acceptance if keys or deployment contexts overlap.

6. **What is a bearer credential?** The party presenting the token can use its authority while it is valid. **Follow-up — Why avoid query strings?** URLs can enter histories, proxy logs and monitoring records. Sentinel expects a single authorization header.

7. **Why use 404 for inaccessible accounts?** It avoids telling a customer whether another customer's identifier exists. **Follow-up — Does equal status guarantee privacy?** No. Compare body fields, messages and other observable behavior as well.

8. **How does an atomic conditional update help a limiter?** The database coordinates the write and rechecks the threshold on the conflicting row. **Follow-up — What is wrong with counting in a Python dictionary?** Separate processes have independent memory, and restart loses the state.

9. **What is a trust boundary?** It is a place where data moves between actors or components with different authority. **Follow-up — Is a request ID proof of identity?** No. It correlates records and grants no access.

10. **Why can an exception handler be a security control?** It decides what information leaves the service and whether a dependency failure is falsely classified as a denial. **Follow-up — Why avoid returning exception text?** It may contain secrets, SQL or internal topology.

### Project-specific questions

11. **Why use a database session with JWT?** Sentinel can reject a revoked login and read the current role on every protected request. **Follow-up — Could opaque tokens work?** Yes. They simplify this single service but remove the signed-claim learning objective.

12. **Why release the connection before hashing?** Argon2 consumes CPU and memory while a database connection would sit idle. **Follow-up — What can change during the gap?** The user may be deactivated or the verifier changed. The session transaction rechecks both.

13. **How is an empty journal distinguished from another customer's journal?** The owner lookup must succeed before an empty result is legitimate. **Follow-up — Why repeat ownership in the entry query?** It limits the actual data fetch even if earlier validation becomes stale or changes later.

14. **Why does a rejected login leave a committed database change?** Counters and sanitized denial events have independent purposes. Failed credentials must still consume quota. **Follow-up — Does a rejected login create a session?** No. Session creation requires successful credential verification and its own commit.

15. **How can Alice sign out from just one device?** Each login generates a new jti. The update requires both user and session identifiers. **Follow-up — Can Alice send Bob's session ID in the body?** Logout rejects a body and derives the identifier from verified credentials.

### Scenario and system design questions

16. **An admin tries Alice's account endpoint. Should the role override ownership?** No. The approved role matrix grants customer-only access there. **Follow-up — How might support staff get access later?** Define a separately justified, scoped permission with its own projection, audit policy and tests.

17. **The database goes offline after token verification. Should the signed identity be enough?** No. The application cannot establish current role, active state or revocation. **Follow-up — Should the client sign in again?** A 503 indicates a service problem. Retrying credentials cannot restore the database.

18. **An audit insert fails while logging out. What is the resulting state?** The revocation rolls back with the missing success event. The server returns an error, so it must not promise logout succeeded. **Follow-up — What evidence checks this?** The original token still works in the controlled rollback test.

19. **Six login attempts arrive around a minute boundary. Why might all succeed?** Fixed windows reset at a boundary, so the attempts may fall in two independent buckets. **Follow-up — What could smooth the burst?** A sliding window or token bucket adds state and coordination cost. The current lab documents this limit.

20. **How would you demonstrate that access controls work after a role change?** Keep a previously issued token, change the role in the disposable database and repeat the same read. Check the denial and absence of data. **Follow-up — What does this leave untested?** A request already admitted before the change may complete. Stronger cancellation needs a separate consistency design.

## 11. Hands-on Exercises

1. Draw the exact database boundaries for an unknown username and a successful login. Predict which rows survive each path and check the corresponding integration assertions.
2. In the disposable suite, issue two valid sessions for Bob. Revoke one and demonstrate that the second can still read Bob's own account. Assert exact denial bodies for the revoked one.
3. Extend the fixed-clock fixture to advance by one minute. Verify that the next attempt receives a fresh counter and a different window start.
4. Add a test for a valid customer with a missing seeded account in a disposable fixture. Explain why a 500 exposes a configuration failure more accurately than a credential denial.
5. Add a third journal fixture entry and paginate one row at a time. Verify owner scoping on every request and explain why changing a cursor cannot delegate authorization.

## 12. Revision Notes

- **Principal** means the trusted identity admitted for one request. **Session** is a durable login record. **Bearer** describes how the client presents authority.
- A salt separates password encodings. A secret signing key authenticates tokens. The separate HMAC key protects limiter identifiers. Their purposes differ.
- Verify token claims, bind the session to the user, load the role, then constrain the object query. A UUID or cursor is only a selector.
- Remember the distinct commits for quota, successful mutation and rejected-event recording. Never hold an unnecessary connection during hashing.
- Common mistakes include trusting a role claim, logging raw validation input, accepting a foreign account through pagination, failing to count rejected logins or mapping all exceptions to 401.
- For interviews, rehearse the two-device logout, role-change and missing-audit scenarios. Explain both the observed evidence and the remaining in-flight request limitation.

## 13. Further Reading

- [PyJWT API](https://pyjwt.readthedocs.io/en/stable/api.html) for required claims, algorithm restrictions and verification exceptions.
- [RFC 7519](https://www.rfc-editor.org/rfc/rfc7519.html) for JWT claim definitions and NumericDate.
- [RFC 6750](https://www.rfc-editor.org/rfc/rfc6750.html) for bearer credential transport and disclosure risks.
- [OWASP Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html) for access checks and deny-by-default design.
- [FastAPI dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) for shared request dependencies.
- [PostgreSQL transaction isolation](https://www.postgresql.org/docs/16/transaction-iso.html) for concurrent updates under Read Committed.
- [SQLAlchemy session transaction management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html) for explicit commit and rollback boundaries.
