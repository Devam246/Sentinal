# API contract · local demo

Base URL `http://127.0.0.1:8000`. Only synthetic data. Run [setup and migrations](../README.md#run-the-local-lab) first. See the [policy table](../tests/contract.py) for expected responses with valid inputs.

Protected routes take one Authorization header with Bearer and the token obtained at login. User IDs, roles, sender IDs and approval amounts never come from that header's caller-defined fields. Send application/json on login, transfer and request creation. Use unique object keys. Bodies are capped at 8192 bytes. An approval has no body or query. Responses use a server-generated X-Request-ID and no-store. No interactive schema endpoint is exposed.

| Method and route | Access | Input → success |
|---|---|---|
| GET /health | Public | 200 with status ok when a database probe succeeds |
| POST /api/v1/auth/login | Public | username and password → 200 access_token, token_type bearer, expires_in 900 and account_id, null for administrator |
| POST /api/v1/auth/logout | Live session | Empty → 204 and revocation of that session |
| GET /api/v1/accounts/{account_id} | Customer owner | 200 account_id, balance_cents, currency and status |
| GET /api/v1/accounts/{account_id}/transactions | Customer owner | 200 page of entry_id, movement_id, kind, delta_cents, currency and created_at |
| POST /api/v1/transfers | Customer | Recipient, amount, USD and key → 201 movement_id, amount_cents, currency and posted status |
| POST /api/v1/loans | Customer | Amount, USD and key → 201 loan_id, amount_cents, currency and pending status |
| GET /api/v1/loans/{loan_id} | Customer owner | 200 current loan_id, amount_cents, currency, status, requested_at and nullable approved_at |
| GET /api/v1/admin/loans | Administrator | 200 page of loan details with account_id and nullable movement_id |
| POST /api/v1/admin/loans/{loan_id}/approve | Administrator | Empty → 200 loan_id, approved status and movement_id |
| GET /api/v1/admin/audit | Administrator | 200 page of id, request_id, actor_user_id, action, outcome, target_type, target_id, reason_code and created_at |

### Examples

For a read-only account demonstration with login and logout, run `uv run --locked python scripts/check_identity.py`. It handles synthetic credentials in memory. Expect 200, 200, 200, 404, 204 and 401. The denial checks Bob's account. Session and audit records persist.

An authenticated Alice can send this transfer body to the seeded Bob account. It changes demo balances.

```json
{
  "recipient_account_id": "00000000-0000-0000-0000-00000000000c",
  "amount": "10.00",
  "currency": "USD"
}
```

Loan creation body and illustrative receipt follow. The ID is an example.

```json
{"amount":"25.00","currency":"USD"}
```

```json
{"loan_id":"a5c33c33-bbf5-40d1-8073-c79236f11a0e","amount_cents":2500,"currency":"USD","status":"pending"}
```

Use a distinct random Idempotency-Key header per intended creation. The alphabet is ASCII letters, digits, underscore and hyphen, length 16–128. One acceptable generator is Python secrets.token_hex(16). Preserve that value privately until the result is known. The authenticated user and operation scope the key. Amounts must be decimal strings from 0.01 through 1000000.00, up to two fractional digits, with no leading sign or redundant leading zeros.

On uncertain creation retry the same key and terms. An exact replay returns 201 with Idempotency-Replayed set to true. A loan receipt preserves its creation state. GET loan detail returns current state. Conflicting terms yield 409 INTENT_CONFLICT.

For approval after a lost response inspect `GET /api/v1/admin/loans?loan_id=<uuid>`. A pending observation can race a still-running attempt. Retrying that same approval ID cannot create another committed movement under the implemented protocol. Repeated approval after success yields 409 LOAN_NOT_PENDING. No approval amount, borrower or role parameter exists.

### Lists and failures

List responses contain items and nullable next_before_id. Use that value as before_id, keeping other filters unchanged. Limit defaults to 25 and accepts 1–100. Audit and history use positive integer cursors in descending ID order. The loan queue uses a loan UUID anchor in descending requested_at and UUID order. Status accepts pending or approved. Omitted status defaults to pending except for an exact loan_id lookup. Pages are live views.

Errors contain one error object with code, message and request_id. Expect 400 for malformed JSON or missing intent key, 401 for missing or invalid authentication, 403 for a forbidden role, 404 for missing or foreign customer resources, 405 for unsupported verbs on known paths, 409 for financial conflicts, 413 for body limit, 415 for incorrect media, 422 for invalid fields and 429 for login quotas. Retry-After reports the remaining window. Internal errors use 500 or 503. Input checks can precede route matching or authentication. See [review limitations](review.md).
