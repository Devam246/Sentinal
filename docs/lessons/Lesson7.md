# Lesson 7 · Evidence for authorization

## 1. Learning Objectives

Build a policy oracle independent of the application, follow an HTTP test into persisted state, and explain why a passing negative test can be misleading. Use [observed totals](../verification.md) and [machine-readable evidence](../verification.json).

## 2. Problem Statement

A customer who knows Alice's loan ID must learn nothing about it. An administrator can review the queue but cannot act as Alice. A status-only test misses a denial body containing a private record. A test that accepts any error also passes if the application simply crashed. Route additions can evade every old test. Sentinel checks coverage and behavior separately.

## 3. Computer Science Fundamentals

A Cartesian product pairs every element from one set with every element of another. Eleven method/path pairs times four identities yield 44 policy cells. Methods matter because reading and creating are different privileges. A test oracle is the expected outcome defined independently of the implementation. Deriving expected status from the same role function would reproduce a mistake in both layers.

A fixture arranges repeatable preconditions and cleanup. A regression test fixes a behavioral expectation over time. Sensitivity testing perturbs a control in isolation and asks whether the expectation notices. A surviving change is evidence of a weak observation or an equivalent mutation. Neither test counts nor mutation counts measure all possible behaviors.

## 4. System Design and Architecture

```mermaid
flowchart TD
    Policy[tests/contract.py] --> Inventory
    Factory --> Inventory
    Policy --> Matrix
    Matrix --> HTTP --> PG[(Disposable PostgreSQL)]
    PG --> Verifier --> JUnit
    Inventory --> JUnit
    Isolated[Pure guard sensitivity] --> JUnit
    JUnit --> Summary[Counts and gate]
```

The application never imports tests. Runtime and verifier use separate connections. The tools stage contains tests while the runtime image copies only source. Raw JUnit stays local because assertion messages can include inputs. Only aggregate output and static requirement labels belong in shared evidence.

## 5. Architectural Decisions and Trade-offs

A small Python table works with pytest parameterization and reviewable Git diffs. Generating expectations from OpenAPI would make undocumented routes self-approving. Exact inventory plus representative excluded-path probes tests registration and routing separately. Loopback HTTP costs more than direct functions but observes real serialization. Pure guard mutations stay in host pytest with no listening service. A larger system might add ephemeral databases per worker. Here shared resets require serial test execution, except for deliberately concurrent clients within a case.

## 6. Codebase Walkthrough

tests/contract.py defines ACTORS and POLICY. A tuple key identifies a route, and positions correspond to anonymous, Alice, Bob and administrator.

```python
("GET", "/api/v1/loans/{loan_id}"): (401, 200, 404, 403),
```

tests/test_foundation.py test_inventory_and_headers enumerates effective registered methods and paths, compares them to the eleven approved pairs and checks schema paths. test_unregistered checks disabled surfaces. tests/integration/test_matrix.py cell resets sentinel_test, clears quota windows and makes a pending Alice loan plus an Alice-to-Bob payment. Using the same key on different operations also exercises scope separation.

```python
@pytest.mark.parametrize("actor", ACTORS)
@pytest.mark.parametrize(("method", "path"), POLICY)
```

Follow Bob's loan GET. test_matrix formats the fixture ID and selects the third expected status. The live server fixture in tests/integration/conftest.py supplies a Bob token. application/loans.py retrieve filters by owner. Concealed becomes a 404 via api/errors.py. The assertion compares the complete envelope with the server's correlation header. It checks absence of private identifiers and fields. The verifier checks balances 9900, 5100 and 100000000, pending status, one movement and two intents. persistence/reconcile.py reconcile independently verifies journal equations. Cleanup runs after yield. For caller-scoped operations Bob instead acts on his own account.

tests/test_sensitivity.py observes_denial catches the designated exception. test_sensitivity runs oracle before replacement, requires the exact assertion failure when one guard returns normally, then runs oracle after restoration. scripts/evidence.py main reads two XML files, classifies each case and rejects duplicate IDs or mismatched required counts. The two summary files are generated before exiting on an unsuccessful gate.

## 7. Internals and Under-the-Hood Behavior

Pytest expands decorators during collection. Fixture scope controls resource lifetime. A module-scoped server avoids repeated startup, while the function fixture resets mutable financial records. Logout uses a fresh session to avoid invalidating a shared actor. A context-managed monkeypatch restores a module binding on exit. Other modules that imported a function directly can retain the old reference. This is why these mutations exercise direct guard assertions only.

JUnit records setup errors separately from assertion failures. A skipped test supplies no execution evidence. A case without failure, error or skip counts as passing. The report checks totals and designated subsets. M9 adds per-function counts in tests/required.json. It cannot prove semantic quality or detect every equal-count substitution.

## 8. Security Analysis

OWASP API1 concerns object scope, API5 concerns function scope. Test both allowed and prohibited paths to distinguish working enforcement from universal rejection. A mutable financial test also needs absence of forbidden effects after a denial. Avoid secret-bearing parameter IDs and publishing raw failure traces. The three isolated controls concern role, monetary lower bound and pending state. They do not measure authentication bypass resistance end to end.

