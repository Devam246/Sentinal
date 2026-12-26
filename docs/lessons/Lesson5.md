# Lesson 5 · One loan, one disbursement

## 1. Learning Objectives

Predict the result of competing approvals, trace the trusted source of each field, prove the money invariant and recover from an ambiguous commit. Use the [runbook](../../README.md#synthetic-loans) with synthetic data only.

## 2. Problem Statement

Alice submits a USD 25 request. Her browser times out. Two administrators later see the same queue item. These are two different repetition problems. A creation retry has no known loan ID yet. Approval already has a durable identity. Without coordination Alice could receive two loans or two credits. Similar races occur when redeeming a coupon or releasing a warehouse reservation. This lab stops at funding. No debt servicing, interest or real credit decision exists.

## 3. Computer Science Fundamentals

A finite state machine has states, events and guards. A guard is a predicate required for an edge. Pending accepts approval only with valid funds and eligible accounts. Approved has no outgoing edge. A rejected attempt leaves the prior state intact.

Atomicity means all writes in one attempt commit together. Isolation determines which competing changes a worker can observe. Two atomic transactions could both decide on stale data. A row lock serializes the decision on a given loan. A separate treasury lock serializes different loans spending shared funds. Thread locks would cover only one process.

Integer cents avoid binary rounding. For amount x, treasury T and borrower B the result is (T−x,B+x). Summing cancels x. Check T ≥ x and B ≤ maximum−x before posting. Conservation alone misses a credit sent to the wrong borrower, so verify the two signed legs against the actual loan.

## 4. System Design and Architecture

```mermaid
sequenceDiagram
    participant C as Customer
    participant API as FastAPI and services
    participant DB as PostgreSQL
    participant A as Administrator
    C->>API: Amount, currency and intent key
    API->>DB: Reserve, lock owned account, insert pending, complete and audit
    DB-->>API: Commit
    API-->>C: 201 creation snapshot
    A->>API: Empty POST with loan ID
    API->>DB: Lock loan then ordered accounts
    API->>DB: Post balances, movement, entries, state and audit
    DB-->>API: Deferred checks and commit
    API-->>A: 200 with movement ID
```

Both callers cross an untrusted HTTP boundary. The server resolves sessions and roles, then applies separate policies. The runtime database principal can change balances and approval fields within restricted grants. Migration owner and read-only verifier have separate jobs. Each worker can use the same protocol. The single treasury limits parallel disbursements. Short transactions and bounded waits limit contention costs.

## 5. Architectural Decisions and Trade-offs

| Decision | Reason and alternative |
|---|---|
| Key scoped by actor and operation | Allows repeat applications with distinct keys. Deduplicating by amount would collapse independent decisions. |
| Explicit pending guard under lock | Gives predictable conflicts. A conditional update first could claim the row too, but absence and terminal state would need disambiguation. |
| Read Committed plus ordered locks | The affected rows are known. Predicate-wide limits across many loans could need a separate locked aggregate or serializable transactions with retries. |
| Shared posting function | Transfers and funding require the same balance checks and two legs. Keeping borrower selection in loans.py prevents a generic payment endpoint from accepting privileged terms. |
| Transactional audit | An audit outage aborts a success. An asynchronous external sink would need durable handoff and deduplication. Neither is necessary locally. |
| Chronological keyset queue | Uses the existing status/time/UUID index. An ID-only order would be simpler but random UUIDs do not encode request time. Pages are live views. |

## 6. Codebase Walkthrough

Paths below start at src/sentinel unless stated otherwise.

1. main.py create_app registers loan_router from api/loans.py. api/middleware.py InputBounds counts actual bytes and rejects any approval body and unexpected query fields. api/identity.py principal_dependency resolves the session. domain/access.py require_customer and require_admin reject the wrong role.
2. LoanInput permits only amount and USD. api/financial.py intent_terms validates a single key and calls domain/money.py parse_cents. domain/finance.py require_amount also guards service calls against booleans and out-of-range integers. FinancialError carries a code for handle_financial.
3. application/loans.py submit builds an Intent. Its create closure uses application/financial.py reserve. A successful insert owns the key. On conflict existing compares the typed-term hash and retrieves a matching Receipt. For a new key the account comes from owner_user_id, the insert relies on the pending default, complete binds the result, and success appends a loan-targeted event. Created always represents the 201 snapshot. retrieve joins through owner and Detail limits the live response.
4. queue projects Item rows including nullable movement_id using an outer join. Queue carries a next cursor. Fetching one extra row distinguishes a full last page from a page with successors. Lookup of the cursor timestamp ignores mutable status. audit_page selects only Event fields and returns AuditPage with descending integer cursors.
5. Follow an empty administrator POST for Alice's loan. approve calls run with the fund closure. It selects status, account_id and requested_cents FOR UPDATE. Missing gives 404. The following statements use only locked terms.

```python
require_pending(loan.status)
mid = post(session, actor, loan.account_id, loan.requested_cents, loan_id=loan_id)
```

post derives treasury by kind, orders account locks by UUID, checks active borrower and bounds, then conditionally updates both balances. Treasury moves from 100,000,000 to 99,997,500 and Alice from 10,000 to 12,500. post inserts one loan_disbursement and two journal entries and returns the movement UUID. fund then requires exactly one matching update.

```python
session.execute(
    update(loans)
    .where(loans.c.id == loan_id, loans.c.status == "pending")
    .values(status="approved", approved_by=actor, approved_at=func.clock_timestamp())
    .returning(loans.c.id)
).scalar_one()
```

success records actor, request ID and loan. persistence/database.py unit_of_work commits on successful exit. Only then does the router return Approved. application/transfers.py execute calls the same post without loan_id and resolves a customer source instead.

## 7. Internals and Under-the-Hood Behavior

A synchronous handler can wait on a database socket while another worker runs. PostgreSQL keeps multiple row versions. At Read Committed, a waiting locking read can see the winner's updated version when the lock releases. After rollback the waiter can still see pending. Insertion into a unique index can wait on an uncommitted intent. The separate lookup gets a fresh statement snapshot. [Isolation details](https://www.postgresql.org/docs/16/transaction-iso.html)

migrations/versions/0001_schema.py installs posted, funded, balanced, completed and immutable_result. A movement may temporarily precede its matching state change. Deferred checks validate the final transaction. UNIQUE on movements.loan_id supplies the upper bound of one. Funding checks require at least one for approved rows. Revision 0002_pending.py upgrade adds check_creation. Its WHEN tests the inserted state immediately and schedules pending_at_creation to raise 23514 at constraint time for an invalid start. Downgrade drops the trigger before the function. Existing rows are untouched.

run retries one known deadlock, serialization abort or lock timeout with a fresh session and jitter. An interrupted commit could already be durable. resolve_uncertain reads a keyed creation result. Approval has no client key and returns OUTCOME_UNKNOWN. Inspect the exact ID before retrying. A still-pending observation can race an ongoing commit.

## 8. Security Analysis

OWASP API1 object authorization requires owner predicates even for random UUIDs. Concealed gives an unrelated customer the missing-object response. API5 function authorization prevents customer use of the queue, audit and approval. API3 property authorization motivates rejecting caller-supplied account IDs and approval amounts. A valid admin can still intentionally approve any pending synthetic request. There is no dual sign-off. User rows are read separately from account locks. Concurrent privileged identity changes and database-owner tampering are outside these guarantees.

## 9. Testing and Debugging

Run the [disposable PostgreSQL suite](../../README.md#initialize-persistence-and-run-postgresql-tests). M5 recorded 64 host and 119 integration passes. tests/integration/test_loans.py test_lifecycle compares receipt and live state. test_policy checks the error shape and absence of private data. test_ineligible exercises a treasury one cent short, capacity, frozen and inactive borrowers. test_audit_rollback installs a deferred failure and verifies reversal even after the last SQL write. test_approval_acknowledgement simulates both commit outcomes, without simulating a real network fault.

test_competing uses financial_lab.py race to wait for two actual database lock waiters. Each of 20 ten-client approval rounds produced one success and nine conflicts. Creation produced nine replays per round. test_competing_distinct_loans proves a single remaining payment cannot fund two borrowers in the observed race. state checks balances, actor, targets and counts alongside persistence/reconcile.py reconcile. test_terminal_state and test_db_rejects_direct_approval exercise SQL directly. When debugging inspect SQLSTATE and the affected loan, signed deltas and request ID on isolated data. Never infer rollback from a 500 alone.

## 10. Interview Preparation

### Fundamentals

1. **What is a state invariant?** A condition true at every committed boundary, such as exactly one movement per approved loan. **Follow-up — Can it be temporarily false?** Yes, deferred constraints allow intermediate writes.

2. **What is idempotence?** Repeating an operation leaves the same intended effect as doing it once. **Follow-up — Must status codes match?** No. Repeated approval returns 409 while preserving the funded state.

3. **Why cents?** Integer addition is exact within bounds and USD has two fractional digits. **Follow-up — Can a JSON float be rounded safely here?** The contract rejects it to avoid ambiguous conversion.

4. **What is a transaction?** A database unit whose changes commit or roll back together. **Follow-up — Does this include HTTP delivery?** No. Delivery can fail after commit.

5. **What is a lock waiter?** A backend blocked by an incompatible lock owned by another transaction. **Follow-up — Can ordinary readers proceed?** MVCC usually allows them to see the previous committed row.

6. **What is a deadlock?** Transactions wait cyclically for each other's resources. **Follow-up — Why sort UUIDs?** A strictly increasing order excludes cycles involving only those ordered locks.

7. **What does a foreign key prove?** The referenced row exists. It does not validate the business relationship by itself. **Follow-up — What checks the amount?** The movement posting trigger checks the linked loan.

8. **Why two entries?** Each movement records both the decrease and increase so conservation is checkable. **Follow-up — Is zero sum sufficient?** Wrong accounts could still sum to zero.

9. **What is a cursor?** A boundary for fetching the next ordered subset without counting discarded rows. **Follow-up — Why two sort columns?** Timestamps can tie, and a unique ID breaks ties.

10. **What is an ambiguous commit?** The client loses confirmation after the server may have committed. **Follow-up — Why avoid a new key?** It represents a separate authorized intent.

### Sentinel implementation

11. **Where is ownership enforced?** retrieve joins accounts and filters by verified user ID. A guessed ID is insufficient. **Follow-up — Does an administrator bypass it?** Administrators use the separate queue.

12. **Why replay pending?** Created describes the original request result, which remains stable for retries. **Follow-up — How is current status obtained?** Use the owner detail endpoint.

13. **Where is the approval amount sourced?** fund reads requested_cents under the loan lock. No body model carries it. **Follow-up — Can runtime update it?** Column grants exclude that field.

14. **Why does post take loan_id?** It identifies the disbursement and selects a treasury source while keeping shared balance logic. **Follow-up — Who supplies it?** Only the authorized approval service passes the locked loan reference.

15. **Why add revision 0002?** Valid final funding alone allowed direct insertion in terminal state. The insertion event captures that history. **Follow-up — Why preserve 0001?** Existing deployments need a forward upgrade.

### Engineering scenarios

16. **Two approvals arrive together. Who wins?** The first successful lock holder funds. A later holder sees approved and conflicts. **Follow-up — What if the first rolls back?** Another attempt can fund the pending row.

17. **Two loans compete for 2500 cents. What serializes them?** The shared treasury lock forces the second funds check to observe the committed debit. **Follow-up — Would loan locking alone suffice?** Different loan rows would not conflict.

18. **The audit fails at commit. What persists?** The entire attempt aborts, including both entries and the status update. **Follow-up — How would you verify?** Query all affected tables on another connection.

19. **The queue changes while paging. What helps?** Seek by the immutable pair even after the anchor leaves pending. **Follow-up — Does this freeze the list?** No. A consistent export needs a snapshot.

20. **Approval returns 503. What next?** Inspect the exact loan and movement, then retry only that ID if appropriate. Row locking still guards a late winner. **Follow-up — How can you test ambiguity?** Interrupt confirmation after both actual commit and intentional rollback.

## 11. Hands-on Exercises

1. Trace a one-cent shortage and identify the last executed read.
2. In disposable tests give two pending loans the same timestamp. Verify stable pagination.
3. Add a test that reuses one key across transfer and request scopes and reconciles both.
4. Sketch the wait graph for two approvals and an opposite-direction transfer.

## 12. Revision Notes

A guard decides whether a transition is legal. An intent identifies one creation. A journal records signed effects. Remember to check both uniqueness and existence. Common mistakes include trusting a selected row from a stale queue, treating a receipt as live state and conflating retry with a new command. In interviews explain why the loan lock and treasury lock protect different invariants.

## 13. Further Reading

- [PostgreSQL row locking and deadlocks](https://www.postgresql.org/docs/16/explicit-locking.html)
- [PostgreSQL trigger timing](https://www.postgresql.org/docs/16/sql-createtrigger.html)
- [SQLAlchemy transaction management](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html)
- [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0x11-t10/)
