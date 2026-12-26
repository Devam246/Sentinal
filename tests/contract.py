"""Report section 9.2. Independent of runtime route registration."""

ACTORS = ("anonymous", "alice", "bob", "admin")
POLICY = {
    ("GET", "/health"): (200, 200, 200, 200),
    ("POST", "/api/v1/auth/login"): (200, 200, 200, 200),
    ("POST", "/api/v1/auth/logout"): (401, 204, 204, 204),
    ("GET", "/api/v1/accounts/{account_id}"): (401, 200, 404, 403),
    ("GET", "/api/v1/accounts/{account_id}/transactions"): (401, 200, 404, 403),
    ("POST", "/api/v1/transfers"): (401, 201, 201, 403),
    ("POST", "/api/v1/loans"): (401, 201, 201, 403),
    ("GET", "/api/v1/loans/{loan_id}"): (401, 200, 404, 403),
    ("GET", "/api/v1/admin/loans"): (401, 403, 403, 200),
    ("POST", "/api/v1/admin/loans/{loan_id}/approve"): (401, 403, 403, 200),
    ("GET", "/api/v1/admin/audit"): (401, 403, 403, 200),
}
