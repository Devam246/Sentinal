"""Initial PostgreSQL schema, frozen at revision 0001."""

from alembic import op

revision = "0001"
down_revision = None


def upgrade() -> None:
    op.execute("""CREATE TABLE login_windows (
    scope VARCHAR(16) NOT NULL,
    key_digest VARCHAR(64) NOT NULL,
    window_start TIMESTAMP WITH TIME ZONE NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (scope, key_digest, window_start),
    CHECK (scope IN ('global','client','identity')),
    CHECK (key_digest ~ '^[0-9a-f]{64}$'),
    CHECK (count>=0)
)""")
    op.execute("""CREATE INDEX ix_window_cleanup ON login_windows (window_start)""")
    op.execute("""CREATE TABLE users (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    username_normalized VARCHAR(64) NOT NULL,
    password_hash TEXT NOT NULL,
    role VARCHAR(16) NOT NULL,
    active BOOLEAN DEFAULT true NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CHECK (username_normalized ~ '^[a-z0-9_]{1,64}$'),
    CHECK (role IN ('customer','admin')),
    CHECK (length(password_hash)>0),
    UNIQUE (username_normalized)
)""")
    op.execute("""CREATE TABLE accounts (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    owner_user_id UUID,
    kind VARCHAR(16) NOT NULL,
    currency VARCHAR(3) DEFAULT 'USD' NOT NULL CHECK (currency='USD'),
    opening_cents BIGINT NOT NULL,
    balance_cents BIGINT NOT NULL,
    status VARCHAR(16) DEFAULT 'active' NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CHECK ((kind='customer' AND owner_user_id IS NOT NULL) OR (kind='treasury' AND owner_user_id IS NULL)),
    CHECK (opening_cents BETWEEN 0 AND 1000000000000),
    CHECK (balance_cents BETWEEN 0 AND 1000000000000),
    CHECK (status IN ('active','frozen')),
    UNIQUE (owner_user_id),
    FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE RESTRICT
)""")
    op.execute("""CREATE UNIQUE INDEX uq_one_treasury ON accounts (kind) WHERE kind='treasury'""")
    op.execute("""CREATE TABLE audit_events (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    request_id UUID NOT NULL,
    actor_user_id UUID,
    action VARCHAR(48) NOT NULL,
    outcome VARCHAR(16) NOT NULL,
    target_type VARCHAR(24),
    target_id UUID,
    reason_code VARCHAR(48),
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CHECK (action IN ('login','logout','authorization','transfer','loan_request','loan_approval')),
    CHECK (outcome IN ('success','denied','error')),
    CHECK (outcome<>'success' OR actor_user_id IS NOT NULL),
    CHECK (target_type IN ('user','session','account','movement','loan')),
    CHECK ((target_type IS NULL)=(target_id IS NULL)),
    CHECK (reason_code IN ('INVALID_AUTHENTICATION','FORBIDDEN','RESOURCE_NOT_FOUND','RATE_LIMITED','ACCOUNT_UNAVAILABLE','INTERNAL_ERROR','SERVICE_UNAVAILABLE','INSUFFICIENT_FUNDS','INTENT_CONFLICT','LOAN_NOT_PENDING','BALANCE_LIMIT_EXCEEDED','OUTCOME_UNKNOWN')),
    FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE RESTRICT
)""")
    op.execute("""CREATE INDEX ix_audit_actor ON audit_events (actor_user_id)""")
    op.execute("""CREATE INDEX ix_audit_request ON audit_events (request_id)""")
    op.execute("""CREATE INDEX ix_audit_time ON audit_events (created_at, id)""")
    op.execute("""CREATE TABLE sessions (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    user_id UUID NOT NULL,
    issued_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    expires_at TIMESTAMP WITH TIME ZONE NOT NULL,
    revoked_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    CHECK (expires_at>issued_at AND expires_at<=issued_at+interval '15 minutes'),
    CHECK (revoked_at IS NULL OR revoked_at>=issued_at),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE RESTRICT
)""")
    op.execute("""CREATE INDEX ix_session_expiry ON sessions (user_id, expires_at)""")
    op.execute("""CREATE TABLE loans (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    account_id UUID NOT NULL,
    requested_cents BIGINT NOT NULL,
    currency VARCHAR(3) DEFAULT 'USD' NOT NULL CHECK (currency='USD'),
    status VARCHAR(16) DEFAULT 'pending' NOT NULL,
    requested_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    approved_by UUID,
    approved_at TIMESTAMP WITH TIME ZONE,
    PRIMARY KEY (id),
    CHECK (requested_cents BETWEEN 1 AND 100000000),
    CHECK ((status='pending' AND approved_by IS NULL AND approved_at IS NULL) OR (status='approved' AND approved_by IS NOT NULL AND approved_at IS NOT NULL AND approved_at>=requested_at)),
    FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE RESTRICT,
    FOREIGN KEY(approved_by) REFERENCES users (id) ON DELETE RESTRICT
)""")
    op.execute("""CREATE INDEX ix_loan_owner ON loans (account_id, requested_at, id)""")
    op.execute("""CREATE INDEX ix_loan_queue ON loans (status, requested_at, id)""")
    op.execute("""CREATE TABLE movements (
    id UUID DEFAULT gen_random_uuid() NOT NULL,
    kind VARCHAR(24) NOT NULL,
    source_account_id UUID NOT NULL,
    destination_account_id UUID NOT NULL,
    amount_cents BIGINT NOT NULL,
    currency VARCHAR(3) DEFAULT 'USD' NOT NULL CHECK (currency='USD'),
    loan_id UUID,
    created_by UUID NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CHECK (amount_cents BETWEEN 1 AND 100000000),
    CHECK (source_account_id<>destination_account_id),
    CHECK ((kind='transfer' AND loan_id IS NULL) OR (kind='loan_disbursement' AND loan_id IS NOT NULL)),
    FOREIGN KEY(source_account_id) REFERENCES accounts (id) ON DELETE RESTRICT,
    FOREIGN KEY(destination_account_id) REFERENCES accounts (id) ON DELETE RESTRICT,
    UNIQUE (loan_id),
    FOREIGN KEY(loan_id) REFERENCES loans (id) ON DELETE RESTRICT,
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE RESTRICT
)""")
    op.execute(
        """CREATE INDEX ix_movement_destination ON movements (destination_account_id, created_at)"""
    )
    op.execute("""CREATE INDEX ix_movement_source ON movements (source_account_id, created_at)""")
    op.execute("""CREATE TABLE idempotency_records (
    actor_user_id UUID NOT NULL,
    operation VARCHAR(32) NOT NULL,
    key VARCHAR(128) NOT NULL,
    request_hash VARCHAR(64) NOT NULL,
    movement_id UUID,
    loan_id UUID,
    http_status INTEGER,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (actor_user_id, operation, key),
    CHECK (operation IN ('transfer','loan_request')),
    CHECK (key ~ '^[A-Za-z0-9_-]{16,128}$'),
    CHECK (request_hash ~ '^[0-9a-f]{64}$'),
    CHECK ((http_status IS NULL AND movement_id IS NULL AND loan_id IS NULL) OR (http_status IS NOT NULL AND http_status=201 AND ((operation='transfer' AND movement_id IS NOT NULL AND loan_id IS NULL) OR (operation='loan_request' AND loan_id IS NOT NULL AND movement_id IS NULL)))),
    FOREIGN KEY(actor_user_id) REFERENCES users (id) ON DELETE RESTRICT,
    UNIQUE (movement_id),
    FOREIGN KEY(movement_id) REFERENCES movements (id) ON DELETE RESTRICT,
    UNIQUE (loan_id),
    FOREIGN KEY(loan_id) REFERENCES loans (id) ON DELETE RESTRICT
)""")
    op.execute("""CREATE TABLE journal_entries (
    id BIGINT GENERATED ALWAYS AS IDENTITY,
    movement_id UUID NOT NULL,
    account_id UUID NOT NULL,
    delta_cents BIGINT NOT NULL,
    created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
    PRIMARY KEY (id),
    CHECK (delta_cents<>0 AND delta_cents BETWEEN -100000000 AND 100000000),
    UNIQUE (movement_id, account_id),
    FOREIGN KEY(movement_id) REFERENCES movements (id) ON DELETE RESTRICT,
    FOREIGN KEY(account_id) REFERENCES accounts (id) ON DELETE RESTRICT
)""")
    op.execute("""CREATE INDEX ix_journal_page ON journal_entries (account_id, id)""")
    install_rules()


