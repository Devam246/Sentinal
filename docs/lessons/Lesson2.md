# Lesson 2 — How PostgreSQL decides whether a financial write can commit

Milestone 2 · [Database reference and ER diagram](../database.md) · [Reproduction steps](../../README.md#initialize-persistence-and-run-postgresql-tests)

## 1. Learning Objectives

By the end, you should be able to reconstruct the nine-table schema from business rules, choose a key and index for a query, predict whether invalid data fails during a statement or at commit, and explain which login is allowed to change each field. You should also be able to demonstrate rollback with a second connection and explain why a balanced ledger alone is insufficient evidence of authorization.

## 2. Problem Statement

Alice starts with 10,000 cents and Bob with 5,000. A fixture describes Alice paying Bob 25 cents. If a process subtracts 25 and crashes, the system could lose 25 cents. If it adds 25 twice, the total grows. A subtler bug records -24 and +24 for a movement of 25. The sum remains zero, yet the receipt and journal disagree.

The solution needs several layers. A transaction controls which changes become visible together. Constraints specify which final states are legal. Database permissions limit which statements the application can issue. Reconciliation checks durable facts independently. In a real service, a software upgrade, operator mistake or interrupted request can invalidate an assumption that was true during development. Database rules continue to apply across application versions using the same database.

At M2 the API exposed only readiness. [Lesson 3](Lesson3.md) adds authentication, authorization and read-only account endpoints. The monetary examples in this lesson come from SQL test fixtures. [Lesson 4](Lesson4.md) adds transfers. [Lesson 5](Lesson5.md) adds approval and revision 0002, which requires insertion in pending state. The 0001 walkthrough below describes the original migration.

## 3. Computer Science Fundamentals

### Model identities before operations

A relation is a set of rows with a defined shape. A primary key identifies one row. A foreign key restricts a reference to an existing parent. A unique constraint excludes duplicate values but can admit multiple nulls under PostgreSQL defaults. A row check evaluates a predicate. Because SQL has an unknown truth value, a check such as amount > 0 alone can accept NULL. Pair it with NOT NULL for required values.

Start with the dependency account ID → owner, currency and opening balance. Storing a username in every journal row would duplicate information and create update anomalies. Instead each entry references an account, which references a user. A movement ID identifies the business event. The pair (movement ID, account ID) identifies one participant's effect. One event has two effects, which explains the separate journal table.

A synthetic customer can have at most one account because owner_user_id is unique. A treasury has no owner. A partial unique index includes only rows whose kind is treasury. A second treasury conflicts on that constant key. An empty table satisfies both uniqueness rules, which is why seed verification checks existence separately. [PostgreSQL constraints](https://www.postgresql.org/docs/16/ddl-constraints.html)

### Exact money and redundant state

Binary floating point represents numbers as a finite sum of powers of two. Many decimal fractions need infinitely many binary digits. Storing cents turns addition and equality into integer operations. BIGINT provides a signed 64-bit representation. Business limits are narrower than its numeric range. A transfer is limited to 100,000,000 cents and a balance to 1,000,000,000,000 cents. Currency checks fix the scale to USD. A future parser must still reject excessive precision before integer conversion.

Let O be the opening amount, B the current amount and J the set of signed entries for one account. Our equation is B = O + sum(J). With no entries SQL SUM returns NULL, so reconciliation uses COALESCE to substitute zero. Summing the equation over all accounts cancels the equal and opposite entries, leaving the original total. The seed total is 100,015,000 cents including treasury. A balanced disbursement shifts part of that total to the borrower.

Storing B duplicates a value we can derive. It makes single-account reads cheap but requires maintenance whenever J changes. This deliberate redundancy is called denormalization. A balanced two-entry journal does not model interest, receivables or a general accounting chart.

### Transactions, visibility and durability

Atomicity means a command's changes commit as a unit or are rolled back. Consistency depends on the rules we actually encoded. Isolation controls concurrent observations. Durability concerns committed changes surviving failure under the database's storage configuration. PostgreSQL uses multiple row versions so another session need not see an uncommitted edit. It records changes in write-ahead logging so recovery can reconstruct committed work. A disposable tmpfs cluster deliberately loses its files when stopped. Passing tests there does not demonstrate crash durability.

Read Committed can use a new snapshot for each statement. Imagine reading balances, then a transfer commits, then reading the journal. Comparing different moments could falsely suggest corruption. A read-only Repeatable Read transaction uses one consistent snapshot for the reconciliation pass. It can be stale by the time the report is displayed. [PostgreSQL isolation](https://www.postgresql.org/docs/16/transaction-iso.html)

### Indexes and cost

A B-tree groups sorted keys into pages. Searching descends through branching pages rather than reading every row. An index on (account_id, id) groups an account's entries and allows a backward scan for a descending page. For a suitable plan, locating a range and reading k results is roughly O(log n + k) index work. Heap visibility checks and disk access also matter. The same index does little for a global search by delta alone.

Indexes cost storage and maintenance on writes. The unique pair (movement_id, account_id) already supports lookups by movement prefix. An additional identical prefix index needs evidence of benefit. A three-row seed may favor a sequential scan. An index being available does not oblige the optimizer to use it.

## 4. System Design and Architecture

```mermaid
flowchart LR
    B[Bootstrap process] -->|Provision logins| D[(Demo PostgreSQL)]
    M[Alembic migrator] -->|DDL and seed| D
    R[API runtime] -->|Restricted operations| D
    V[Verifier] -->|Read-only snapshot| D
    T[Integration pytest] -->|Separate network| P[(Temporary PostgreSQL)]
```

The database authenticates a connection using a PostgreSQL login. The M3 application authenticates synthetic users separately. Alice never connects directly as sentinel_runtime. The admin value in users.role cannot grant PostgreSQL CREATE TABLE. Conversely, a database owner can change data independently of application authorization, which is why the API never receives that login.

The [complete ER diagram](../database.md) shows keys and cardinalities. Users have sessions. Accounts connect users to loans and journal effects. Movements connect source and destination, optionally referencing one loan. Intent records bind a user's command to one successful resource. Audit events describe actions and outcomes. Login windows are independent because an attempted username might be unknown.

```mermaid
sequenceDiagram
    participant Runner
    participant Owner as Migration connection
    participant DB as PostgreSQL
    participant Reader as Verifier connection
    Runner->>Owner: Begin
    Owner->>DB: Apply revision 0001
    Owner->>DB: Insert or validate identities and balances
    Owner->>DB: COMMIT
    DB->>DB: Evaluate pending constraint triggers
    DB-->>Owner: Commit confirmed
    Runner->>Reader: Begin read-only Repeatable Read
    Reader->>DB: Check balances and relationships
    DB-->>Reader: Inconsistent rows if any
    Reader-->>Runner: List of failed categories
```

The reader begins after commit. If reconciliation reports an error, the runner fails but cannot undo a transaction that already committed. Preserve evidence and investigate before making another change.

## 5. Architectural Decisions and Trade-offs

| Decision | Engineering reasoning | Alternative and when to revisit |
|---|---|---|
| SQLAlchemy Core tables | Expose SQL and constraints directly without maintaining a second object hierarchy. | ORM entities become useful if relationships and object lifecycles dominate use cases. |
| Frozen Alembic revision | A fresh installation can replay historical DDL even after models.py changes. | Calling live metadata.create_all inside the revision would silently change history. |
| UUID identifiers and BIGINT event identities | UUIDs work across independent producers. Ordered identity keys make small pagination cursors. | UUID indexes are wider. Sequence numbers can have gaps and do not promise commit order. |
| Restricted grants | Immutable history and opening values survive accidental runtime updates. | A stored-procedure-only financial interface would further constrain writers at greater implementation cost. |
| Deferred checks | A valid posting temporarily lacks entries while statements execute. Waiting for commit permits that sequence. | A full history sum scales with account history. Larger systems may use controlled posting routines plus incremental checks and independent reconciliation. |
| Read-only verifier | Independent SQL can find mistakes shared by application write paths. | A long snapshot can delay cleanup of obsolete row versions. Keep verification sessions short. |
| Real PostgreSQL test service | Exercises native roles, PostgreSQL triggers and SQLSTATE values. | In-memory doubles remain useful for pure logic. SQLite cannot verify this PostgreSQL contract. |

## 6. Codebase Walkthrough

### Configuration and deployment

`scripts/init_db_env.py` creates .env.db exclusively and generates three independent secrets. It takes no arguments. A rerun refuses to replace the file. The original .env still supplies the existing database admin and runtime values. Keep both local. The Compose overlay in `compose.db.yaml` gives the bootstrap job administrative credentials, the migrate job owner and verifier credentials, and the isolated test job a separate disposable administrator password. The tools target in `Dockerfile` includes Alembic and pytest. The runtime target omits development packages.

### Table definitions

In `src/sentinel/persistence/models.py`, metadata collects SQLAlchemy Table objects. uid() builds a UUID primary key with a database default. ref(name, table, ...) builds a UUID foreign key with RESTRICT and explicit nullability. stamp(name) adds a timezone-aware timestamp. currency() supplies a required USD field. These small constructors create fresh columns for each table because a Column belongs to one Table.

- users and sessions separate identity from login lifetime. A session references exactly one user. Its expiration must follow issuance by at most 15 minutes. Once revoked, the terminal trigger prevents reversal.
- accounts pairs owner presence with account kind. opening_cents is fixed for runtime callers. balance_cents can change only within limits and must reconcile at the end.
- loans requires pending rows to have empty approval fields and approved rows to have both fields in chronological order. The queue index starts with status and follows with requested_at and id to resolve ties.
- movements requires distinct endpoints, a positive bounded amount and a loan reference only for disbursement. The unique loan reference excludes a second disbursement.
- journal_entries uses a signed delta. The unique pair stops an accidental second row for the same participant. A deferred membership test excludes an unrelated third account.
- idempotency_records uses actor, operation and opaque key as the composite primary key. Reusing one key for a different actor or operation is allowed. A reservation can exist temporarily with no result. A completed record has status 201 and exactly one operation-compatible result.
- audit_events uses a restricted vocabulary and a paired target type and ID. An unknown login can have no actor. A success must be attributable. A target is polymorphic, so there is no universal target foreign key.
- login_windows keys an attempt counter by dimension, digest and start time. Unknown names need no user row. A nonnegative check alone cannot impose the future quotas.

### Migration and lifecycle

`migrations/env.py` receives an explicit SQLAlchemy Connection from Alembic's configuration. `migrations/versions/0001_schema.py` contains upgrade(), install_rules() and downgrade(). Upgrade creates parent tables before foreign-key dependents. install_rules installs grants and database functions. Downgrade removes dependents first, then removes the remaining functions. The runner permits that backward path only on sentinel_test.

The five trigger functions answer different questions.

1. posted() checks the transfer owner or funding relationship and both signed entries against the declared movement.
2. balanced() identifies the changed account, checks participant membership for inserted journal rows and recalculates the resulting balance.
3. funded() checks that a borrower is a customer account and that an approved loan has an administrator and movement.
4. completed() rereads the intent by its primary key. The original INSERT event may still describe an empty reservation even after a later UPDATE completed it. Rereading the final row is essential.
5. immutable_result() runs before updates. It prevents reopening an approved loan, unrevoking a session or changing a completed intent.

In `src/sentinel/persistence/lab.py`, database(role, testing=...) returns a role-specific engine for a fixed Compose host. provision() creates missing logins and grants permissions. It uses psycopg identifier and literal composition for CREATE ROLE. migrate(conn) checks current_user and supplies the connection to Alembic. seed(conn) inserts stable UUIDs when empty and checks identities and opening amounts on every run. It does not commit or reset current balances. The command entry point owns the transaction.

```python
with database("migrator").begin() as connection:
    migrate(connection)
    seed(connection)
```

Follow the upgrade command from Compose through this block. On an empty database, Alembic creates the schema, version record, rules and grants. The seed creates users with UUID integers 1, 2 and 3 and accounts 11, 12 and 13. At successful context exit the account triggers verify the opening equations. The verifier then reads the committed state. On a repeat run the existing head requires no DDL and stable fixture fields are compared. Drift raises a RuntimeError rather than rewriting history.

### Unit of work and verification

`src/sentinel/persistence/database.py` retains build_engine and check_database from M1. The new unit_of_work(engine) returns a context manager yielding one SQLAlchemy Session.

```python
return sessionmaker(engine, autobegin=False, expire_on_commit=False).begin()
```

The factory's begin creates a new session and transaction. Normal exit commits and closes it. Escaping exceptions cause rollback and closure. Disabling autobegin prevents a later query from implicitly opening another transaction outside the intended boundary. Keeping values after commit does not make them current forever. Each future retry must start fresh.

In `src/sentinel/persistence/reconcile.py`, reconcile(engine) executes its own SQL and returns failed category names. An empty list means these queries found no mismatch. A LEFT JOIN retains accounts with no journal rows. Grouping by movement lets the verifier count signed participants independently. The query that establishes the snapshot is explicit.

```python
conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
```

## 7. Internals and Under-the-Hood Behavior

A SQLAlchemy Session normally acquires a physical connection only when SQL is needed. The driver sends the statement and bound parameters. PostgreSQL parses the command, chooses a plan, checks privileges and applies row rules. Unique indexes coordinate competing insertions, including waiting on relevant uncommitted transactions. A failed SQL statement normally leaves the current transaction unusable until rollback.

A deferred constraint trigger queues work for a later boundary. Consider a 25-cent posting. The movement insert can succeed before either entry exists. The two entries and balance changes follow. At constraint evaluation the movement, journal and balance must agree. SET CONSTRAINTS ALL IMMEDIATE forces pending deferred checks to run while the test still controls the transaction. If a check fails, the entire attempt must roll back. A successful execute or flush alone is insufficient evidence of commit. [PostgreSQL constraint timing](https://www.postgresql.org/docs/16/sql-set-constraints.html)

The balance sum can revisit the same account more than once per transaction. This design deliberately favors direct verification in a small lab. It does not eliminate the need for ordered row locks and a conditional debit in M4. Those controls coordinate decisions made from concurrently changing balances. No concurrency result is claimed here.

## 8. Security Analysis

- **Privilege escalation.** A connected application can only invoke its granted operations. The runtime cannot set the migration role, rewrite users.role or truncate history. A compromised owner is beyond that guarantee.
- **Tampering.** A direct balance update can pass a row range check yet fail at commit because the journal is missing. Conversely, a complete mathematically valid posting could still lack customer permission. Trusted application authorization remains essential.
- **Information disclosure.** The verifier lacks password hash and raw intent key access. The API receives no administrator or migration environment values. Local files and Docker administration remain sensitive. Never print expanded Compose configuration.
- **Replay and repudiation.** Unique scoped keys exclude duplicate reservations. The M4 transfer service compares canonical command terms and inserts the correct success event atomically. A table and an append-only grant cannot prove the event was emitted.
- **Resource exhaustion.** History scans increase write cost and login windows can grow. M3 caps attempts and removes windows older than a day on offline migration runs. Monitor transaction duration and query plans before increasing throughput.

These boundaries support OWASP least privilege and data integrity objectives. There has been no certification or comprehensive security assessment. [OWASP Database Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Database_Security_Cheat_Sheet.html)

## 9. Testing and Debugging

Follow the README's two test commands. Host pytest runs the HTTP foundation suite. The Compose integration job explicitly selects tests/integration, provisions a temporary PostgreSQL cluster, generates test-only role secrets and runs with warnings treated as errors. Running the integration path without its required environment fails. No SQLite substitution occurs.

- In `tests/integration/conftest.py`, engines verifies the test target, exercises upgrade → downgrade → upgrade and seeds twice. db gives a runtime connection that closes without committing positive SQL fixtures. This keeps samples isolated. The migration round trip verifies reversibility on an empty schema, not data-preserving rollback of a deployed system.
- In `test_schema.py`, test_schema_and_seed compares reflected metadata, revision and seed. Autogeneration comparison does not fully inspect triggers and privileges. Explicit negative tests fill that gap.
- test_constraints and test_owner_constraints check SQLSTATE. 23502 means a missing required value, 23503 a foreign-key violation, 23505 uniqueness and 23514 a check failure. 42501 identifies insufficient privilege. The first FK test used a one-hour session, causing 23514 before the FK could fail. Using ten minutes isolated the intended 23503. A separate case verifies the excessive lifetime.
- test_rollback_and_commit forces a failure after an update and independently reconciles. It also commits a session and revocation. test_commit_rejects_incomplete_state verifies the statement executed before commit failed.
- test_transfer_fixture_and_terminal_intent and test_funding_fixture force deferred checks on valid SQL sequences. test_offsetting_wrong_amount demonstrates why a zero sum alone is weak. These fixtures use rollback isolation. They are not network payment tests.
- In `test_lifecycle.py`, the pending loan test observes an uncommitted row from a different login and verifies absence after rollback. The drift test temporarily inserts a customer without an account into the disposable cluster and expects exactly the ownership failure. It removes the fixture in a finally block.

**Observed results.** PostgreSQL 16.16 integration tests passed 43/43 in 2.24 seconds. Host tests passed 21/21 in 9.04 seconds. The demo upgrade and reconciliation succeeded twice. The API returned 200 after startup. Timings are observations from one environment. Neither crash recovery nor simultaneous financial commands were tested.

When debugging, first identify the database and current_user. Then distinguish a statement error from a deferred failure on exit. Read the SQLSTATE rather than matching arbitrary exception text. Roll back before trying more SQL. For unexpected grants inspect effective privileges, including PUBLIC. For startup problems, distinguish an API still starting from a readiness response. Never resolve a password mismatch by deleting a persistent volume.

## 10. Interview Preparation

### Conceptual questions

1. **What does a primary key establish?** It makes every row uniquely addressable and excludes null key values. **Follow-up — Why use a composite key?** One idempotency key has meaning only within an actor and operation, so the three values jointly identify the command.

2. **Why combine a foreign key and a unique constraint?** The FK proves a referenced loan exists. Uniqueness limits the number of movements that can reference it. **Follow-up — Does that require funding?** No. The approved-loan trigger checks the other direction.

3. **Why can a positive-value check admit NULL?** A comparison with NULL evaluates to unknown. A check rejects false. **Follow-up — What closes the gap?** Require NOT NULL as well and test the distinct failure code.

4. **What is normalization?** Store each fact with the entity that determines it so updates need fewer coordinated edits. **Follow-up — Why retain balance_cents?** It avoids summing the entire history on every balance read at the price of extra write-time verification.

5. **Why do cents help?** Integer arithmetic represents the supported unit exactly within range. **Follow-up — Is that enough for multiple currencies?** No. Currency scales, conversion rates and rounding policies would need explicit definitions.

6. **How does a partial unique index work?** Only rows satisfying its predicate participate. All treasury rows share one indexed value. **Follow-up — Can it enforce exactly one?** It permits zero. Seed and reconciliation check existence.

7. **What does atomicity protect?** Other transactions cannot observe only the committed debit of a single transaction that also contains the credit. **Follow-up — Can a wrong amount still commit?** Yes, if the command and all supporting records agree on an incorrect but permitted value.

8. **How does MVCC help readers?** Visibility rules select versions appropriate to a transaction snapshot. A verifier can read committed facts without consuming another transaction's tentative edit. **Follow-up — Why Repeatable Read?** Multiple reconciliation statements must refer to one snapshot.

9. **Why can an identity sequence have gaps?** Allocated numbers need not be returned after an aborted insertion. Concurrent transactions can also finish in another order. **Follow-up — What proves missing history?** Check domain relationships and independent records rather than gaps alone.

10. **Why distinguish flush from commit?** Flush can send pending operations to PostgreSQL. Durability and deferred checks still await commit. **Follow-up — Where should success be returned?** After the transaction context exits successfully.

### Project-specific questions

11. **Why does Sentinel have two kinds of roles?** Application roles identify business permissions. PostgreSQL roles control statements on database objects. **Follow-up — Can an admin customer run DDL?** A users.role value cannot change the API connection's database privileges.

12. **Why freeze revision 0001?** The same revision should recreate the same schema even after future models change. **Follow-up — How do you detect drift?** Compare reflected metadata and add explicit tests for triggers, grants and checks.

13. **How does a reservation become a completed intent?** Insert the scoped key, create the intended resource and fill the result and 201 before commit. **Follow-up — Why reread the intent?** The deferred insert event's original NEW row may still be the empty reservation.

14. **What keeps a rerun from erasing balances?** Seed compares stable fixture attributes and never updates current amounts. **Follow-up — What happens if Alice was renamed?** Validation fails and the surrounding transaction rolls back.

15. **What does the verifier prove?** Its independent queries detect specific persisted inconsistencies in one snapshot. **Follow-up — Can it verify a request fingerprint?** It lacks the original canonical command and hash access. Application tests must establish that property.

### Scenario and system design questions

16. **A posting debits and credits 24 against a movement of 25. What fails?** Global conservation passes, but posted compares both signs and exact amounts against the movement. **Follow-up — What if both entries reference the wrong accounts?** Membership and endpoint checks reject the mismatch.

17. **A developer grants UPDATE on all accounts columns. What changes?** The runtime could alter opening amounts or ownership, undermining assumptions that support reconciliation. **Follow-up — How do you catch it?** Connect as the real runtime and assert a privilege failure on those columns, even for zero affected rows.

18. **Two clients reserve one key simultaneously. What coordinates them?** The composite unique index arbitrates conflicting inserts. An uncommitted competitor can cause a wait. **Follow-up — What happens after a winner commits?** The M4 service reads the stored result in a new statement and compares canonical terms.

19. **A busy account grows to a million entries. What would you measure?** Inspect posting latency, rows visited by the sum, index and heap reads, and transaction lock duration on synthetic data. **Follow-up — How might you scale?** Evaluate incremental checks with a tightly controlled writer while retaining independent full reconciliation.

20. **The connection drops during commit. Can you report rollback?** The server may have committed before the acknowledgement was lost. A transport error alone cannot distinguish outcomes. **Follow-up — What is the recovery plan?** Resolve the original scoped intent using a fresh session, preserve that key for retries and report uncertainty if unresolved. This is implemented for transfers in M4.

## 11. Hands-on Exercises

Use only the disposable integration service. Avoid editing the demo ledger.

1. Add a test for an invalid normalized username. Predict whether the error is a uniqueness or check violation and confirm with SQLSTATE.
2. Write a transaction that inserts a valid pending loan and an unfinished intent. Predict which statement succeeds and which context exit fails. Confirm both rows disappear.
3. Compare EXPLAIN plans for a journal page and a movement lookup. Explain why a small table can favor a sequential scan. Record the actual plan before drawing conclusions.
4. Add a verifier test that reads allowed intent result columns and separately attempts to read the raw key. Explain why the second query needs a new transaction after a failed statement.
5. Compute Alice, Bob and treasury balances after the 25-cent fixture on paper. Change the journal magnitude to 24 in a disposable test and identify which invariants still hold.

## 12. Revision Notes

- **Constraint** means a condition the database enforces. **Invariant** means a property required by the domain. A single constraint rarely captures an entire invariant.
- **Unit of work** groups writes and defines the point at which success is known. **Snapshot** identifies the row versions a reader can see.
- Distinguish authorization, balanced accounting and duplicate prevention. Each answers a different question.
- Common mistakes include a hidden commit, a nullable constraint column, confusing at most one with exactly one, treating a flush as success and using an owner login for runtime tests.
- In interviews trace a 25-cent posting, the 24-cent counterexample, the delayed constraint failure and the verifier's independent calculation. State which parts have only fixture evidence.

## 13. Further Reading

- [PostgreSQL CREATE TRIGGER](https://www.postgresql.org/docs/16/sql-createtrigger.html) for row events and deferred constraint triggers.
- [PostgreSQL GRANT](https://www.postgresql.org/docs/16/sql-grant.html) for table and column permissions.
- [PostgreSQL multicolumn indexes](https://www.postgresql.org/docs/16/indexes-multicolumn.html) for leading keys and access patterns.
- [PostgreSQL write-ahead logging](https://www.postgresql.org/docs/16/wal-intro.html) for durability and recovery.
- [SQLAlchemy session transactions](https://docs.sqlalchemy.org/en/20/orm/session_transaction.html) for context-managed boundaries.
- [Alembic cookbook](https://alembic.sqlalchemy.org/en/latest/cookbook.html) for sharing a connection with migration commands.
