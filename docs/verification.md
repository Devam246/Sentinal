# Sentinel verification

Host and integration are disjoint. The other rows are subsets. Races count parameterized cases, each running 20 rounds. Local synthetic results only.

| Suite | Required | Passed | Failed | Skipped | Errors |
|---|---:|---:|---:|---:|---:|
| host | 93 | 93 | 0 | 0 | 0 |
| integration | 163 | 163 | 0 | 0 | 0 |
| policy | 44 | 44 | 0 | 0 | 0 |
| sensitivity | 3 | 3 | 0 | 0 | 0 |
| inventory | 1 | 1 | 0 | 0 | 0 |
| excluded | 29 | 29 | 0 | 0 | 0 |
| races | 6 | 6 | 0 | 0 | 0 |

## Requirement coverage

- **AUTH-01/02** via test_tokens, test_access (binding, revocation and active user)
- **AUTHZ-01/02, NFR-01** via test_inventory_and_headers, test_unregistered, test_matrix in test_matrix.py
- **TXN-01** via test_money, test_inputs, test_wire_contract
- **TXN-02/03/04, NFR-02** via test_concurrent_transfers, test_competing, test_offsetting_wrong_amount
- **TXN-05/06** via test_success_and_replay, test_lifecycle, test_competing_distinct_loans
- **AUDIT-01, ERR-01, NFR-04/08** via test_audit_rollback, test_internal_errors, test_redacted_exception_and_log
- **NFR-07** via test_bounds_and_validation, test_lock_timeout, test_concurrent_quota
- **TEST-01/02, NFR-05** via test_matrix, test_sensitivity, JUnit gate

Gate passed = True