def downgrade() -> None:
    op.drop_table("journal_entries")
    op.drop_table("idempotency_records")
    op.drop_table("movements")
    op.drop_table("loans")
    op.drop_table("sessions")
    op.drop_table("audit_events")
    op.drop_table("accounts")
    op.drop_table("users")
    op.drop_table("login_windows")
    for fn in ("posted", "balanced", "funded", "completed", "immutable_result"):
        op.execute(f"DROP FUNCTION {fn}()")


def install_rules() -> None:
    op.execute("""
    CREATE FUNCTION posted() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (
        SELECT FROM accounts s JOIN accounts d ON d.id=NEW.destination_account_id
        WHERE s.id=NEW.source_account_id AND d.kind='customer' AND (
          (NEW.kind='transfer' AND s.owner_user_id=NEW.created_by) OR
          (NEW.kind='loan_disbursement' AND s.kind='treasury' AND EXISTS (
            SELECT FROM loans l WHERE l.id=NEW.loan_id AND l.account_id=d.id
              AND l.requested_cents=NEW.amount_cents AND l.approved_by=NEW.created_by
          ))
        )
      ) OR (SELECT count(*) FROM journal_entries WHERE movement_id=NEW.id)<>2
      OR NOT EXISTS (SELECT FROM journal_entries WHERE movement_id=NEW.id
        AND account_id=NEW.source_account_id AND delta_cents=-NEW.amount_cents)
      OR NOT EXISTS (SELECT FROM journal_entries WHERE movement_id=NEW.id
        AND account_id=NEW.destination_account_id AND delta_cents=NEW.amount_cents)
      THEN RAISE EXCEPTION 'invalid posting' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER check_post AFTER INSERT ON movements
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION posted()""")
    op.execute("""
    CREATE FUNCTION balanced() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE aid uuid;
    BEGIN
      IF TG_TABLE_NAME='journal_entries' THEN
        aid:=NEW.account_id;
        IF NOT EXISTS (SELECT FROM movements WHERE id=NEW.movement_id
          AND aid IN (source_account_id,destination_account_id))
        THEN RAISE EXCEPTION 'unrelated journal entry' USING ERRCODE='23514'; END IF;
      ELSE aid:=NEW.id;
      END IF;
      IF EXISTS (SELECT FROM accounts a WHERE a.id=aid AND a.balance_cents<>
         a.opening_cents+COALESCE((SELECT sum(delta_cents) FROM journal_entries WHERE account_id=aid),0))
      THEN RAISE EXCEPTION 'balance mismatch' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER check_balance AFTER INSERT OR UPDATE ON accounts
         DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION balanced()""")
    op.execute("""CREATE CONSTRAINT TRIGGER check_entry AFTER INSERT ON journal_entries
         DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION balanced()""")
    op.execute("""
    CREATE FUNCTION funded() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (SELECT FROM accounts WHERE id=NEW.account_id AND kind='customer')
        OR (NEW.status='approved' AND (
          NOT EXISTS (SELECT FROM users WHERE id=NEW.approved_by AND role='admin')
          OR NOT EXISTS (SELECT FROM movements WHERE loan_id=NEW.id)))
      THEN RAISE EXCEPTION 'invalid loan' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER check_funding AFTER INSERT OR UPDATE ON loans
         DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION funded()""")
    op.execute("""
    CREATE FUNCTION completed() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF NOT EXISTS (
        SELECT FROM idempotency_records i WHERE i.actor_user_id=NEW.actor_user_id
        AND i.operation=NEW.operation AND i.key=NEW.key AND i.http_status=201 AND (
          EXISTS (SELECT FROM movements m WHERE m.id=i.movement_id AND m.kind='transfer'
                   AND m.created_by=i.actor_user_id)
          OR EXISTS (SELECT FROM loans l JOIN accounts a ON a.id=l.account_id
                    WHERE l.id=i.loan_id AND a.owner_user_id=i.actor_user_id)
        )
      ) THEN RAISE EXCEPTION 'incomplete intent' USING ERRCODE='23514'; END IF;
      RETURN NULL;
    END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER check_intent AFTER INSERT OR UPDATE ON idempotency_records
         DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION completed()""")
    op.execute("""
    CREATE FUNCTION immutable_result() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
      IF TG_TABLE_NAME='loans' THEN
        IF OLD.status='pending' THEN RETURN NEW; END IF;
      ELSIF TG_TABLE_NAME='sessions' THEN
        IF OLD.revoked_at IS NULL THEN RETURN NEW; END IF;
      ELSE
        IF OLD.http_status IS NULL THEN RETURN NEW; END IF;
      END IF;
      RAISE EXCEPTION 'terminal state' USING ERRCODE='23514';
    END $$""")
    for table in ("loans", "sessions", "idempotency_records"):
        op.execute(
            f"CREATE TRIGGER terminal BEFORE UPDATE ON {table} FOR EACH ROW EXECUTE FUNCTION immutable_result()"
        )
    op.execute("""GRANT SELECT ON users,sessions,accounts,loans,movements,journal_entries,
        idempotency_records,audit_events,login_windows TO sentinel_runtime""")
    op.execute("""GRANT INSERT ON sessions,loans,movements,journal_entries,
        idempotency_records,audit_events,login_windows TO sentinel_runtime""")
    for table, columns in {
        "sessions": "revoked_at",
        "accounts": "balance_cents",
        "loans": "status,approved_by,approved_at",
        "idempotency_records": "http_status,movement_id,loan_id",
        "login_windows": "count",
    }.items():
        op.execute(f"GRANT UPDATE ({columns}) ON {table} TO sentinel_runtime")
    op.execute("""GRANT SELECT ON accounts,loans,movements,journal_entries,audit_events,
         login_windows,sessions TO sentinel_verifier""")
    op.execute(
        "GRANT SELECT (id,username_normalized,role,active,created_at) ON users TO sentinel_verifier"
    )
    op.execute("""GRANT SELECT (actor_user_id,operation,movement_id,loan_id,http_status,created_at)
        ON idempotency_records TO sentinel_verifier""")
