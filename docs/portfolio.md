# Sentinel · portfolio and interview guide

**Project description**

Sentinel is a local financial API and security regression suite built with FastAPI, SQLAlchemy and PostgreSQL. It models synthetic transfers and one-time loan approvals. Tests compare HTTP outcomes with independently queried balances, journal entries and audit events under concurrency and rollback.

## Résumé bullets

- Built an 11-route FastAPI service with Argon2id login, revocable JWT sessions, owner-scoped reads and administrator-only loan approval.
- Implemented integer-cent transfers and treasury disbursements using ordered PostgreSQL row locks, scoped idempotency, balanced journal entries and transactional audits.
- Verified 44 route-and-identity combinations in a local suite of 256 passing tests, including three isolated checks that detected removed domain guards.
- Evaluated 1,200 loopback requests across 120 ten-client trials on PostgreSQL 16. Observed one disbursement per contested approval and zero reconciliation failures, including 200 deliberately aborted requests.

Use [test evidence](verification.md), [benchmark methods](benchmark.md) and the [review verdict](review.md) alongside these claims. The test suite and benchmark are separate runs. Avoid claims of production readiness, independent certification, remote CI success or sustained throughput.

## Contribution boundaries

Project-specific work includes the scoped service, relational schema and integrity triggers, admission policies, transaction protocol, seed data, policy table, isolated regression experiments and reporting. The original specification drew on an earlier prototype and a vulnerable banking application as problem references. No upstream service is required. The measurements come from this PostgreSQL implementation. They do not describe the prototype or certify remediation of another repository.

Reused components include FastAPI and Starlette for HTTP, Pydantic for validation, SQLAlchemy and psycopg for PostgreSQL access, Alembic for revisions, argon2-cffi and PyJWT for established security primitives, pytest and HTTPX for testing, and Docker Compose and GitHub Actions for automation. The application integrates these tools. No original cryptographic algorithm or database engine is claimed.

## Twenty project-specific interview questions

### Architecture and identity

1. **Why one service?** A transfer changes two balances, a movement, journal legs, an intent and an audit in one transaction. A service boundary across those writes would add failure modes without solving an observed scaling requirement.
2. **How are dependencies supplied?** create_app configures an engine and signing material once. Router factories bind them to dependencies and services. Tests can inject a real isolated engine without changing production configuration.
3. **Why combine signed tokens with sessions?** Signature and claim checks validate the presented token. A live database lookup makes logout and role changes visible on subsequent requests. The cost is a database dependency for protected calls.
4. **How are login resources bounded?** PostgreSQL windows cap global, client and normalized identity attempts. Hashing uses a two-slot process semaphore and happens outside a checked-out login connection. Unknown names still trigger dummy verification.
5. **How does Sentinel distinguish role from ownership?** A customer role permits the operation category. SQL also requires that the requested account belong to that principal. Bob gets the same 404 for Alice's loan as for an absent one. Administrator reads use a separate projection.

### Money and consistency

6. **Why reject JSON numbers for money?** A restricted decimal string has explicit scale, avoids floating-point conversion and allows integer-cent limits before any write. The database enforces positive amounts and bounded balances.
7. **What identifies a repeated payment?** Actor, operation and key identify the intent. A digest of canonical typed terms distinguishes an equivalent retry from conflicting instructions. A fresh key authorizes an independent operation.
8. **Why read again after an insert conflict?** A unique index may block while another transaction commits. A later statement at Read Committed obtains a new snapshot that can see the completed intent.
9. **What prevents double spending?** Writers lock the same accounts in ascending UUID order, recheck current balances and conditionally update them. A negative balance would also violate a database constraint. Opposite transfer directions still acquire the same lock order.
10. **Why does approval need two kinds of lock?** A loan lock serializes attempts on that loan. An account lock protects the treasury across different loans. The unique movement link additionally caps disbursements per loan.
11. **Why can a replay show pending after approval?** The receipt describes creation. Its initial state is stable for key replay. The owner detail and administrator exact-ID lookup show current state.
12. **What does a failed audit do?** A financial success audit shares the commit, so even a deferred failure reverses every write. Authorization denial events are separate best-effort records and cannot turn an access refusal into a success.

### Failure, testing and trade-offs

13. **How do you recover from uncertain commit?** A keyed creation can read the original result using a fresh session. If the result remains uncertain, reuse the same terms and key. An approval caller inspects the original loan ID and movement. Never infer rollback from lost delivery.
14. **What can a zero-sum journal miss?** Offsetting entries on the wrong accounts or for an incorrect amount still sum to zero. The verifier checks each leg against movement direction and amount and recalculates balances from opening values.
15. **Why 44 cases?** Eleven approved method/path pairs are each exercised as anonymous, Alice, Bob and administrator. Bob acts as non-owner for Alice's resources and as a valid sender for his own commands.
16. **How is a crash distinguished from a secure denial?** Tests require specific status, error envelope, request ID and absence of private fields. Independent reads check financial state. A 500 fails an authorization test even if no data is disclosed.
17. **What do the sensitivity checks prove?** Each direct guard oracle fails when its targeted function is temporarily replaced. This confirms a narrow observation. Verifying that the service invokes each guard would require separate call-site experiments.
18. **How did you verify overlap?** Correctness tests hold an account until PostgreSQL reports two lock waiters. Timed tests avoid that delay and observe simultaneous runtime connection leases. All measured trials reached five leases with ten clients.
19. **What does p95 mean in this experiment?** For 200 observations per scenario, nearest rank selects the 190th sorted duration. Opposite-direction transfers measured 342.306 ms p95. These numbers include loopback and scheduling, exclude setup, and do not establish long-history performance.
20. **What would you prioritize before release?** Bind sanitized per-case evidence to an immutable candidate, add service-level sensitivity checks, review excluded-route handling and observe a hosted run. Profile growing journals before proposing structural performance changes.