## 9. Testing and Debugging

Run host pytest with --junitxml=reports/host.xml, run the README disposable integration command and copy /tmp/integration.xml from the stopped integration service to reports/integration.xml. Run python scripts/evidence.py. Observed 93 host and 163 integration passes, including 44 policy cases, 29 excluded paths, three sensitivity cases and six repeated races. No failures, skips or errors. Removing a policy cell and marking a sensitivity case skipped in separate temporary XML copies each failed the gate. If an expected 404 appears, verify owner success for the same fixture and check the message, ID and database state. Never reinterpret a 500 as access control.

## 10. Interview Preparation

### Fundamentals

1. **What is an oracle?** It states expected behavior independently so the implementation can disagree. **Follow-up — What defines it here?** The reviewed route contract.

2. **Why a product of sets?** Each identity must exercise each operation to expose missing role checks. **Follow-up — How many cells?** Eleven times four gives 44.

3. **Why include the method?** Permissions can differ across verbs on one resource. **Follow-up — What if a verb is unavailable?** A known path normally yields 405.

4. **Why test success?** An always-deny implementation would satisfy negative checks alone. **Follow-up — How do you prove utility?** Inspect response data and committed effects.

5. **What is a fixture?** It controls setup and teardown around a test to make outcomes comparable. **Follow-up — When does yield resume?** During teardown after the test uses its value.

6. **What is a false positive here?** An apparent security pass caused by an unrelated failure. **Follow-up — How do you prevent one?** Require the exact domain response and working positive controls.

7. **What is object authorization?** It relates a particular record to an actor, beyond general role permissions. **Follow-up — Which actor exposes the distinction?** Bob shares Alice's role but lacks ownership.

8. **Why independent connections?** A writer can observe its own uncommitted changes. A separate reader checks durable visibility after return. **Follow-up — Which isolation for reconciliation?** Read-only Repeatable Read.

9. **What is sensitivity testing?** Change a control temporarily and require an existing expectation to notice. **Follow-up — Does it certify coverage?** Only the chosen observation and perturbation are exercised.

10. **Why classify errors separately?** A broken setup prevents behavioral evaluation. A failed assertion evaluated a requirement. **Follow-up — Can either pass the gate?** Both block release.

### Sentinel implementation

11. **How does Sentinel catch new routes?** test_inventory_and_headers compares effective method/path registrations with POLICY. **Follow-up — Why inspect disabled docs too?** Configuration can expose framework-generated endpoints.

12. **Why seed a payment?** A nonempty history makes leaks observable and tests owner retrieval. **Follow-up — What amount moves?** One hundred cents from Alice to Bob.

13. **How are logout cells isolated?** Each authenticated logout gets a dedicated login and then repeats the revoked request. **Follow-up — Why avoid the shared token?** Later cases require a valid identity.

14. **Why use a separate verifier?** Its limited grants and independent SQL reduce shared assumptions with posting code. **Follow-up — Does it verify user consent?** It checks persisted relationships only.

15. **How does the report avoid leaks?** Only counters and constant trace labels are serialized. Raw failures stay local. **Follow-up — What remains sensitive?** Raw XML and local test logs.

### Engineering scenarios

16. **A new admin route ships. How should CI react?** Unreviewed inventory differences block release even if old tests pass. **Follow-up — What follows approval?** Update policy, actor coverage and reviewed denominators.

17. **A denial returns another user's ID. What catches it?** Exact response comparison and explicit private-value checks fail. **Follow-up — Why use both?** One tests contract shape and the other highlights confidentiality.

18. **A mutation causes a crash. Is it detected correctly?** An unexpected exception must fail the test rather than count as the intended assertion. **Follow-up — What is expected?** The specific missing-rejection assertion.

19. **One matrix case disappears. What happens?** The required 44 and integration totals no longer match and the gate fails. **Follow-up — What if replaced by another case?** Counts alone can miss substitutions, so inspect the policy diff.

20. **Two workers reset the same database. What fails?** Each can delete the other's fixtures, corrupting observations. **Follow-up — How to scale?** Give each worker an isolated database and credentials.

## 11. Hands-on Exercises

1. Compute the expected outcomes for administrator access to Alice's detail and the queue.
2. Copy JUnit into a temporary directory and simulate a skip. Confirm the aggregate fails.
3. Add an assertion to the history cell that verifies its currency and page boundary.

## 12. Revision Notes

Keep the oracle independent. A test has preconditions, action, observation and cleanup. Counts overlap when reporting subsets. Avoid accepting generic errors, empty fixtures and permissive body assertions. Explain the difference between an isolated guard check and an end-to-end authorization test in interviews.

## 13. Further Reading

- [pytest parameterization](https://docs.pytest.org/en/stable/how-to/parametrize.html)
- [pytest monkeypatch](https://docs.pytest.org/en/stable/how-to/monkeypatch.html)
- [pytest JUnit output](https://docs.pytest.org/en/stable/how-to/output.html#creating-junitxml-format-files)
