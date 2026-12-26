# Security review and threat model · M6

Local synthetic API only. This is a source and regression review, with selected checks from [OWASP ASVS 5.0.0](https://github.com/OWASP/ASVS/blob/master/5.0/docs_en/OWASP_Application_Security_Verification_Standard_5.0.0_en.xml). No certification, external target testing or assessment of an upstream product.

## Confirmed and corrected

| Finding | Root cause, consequence and rating | Remediation and regression |
|---|---|---|
| H1 · TXN-01, ERR-01 · src/sentinel/api/middleware.py InputBounds | Default object decoding collapses repeated names before strict models can see them. Different readers could choose different financial terms. Medium because signed-in callers can submit ambiguous instructions, though existing ownership and bounds still apply. | Reject repeated decoded member names before dispatch, including escaped equivalents. tests/test_inputs.py test_ambiguous_json cases 1–2 previously reached authentication (401), now sanitized 400. |
| H2 · ERR-01, TXN-01 · same parser | Python accepts NaN and Infinity tokens outside the JSON grammar. Low because downstream amount fields already require strings. The error boundary was inconsistent, with no evidence of non-finite postings. | Reject parser constants and return 400. Cases 3–4 previously returned 401, now 400. UTF-8 decoding and recursion failures share this path. |

The body remains limited to 8192 bytes before either parse. This intentionally spends a second bounded parse on three routes. The tests establish early rejection, not an earlier unauthorized transaction.

## Threats, controls and remaining exposure

| Boundary and requirements | Reviewed implementation and evidence | Residual risk or limitation |
|---|---|---|
| Untrusted client → identity · AUTH-01/02 | security/passwords.py limits simultaneous Argon2id work to two per process, quota.py increments database windows first. tokens.py pins HS256 and exact claims. application/access.py rechecks live sessions and logout. Token, input and identity tests. | Fixed windows permit boundary bursts. Local machine controls environment files. No immediate cancellation of already admitted work. |
| Customer → protected function or object · AUTHZ-01/02, ASVS V8.2.1 and V8.2.2 | domain/access.py guards roles. Account, history and loan SQL filter by authenticated owner. api/identity.py and api/loans.py use explicit response fields. Route inventory in test_foundation.py. | Administrator has broad synthetic queue and audit access. No two-person control. Expanded matrix in M7. |
| Request → SQL · ASVS V1.2.4 | Application services bind SQLAlchemy values. Offline lab.py uses fixed roles and database names, psycopg identifiers/literals. No request-controlled SQL fragment found in reviewed queries. | Privileged migration and provisioning paths require trusted operators. |
| Concurrent spending · TXN-01–06 | application/financial.py orders row locks, checks explicit bounds and retries known aborts. Deferred checks, scoped intent uniqueness, transfer and loan races plus read-only reconciliation. | Hot treasury, growing journal scans, privileged direct writes, untested process crashes. No cross-system atomicity. |
| Failure → observer · AUDIT-01, ERR-01, NFR-04/08 | api/errors.py, middleware.py and success events project fixed metadata. No raw access logging in Dockerfile. Success audit rolls back with the operation. Denial audit is separate and best effort. | Local log administrators remain trusted. Database error logs, driver diagnostics, host retention and third-party telemetry have no comprehensive redaction guarantee. |
| Client → finite resources · NFR-07 | Receive counter, duplicate header and query checks, bounded pages, token length, pool and timeouts. Chunked-body test and lock-timeout test. | Body cap excludes headers and query strings. Slow clients, audit growth and host exhaustion unmeasured. |
| Container → host and supply chain · NFR-03/10 | compose.yaml publishes API on loopback only. No PostgreSQL ports. Runtime image uses unprivileged UID, read-only root and dropped capabilities. 0001 grants column-limited updates. test_schema.py verifies restricted writes. uv audit --locked --no-dev found no known vulnerabilities or adverse statuses in 26 packages at review. | Edge network allows outbound access. No host, OS image, build-chain or dev dependency assurance from this runtime scan. Local HTTP only. |

Potential concerns above are distinct from reproduced findings. Runtime database credentials permit broader reads than any HTTP identity. A stolen runtime credential is outside the HTTP trust model. No production availability or penetration-test claim.
