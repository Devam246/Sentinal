# Lesson 4 — Two customers, one balance and a lost reply

[Transfer contract](../../README.md#customer-transfers) · [Schema and ER diagram](../database.md) · [Verification record](../../DEVELOPMENT_STATUS.md)

In this milestone the local API gains exactly one command, POST /api/v1/transfers. The examples use the disposable PostgreSQL fixtures. All numbers are synthetic USD cents unless a decimal string is shown.

## 1. Learning Objectives

After working through this lesson you should be able to predict the interleaving of two competing transfers, distinguish isolation from idempotency, and show where success becomes safe to report. You should be able to draw a wait-for graph, explain the second query after a uniqueness conflict, identify the evidence needed to prove rollback and describe how to recover when a client cannot tell whether a payment committed.

## 2. Problem Statement

Alice has 10,000 cents. Bob has 5,000. Two authenticated requests each want to transfer all of Alice's money. Imagine each worker first reads the balance, checks it in Python and later writes a computed value.

| Time | Worker X | Worker Y |
|---|---|---|
| 1 | Reads 10,000 | |
| 2 | | Reads 10,000 |
| 3 | Checks 10,000 is sufficient | Checks 10,000 is sufficient |
| 4 | Stores zero and credits Bob | |
| 5 | | Stores its previously calculated zero and credits Bob again |

Both stored sender balances are non-negative, yet the repeated credit creates money. The race lives between the check and the use of mutable state. A database constraint that only checks balance >= 0 cannot by itself validate the whole posting.

A different failure needs no concurrency. PostgreSQL commits X, but the connection drops before the caller receives HTTP 201. The caller tries again. If a second payment is affordable, row locking alone will happily serialize both payments. We need to identify which requests mean the same instruction.

Real checkout, wallet and inventory systems encounter both problems. A bank must also explain what happened afterward. We therefore verify the movement, signed journal entries, customer intent and audit attribution in addition to the two balances.

## 3. Computer Science Fundamentals

### Representing money

A decimal fraction such as 0.1 has no finite binary floating-point expansion. Converting a binary approximation to cents after multiplication can make an equality test or truncation wrong. Sentinel accepts a string whose syntax it controls. For "10.5", separate 10 and 5, right-pad the fractional digits to 50 and compute 10 × 100 + 50 = 1050. For "10" the empty fractional part becomes 00. No rounding is needed. A third fractional digit is rejected.

The parser bounds whole digits before integer conversion. A seven-digit whole part is necessary for the upper endpoint 1,000,000.00. A separate range test excludes 1,000,000.01. The allowed maximum payment is 100,000,000 cents. The maximum stored balance is 1,000,000,000,000 cents. Testing destination <= maximum − amount before credit avoids exceeding the business limit. This is distinct from exhausting the physical BIGINT range.

### Atomicity, isolation and durability

A database transaction groups work. Atomicity lets PostgreSQL discard a partial posting. Isolation determines what concurrent work can observe and when writers wait. Consistency depends on the constraints and business logic actually enforced. Durability concerns successful commit surviving a failure under the configured storage guarantees. Disposable tmpfs tests do not establish crash recovery.

For amount x from A to B, the new balances must be A − x and B + x. Their sum is unchanged. The ledger independently represents −x on A and +x on B. Every balance must equal its immutable opening value plus its signed entries. A wrong pair of −24 and +24 conserves money but fails the movement check for a 25-cent instruction. These are separate invariants.

### Snapshots and row locks

A snapshot determines which row versions are visible. At PostgreSQL Read Committed each new statement can observe newly committed work. A plain SELECT is insufficient to reserve a mutable balance. SELECT FOR UPDATE takes row locks held through the transaction boundary. A competitor selecting the same row for update waits. After the first transaction commits, the waiting statement can lock and return the updated row. The second worker now decides using the new balance. Ordinary readers can still read an earlier committed version. [PostgreSQL isolation](https://www.postgresql.org/docs/16/transaction-iso.html)

Deadlock means a cycle of dependencies. If X owns A and waits for B while Y owns B and waits for A, neither can finish. Sentinel orders both account rows by immutable UUID regardless of direction. A worker holding a lower account ID can only wait for a higher one during this acquisition phase. A strictly increasing chain cannot return to its first ID. This argument only covers these account locks under this protocol. Other locks, foreign keys and future writers can introduce different dependencies. [PostgreSQL explicit locking](https://www.postgresql.org/docs/16/explicit-locking.html)

A Python mutex would cover only participants sharing the same process and mutex instance. Separate processes can share PostgreSQL without sharing memory. PostgreSQL already owns the rows, coordinates competing sessions and understands rollback. The thread pool in the tests creates competitors. It never authorizes a debit.

### Unique indexes and command identity

A client creates one opaque key per intended payment. The actual primary key is (actor_user_id, operation, key). Equal amounts can represent two genuine purchases. Conversely, JSON whitespace, field order or decimal formatting can differ for one purchase. We compare canonical typed terms, including the normalized recipient UUID, fixed currency and integer amount. A SHA-256 fingerprint is a compact comparison value. It is neither authentication nor a password verifier.

The unique index coordinates concurrent attempted inserts. At Read Committed, INSERT ON CONFLICT DO NOTHING can wait for a competing transaction and then insert nothing even though its original snapshot did not include the winning row. A subsequent SELECT gets a fresh statement snapshot. This is why reserve and existing are separate operations. A failed winning attempt rolls back its reservation too. [PostgreSQL conflict behavior](https://www.postgresql.org/docs/16/transaction-iso.html)

### Networks and uncertainty

An HTTP request, a database transaction and a client intent have different lifetimes. One intent can cause multiple HTTP requests. One HTTP request can require a second database attempt after a confirmed abort. Posting IDs identify durable effects. Server request IDs identify arrivals. A socket closing establishes that communication ended. It does not establish which side of COMMIT the failure occurred on.

## 4. System Design and Architecture

```mermaid
flowchart TD
    C[Authenticated client] --> M[Body cap and JSON validation]
    M --> R[Transfer router]
    R --> P[Shared session and role policy]
    R --> V[Exact amount and UUID parsing]
    P --> S[Application service]
    V --> S
    S --> I[Reserve intent]
    I -->|Existing| E[Compare terms and read receipt]
    I -->|New| L[Lock both accounts by UUID]
    L --> W[Debit and credit]
    W --> J[Movement and signed entries]
    J --> F[Complete intent and audit]
    F --> D[(PostgreSQL commit checks)]
    E --> H[Return confirmed result]
    D -->|Confirmed| H
    D -->|Acknowledgement missing| U[Resolve intent in fresh session]
```

The client supplies recipient, currency, amount and key. The server derives the actor from the verified session. The application chooses the source account and movement ID. PostgreSQL enforces constraints and serializes writers. A separate read-only verifier checks committed state. Neither caller-provided roles nor source account fields enter the use case.

```mermaid
sequenceDiagram
    participant X as Request X
    participant D as PostgreSQL
    participant Y as Request Y
    X->>D: Insert scoped intent K
    Y->>D: Insert same K, wait for unique index
    X->>D: Lock ordered pair, check funds
    X->>D: Post balances, movement, journal, intent and audit
    X->>D: Commit
    D-->>X: Commit confirmed
    D-->>Y: Conflict, no row inserted
    Y->>D: New SELECT for committed K
    D-->>Y: Fingerprint and original movement
    Note over Y: Return replay or intent conflict
```

If X instead aborts, Y may reserve the key and proceed with its own attempt. A client must keep the original key and terms when the outcome is uncertain. The guarantee is at most one committed effect per retained successful scoped intent. It cannot prevent a client from authorizing another intent with a fresh key.

Hot accounts serialize competing work. Disjoint pairs can usually proceed independently within the connection budget. The five-connection runtime pool and finite waits limit queue growth at the database. The existing full-history balance trigger can increase lock holding time as histories grow. Measure that cost before changing the design.

## 5. Architectural Decisions and Trade-offs

| Decision | Justification | Alternative and when it helps |
|---|---|---|
| String to integer cents | Exact, deterministic and easy to compare for one currency. | Decimal arithmetic with an explicit rounding policy is useful for interest, taxes or other scales. |
| Read Committed with row locks | Every mutable balance needed for this decision is in a known pair. Later statements can resolve committed intents. | Serializable isolation can help with changing sets and aggregate predicates. It still needs retry handling. |
| Unique intent before account locks | A duplicate waits at the unique key without first locking customer balances. Replays work even when the original payment emptied the account. | A separate durable pending reservation requires expiry, takeover and recovery rules. |
| Ordered pair plus conditional updates | The pair protects eligibility and capacity decisions. Conditional predicates and single-row expectations defend the writes. | A conditional update alone can suffice for an isolated counter but leaves multi-row coordination unresolved. |
| One local transaction | PostgreSQL can commit every required artifact together. | External settlement or messaging would introduce distinct delivery and reconciliation problems. Neither is needed here. |
| Bounded transient retries | One fresh attempt can recover a confirmed deadlock or timeout without retrying forever. | Queued work may suit long-running settlement, with extra state and operations. |
| Independent state assertions | A plausible receipt can coexist with bad persistence. | HTTP-only tests are useful for the public contract but cannot count committed debit rows. |

## 6. Codebase Walkthrough

### Request boundary and policy

`src/sentinel/main.py` composes identity_router and transfer_router with the same engine and signing key and registers the shared financial error mapper. In `api/identity.py`, principal_dependency returns a callable that checks a single bearer header and invokes the existing authentication service. Only a verified Principal reaches the transfer workflow. `api/middleware.py` enforces the actual 8 KiB receive limit and JSON media type, and rejects unexpected query inputs. `api/errors.py` builds safe envelopes with a fresh request ID.

In `src/sentinel/api/transfers.py`, TransferInput inherits strict extra-field rejection. The only fields are recipient_account_id, amount and the literal USD currency. Posted projects movement_id, amount_cents, currency and posted status. The nested transfer handler requires exactly one key in the approved 16–128 character alphabet. It parses a hyphenated UUID, checks its canonical shape with case normalization, converts the amount and calls execute. The replay response adds Idempotency-Replayed only when an existing result was resolved.

In `api/financial.py`, intent_terms validates keys and amounts. handle_financial maps FinancialError codes to status and safe text. Missing or invalid keys produce 400. An ineligible recipient is concealed with 404. Business conflicts are 409. Invalid terms or self-payment yield 422. A 503 OUTCOME_UNKNOWN tells the client to reuse the same key. Role and session denials continue through the existing 403 and 401 handlers.

### Money and command values

`src/sentinel/domain/money.py` defines parse_cents. Its regular expression accepts ASCII whole digits with an optional one- or two-digit fraction. The integer arithmetic is short enough to inspect directly.

```python
whole, _, fraction = value.partition(".")
cents = int(whole) * 100 + int(fraction.ljust(2, "0"))
```

The service also verifies integer type and range for direct calls. In `src/sentinel/application/transfers.py`, execute captures the payment terms and builds a frozen Intent with actor, operation, key and fingerprint. M5 moved Intent, Receipt, posting and retry helpers to `src/sentinel/application/financial.py`. Its fingerprint incorporates a version marker to define the comparison format. Altering that format in a future release would require compatibility with retained keys. Receipt is an immutable result with an internal replay flag.

### Reservation and ordered acquisition

reserve issues a PostgreSQL insert with an explicit conflict target and RETURNING. Only the scoped primary-key conflict is a replay candidate. A different constraint failure propagates. existing joins the completed intent to the original transfer, restricts it to the same actor and verifies the fingerprint. Mismatched terms raise INTENT_CONFLICT. A committed conflict without its required result signals an invariant failure.

post resolves source using the trusted principal. The runtime cannot modify account ownership. After rejecting self-transfer, it retrieves both rows in a single ordered locking statement containing

```text
.where(accounts.c.id.in_([source, recipient]))
.order_by(accounts.c.id)
.with_for_update()
```

The result is indexed by ID because lock order is independent of debit direction. The service checks customer kind, owner, account status, active customer identities, sender funds and recipient capacity. Missing, treasury, frozen and inactive recipients share the same safe response. The sender gets a separate availability error. User eligibility is read after account locking. User rows are not themselves locked. A future concurrent administrative status-change service must coordinate with the posting protocol or specify a stronger admission rule.

### Posting and commit

The transfer closure first calls reserve and returns immediately on a matching receipt. For a new command the debit includes this guarded update fragment.

```text
.where(accounts.c.id == source, balance >= cents)
.values(balance_cents=balance - cents)
.returning(accounts.c.id)
```

The credit uses the mirror capacity condition. scalar_one requires exactly one returned row. A surprising missing row becomes an exception rather than a successful partial transfer. The same session inserts the transfer, posts two signed deltas, completes the scoped intent with 201 and inserts an attributable success audit referring to the movement. Replays do not append another financial success record.

In `persistence/database.py`, build_engine explicitly sets READ COMMITTED. unit_of_work opens a fresh session and transaction with a managed lifetime. In execute the return is deliberately outside the context.

```python
with unit_of_work(engine) as session:
    result = post(session, cmd)
    committing = True
return result
```

Context exit runs COMMIT and the deferred checks from `migrations/versions/0001_schema.py`. No helper commits prematurely. If a known transaction abort is reported, run waits 10–50 ms with jitter and retries at most once. resolve_uncertain uses a fresh session to read a potentially completed intent after a lost acknowledgement. It does not send a second debit. If it cannot establish the result, the caller gets an uncertainty response.

### Complete trace

Alice supplies "10.00" for Bob and one new key. Login has already bound Alice to user UUID integer 1. The handler produces 1000 cents. The unique insert reserves Alice's transfer scope. Source resolution yields account 11. The database locks account 11 then 12. Balances move from 10,000 and 5,000 to 9,000 and 6,000. One movement is linked to deltas −1000 and +1000. The intent points to that movement and the audit records Alice, request ID and movement. Deferred checks run before success is returned. A retry with "10" returns the same movement because both representations yield the same cents. Bob using the same key has a separate actor scope.

## 7. Internals and Under-the-Hood Behavior

The ASGI server receives bytes over loopback. FastAPI dispatches the synchronous endpoint to a worker. A session acquires a database connection on demand. While a PostgreSQL backend waits on a row or a transaction ID, the application worker and its checked-out connection remain occupied. They do not need to spin in a Python loop. PostgreSQL wakes waiting work when the relevant lock is released or a timeout or deadlock abort intervenes.

An UPDATE creates a new row version. Earlier committed versions can remain visible to readers according to their snapshots. Intermediate debits are invisible to other ordinary transactions. The session executing the transaction can see its own uncommitted writes, which lets deferred triggers check the final journal and balance together. A transaction rejected at commit can still have executed every INSERT successfully. Identity sequence numbers may have gaps afterward.

| SQLSTATE or observation | Meaning | Response policy |
|---|---|---|
| 40P01 | Deadlock victim | Retry complete attempt once |
| 40001 | Serialization failure | Same bounded retry policy |
| 55P03 | Lock unavailable, including lock timeout | Same policy, then safe 503 |
| 23514 | Constraint rejection | Roll back. Investigate unexpected invariant failure as 500 |
| Lost commit acknowledgement | Commit may already be durable | Look up original result. Otherwise return OUTCOME_UNKNOWN |

A retry uses a new session because a failed transaction cannot continue normally. Sleeping happens after the failed attempt exits so the application does not deliberately retain its locks during backoff. A client-side timeout is not equivalent to a database-reported abort. [PostgreSQL SQLSTATE reference](https://www.postgresql.org/docs/16/errcodes-appendix.html)

## 8. Security Analysis

- **Object authorization.** A forged source would let one customer spend another's balance. Strict input rejects source fields. The service resolves the source from the verified actor and rechecks ownership on the locked account.
- **Privilege misuse.** Administrators cannot use this customer command. Authentication occurs before replay resolution. An intent key alone is insufficient authority to retrieve another customer's receipt.
- **Replay and duplicate effects.** Matching scoped terms resolve to the stored result. Different terms conflict. A client intentionally supplying fresh keys can still make distinct payments. Business velocity limits are a separate concern.
- **Recipient privacy.** The service conceals why a destination is ineligible. A successful transfer necessarily reveals that a supplied recipient was eligible. Balance-cap conflicts can also reveal limited state. No private recipient profile is returned.
- **Integrity and audit.** A success audit is written in the financial transaction. Failure aborts the movement. Authentication and role denial events may persist separately. A rejected financial command creates no successful posting. The database owner remains privileged.
- **Availability.** Contention, historical balance checks and repeated retries occupy resources. Finite pool, lock, statement and retry limits help but are not an end-to-end service guarantee. The MVP retains successful intent records indefinitely. Deleting them without a defined replay horizon would weaken duplicate protection.

These decisions relate to OWASP object authorization, property authorization, resource consumption and sensitive business flows. The tests cover selected controls only. [OWASP API Security Project](https://owasp.org/API-Security/)

## 9. Testing and Debugging

Use the [host and Compose commands](../../README.md#initialize-persistence-and-run-postgresql-tests). Only the disposable database receives successful transfer tests. The live demo smoke check verified readiness and anonymous denial without creating movements.

### Test layers

- `tests/test_money.py` has six valid and nineteen invalid inputs. Cases include one cent, the exact maximum, whitespace, Unicode digits, overprecision and very long input. Transport tests separately reject JSON numbers and booleans.
- `tests/test_foundation.py` checks the six-route inventory. `tests/integration/conftest.py` provides real database logins and shared synthetic credentials. The permission tests use the runtime identity.
- The server fixture in `tests/integration/conftest.py` starts one Uvicorn process context with a background server thread on an ephemeral loopback port. It signs in Alice, Bob and the administrator over HTTP. The runtime pool permits five connections and no overflow. Tests assert the actual database isolation level.
- reset uses the fixture owner and guards the database name before resetting the disposable ledger. check uses the verifier to run independent reconciliation and assert exact balances, movement count, journal cardinality, result references and success audit attribution. `src/sentinel/persistence/reconcile.py` reads one read-only Repeatable Read snapshot. Additional fixture assertions run after requests have settled.
- test_success_and_replay checks canonical equivalence, changed recipient or amount, independent keys and actor scoping. test_full_balance_replay_and_history verifies replay with no remaining funds and opposite signed owner histories. test_funds_rejection_does_not_consume_key shows a previously failed command can succeed after incoming funds.
- test_rejected, test_eligibility and test_wire_contract verify invalid requests, wrong roles, frozen accounts, inactive recipients and ambiguous headers. The response must omit private recipient information. Persisted financial counts remain unchanged.

### Failure experiments

test_database_rejection installs temporary PostgreSQL triggers on the isolated test database. They reject the credit after debit, movement insertion, positive journal leg, intent completion, success audit or the deferred commit check. The test checks the original balances and zero committed effects after each failure. It then removes the trigger and retries that same key successfully. This is stronger than merely observing HTTP 500.

test_retry_aborted_transaction deliberately raises the SQLSTATE for a deadlock or serialization abort at audit insertion. A sequence counts attempts across rollback. The expected result is two attempts and one posting. This tests error handling, not a naturally occurring deadlock. test_lock_timeout holds an actual conflicting account lock through both attempts, observes 503 and verifies a later same-key retry after release.

test_uncertain_commit simulates a driver acknowledgement error after either a real commit or a controlled rollback. The committed branch resolves the receipt. The unresolved branch returns 503 and preserves the original key for a later client retry. This is not a network partition or power-loss experiment.

### Evidence of contention

race obtains an account lock on a separate owner connection. Ten HTTP clients submit requests. A monitoring connection polls pg_stat_activity until at least two active runtime backends are waiting on PostgreSQL locks. The gate then releases. A round fails if overlap is absent. This is more informative than synchronizing only the clients. It does not imply that all ten requests held database connections simultaneously.

| Scenario | Expected per round | Final observation |
|---|---|---|
| Full balance, ten keys | One 201 and nine insufficient-funds conflicts | 20/20 rounds |
| Same key and terms | One posting, nine replay headers, same ID for all | 20/20 rounds |
| Five transfers each way | Ten distinct movements and original final balances | 20/20 rounds |
| Recipient with room for one credit | One 201 and nine balance-limit conflicts | 20/20 rounds |

These 80 rounds account for 800 requests. A separate two-client conflicting-terms race produced one success and one conflict. The final host suite passed 64 tests in 8.58 seconds. The PostgreSQL suite passed 98 tests in 42.40 seconds, including 43 transfer cases. Do not count the requests as additional pytest cases. No financial invariant violation was observed. These durations measure entire test runs with controlled waits, not production latency.

**Debugging sequence.** Start from the request ID and safe error code. Identify whether an intent committed. Compare movement ID, actor, amount and audit target. Check journal directions and per-account equations. Inspect lock wait events and database SQLSTATE if contention was involved. Never log raw authorization headers or blindly generate a new intent to investigate an unknown outcome.

## 10. Interview Preparation

### Conceptual questions

1. **What is a race condition?** Correctness depends on how overlapping events interleave. Two requests may use the same old balance to justify spending. **Follow-up — Would faster code solve it?** It might shrink the timing window. Only coordination removes the invalid interleaving.

2. **Why store cents?** Supported inputs convert to exact integer units. Equality and addition need no floating-point rounding. **Follow-up — Why reject 1.005?** The product has no approved rounding rule for fractional cents.

3. **What is atomicity?** Work within the same transaction becomes durable together or is rolled back. **Follow-up — Does atomicity prevent duplicate requests?** Two independent transactions could each commit correctly. Command identity is still necessary.

4. **What does Read Committed mean?** Each statement can see other commits completed before that statement begins, plus its own transaction's changes. **Follow-up — Can two reads disagree?** Yes. This is why reconciliation uses a stable snapshot.

5. **What does a row lock protect?** It delays incompatible row modifications and locking requests until release. **Follow-up — Does it block all readers?** Ordinary snapshot reads can often use an earlier committed version.

6. **How does a deadlock differ from contention?** Contention can be a one-way wait. Deadlock requires a cycle that cannot resolve without intervention. **Follow-up — How does sorting help?** The same ordered acquisition removes reversed account-lock dependencies.

7. **What is idempotency?** Repeating one command has no additional intended financial effect. **Follow-up — Can HTTP POST provide it?** An application can implement it with a scoped key and a stored outcome.

8. **Why use a unique index instead of checking first?** Two workers can both observe absence. The unique index arbitrates the actual insertion. **Follow-up — What if the first worker aborts?** Its uncommitted reservation disappears and another attempt can succeed.

9. **Why does a balanced journal need two entries?** The debit and credit separately describe the effect on each account. **Follow-up — Is a zero sum sufficient?** Check participant IDs, exact amounts and cardinality as well.

10. **Why is a timeout ambiguous?** The acknowledgement may be lost after durable commit. **Follow-up — What information resolves the uncertainty?** The scoped intent and linked committed movement can establish the outcome.

### Project-specific questions

11. **Where does Sentinel determine the sender?** post resolves the verified principal's customer account. **Follow-up — What happens to a submitted source ID?** Strict input rejects it as an extra field.

12. **Why reserve before checking today's balance?** A valid retry should receive yesterday's receipt even after the original debit emptied the account. **Follow-up — Can an unauthenticated caller replay?** The common session dependency still runs before execution.

13. **Why compare cents and UUID rather than raw JSON?** Different formatting can describe the same instruction. Typed normalization makes these requests equivalent. **Follow-up — How does a changed amount behave?** The stored fingerprint differs and the API returns 409.

14. **Why does execute return after the with block?** Deferred constraints or COMMIT itself can still fail after the final INSERT. **Follow-up — What happens on a success-audit failure?** The whole transaction rolls back, including the reservation.

15. **How is the security audit tied to the movement?** It records the actor, request ID, transfer action and movement target. **Follow-up — Does a replay create another success audit?** No. The original movement and its success event remain unique in the tested workflow.

### Scenario and system design questions

16. **Ten requests each spend Alice's full balance. What happens?** One locked transaction debits the funds. The next sees the committed balance and rejects. **Follow-up — What if all use one key?** Matching requests return one successful resource with replay indications instead.

17. **Two clients use one key with different recipients. Which wins?** The first successful reservation to commit fixes the terms. The competitor reads that result and detects a mismatch. **Follow-up — Does arrival order decide?** Scheduling, locks and aborts can change which transaction commits first.

18. **The database cancels an attempt during audit insertion with 40001. What do you retry?** Start a fresh transaction using the same immutable command and key. Earlier statement effects were aborted. **Follow-up — Why not retry only the audit?** A failed transaction cannot be resumed, and the financial state must be checked again.

19. **A hot account grows to millions of entries. What should be measured?** Measure trigger execution time, journal index reads, lock duration, pool waits and retry rates. **Follow-up — What change might help?** Consider controlled incremental checks with independent historical reconciliation after measuring the integrity trade-off.

20. **A future administrator can deactivate recipients during posting. What is missing?** Current user eligibility is checked after account acquisition but the user rows are not locked. **Follow-up — How should you extend the protocol?** Specify when deactivation takes effect and coordinate all participating writers under one consistent lock order, then test competing administrative and transfer operations.

## 11. Hands-on Exercises

1. Trace two 100-dollar commands against the seed under both possible commit orders. Predict committed intent and journal counts before running the existing full-balance case.
2. Add an invalid amount case for a trailing tab and a valid case for the maximum minus one cent. Verify the distinction between parser acceptance and available funds.
3. In the disposable tests, assert that a replay has a new HTTP request ID but retains the original audit request ID. Explain why both identifiers are useful.
4. Extend the mixed-key race with three identical commands and one different amount. Predict both possible winning terms and verify only one financial effect.
5. Draw a wait-for graph with three accounts. Explain which edges a globally ordered protocol excludes and why a future workflow that locks a loan first needs a broader ordering rule.

## 12. Revision Notes

- **Intent** identifies a requested operation. **Movement** identifies a committed monetary event. **Journal** records its signed effects. **Audit** attributes the action.
- A guarded debit protects funds. Ordered locks coordinate a pair. The unique key coordinates retries. Commit binds the artifacts together. Independent queries verify the result.
- Common mistakes include using float conversion, checking an unlocked balance, ordering by sender instead of immutable ID, treating every uniqueness error as a replay, retrying after ambiguous commit with a fresh key and equating HTTP status with financial correctness.
- Interview talking point — explain why a full-balance retry succeeds even though the current balance is zero. Then contrast this with a distinct key and show the persisted rows that distinguish them.

## 13. Further Reading

- [PostgreSQL 16 SELECT locking clauses](https://www.postgresql.org/docs/16/sql-select.html) for locking scope and wait behavior.
- [PostgreSQL 16 INSERT](https://www.postgresql.org/docs/16/sql-insert.html) for conflict targets and RETURNING.
- [PostgreSQL 16 monitoring](https://www.postgresql.org/docs/16/monitoring-stats.html) for interpreting pg_stat_activity.
- [PostgreSQL deferred constraints](https://www.postgresql.org/docs/16/sql-set-constraints.html) for the difference between immediate and transaction-end checks.
- [SQLAlchemy session transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html) for managed commit and rollback.
- [SQLAlchemy PostgreSQL dialect](https://docs.sqlalchemy.org/en/20/dialects/postgresql.html) for PostgreSQL-specific conflict handling.
