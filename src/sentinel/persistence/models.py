"""SQLAlchemy Core schema. Monetary values are signed integer cents."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy import CheckConstraint as Check

metadata = MetaData()


def uid() -> Column[UUID]:
    return Column("id", Uuid, primary_key=True, server_default=text("gen_random_uuid()"))


def ref(
    name: str, table: str, *, optional: bool = False, unique: bool = False, primary: bool = False
) -> Column[UUID]:
    return Column(
        name,
        Uuid,
        ForeignKey(f"{table}.id", ondelete="RESTRICT"),
        nullable=optional,
        unique=unique,
        primary_key=primary,
    )


def stamp(name: str = "created_at") -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=text("now()"))


def currency() -> Column[str]:
    return Column(
        "currency", String(3), Check("currency='USD'"), nullable=False, server_default="USD"
    )


users = Table(
    "users",
    metadata,
    uid(),
    Column("username_normalized", String(64), nullable=False, unique=True),
    Column("password_hash", Text, nullable=False),
    Column("role", String(16), nullable=False),
    Column("active", Boolean, nullable=False, server_default=text("true")),
    stamp(),
    Check("username_normalized ~ '^[a-z0-9_]{1,64}$'"),
    Check("role IN ('customer','admin')"),
    Check("length(password_hash)>0"),
)

sessions = Table(
    "sessions",
    metadata,
    uid(),
    ref("user_id", "users"),
    stamp("issued_at"),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("revoked_at", DateTime(timezone=True)),
    Check("expires_at>issued_at AND expires_at<=issued_at+interval '15 minutes'"),
    Check("revoked_at IS NULL OR revoked_at>=issued_at"),
    Index("ix_session_expiry", "user_id", "expires_at"),
)

accounts = Table(
    "accounts",
    metadata,
    uid(),
    ref("owner_user_id", "users", optional=True, unique=True),
    Column("kind", String(16), nullable=False),
    currency(),
    Column("opening_cents", BigInteger, nullable=False),
    Column("balance_cents", BigInteger, nullable=False),
    Column("status", String(16), nullable=False, server_default="active"),
    stamp(),
    Check(
        "(kind='customer' AND owner_user_id IS NOT NULL) OR (kind='treasury' AND owner_user_id IS NULL)"
    ),
    Check("opening_cents BETWEEN 0 AND 1000000000000"),
    Check("balance_cents BETWEEN 0 AND 1000000000000"),
    Check("status IN ('active','frozen')"),
    Index("uq_one_treasury", "kind", unique=True, postgresql_where=text("kind='treasury'")),
)

loans = Table(
    "loans",
    metadata,
    uid(),
    ref("account_id", "accounts"),
    Column("requested_cents", BigInteger, nullable=False),
    currency(),
    Column("status", String(16), nullable=False, server_default="pending"),
    stamp("requested_at"),
    ref("approved_by", "users", optional=True),
    Column("approved_at", DateTime(timezone=True)),
    Check("requested_cents BETWEEN 1 AND 100000000"),
    Check(
        "(status='pending' AND approved_by IS NULL AND approved_at IS NULL) OR (status='approved' AND approved_by IS NOT NULL AND approved_at IS NOT NULL AND approved_at>=requested_at)"
    ),
    Index("ix_loan_queue", "status", "requested_at", "id"),
    Index("ix_loan_owner", "account_id", "requested_at", "id"),
)

movements = Table(
    "movements",
    metadata,
    uid(),
    Column("kind", String(24), nullable=False),
    ref("source_account_id", "accounts"),
    ref("destination_account_id", "accounts"),
    Column("amount_cents", BigInteger, nullable=False),
    currency(),
    ref("loan_id", "loans", optional=True, unique=True),
    ref("created_by", "users"),
    stamp(),
    Check("amount_cents BETWEEN 1 AND 100000000"),
    Check("source_account_id<>destination_account_id"),
    Check(
        "(kind='transfer' AND loan_id IS NULL) OR (kind='loan_disbursement' AND loan_id IS NOT NULL)"
    ),
    Index("ix_movement_source", "source_account_id", "created_at"),
    Index("ix_movement_destination", "destination_account_id", "created_at"),
)

journal_entries = Table(
    "journal_entries",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    ref("movement_id", "movements"),
    ref("account_id", "accounts"),
    Column("delta_cents", BigInteger, nullable=False),
    stamp(),
    Check("delta_cents<>0 AND delta_cents BETWEEN -100000000 AND 100000000"),
    UniqueConstraint("movement_id", "account_id"),
    Index("ix_journal_page", "account_id", "id"),
)

idempotency_records = Table(
    "idempotency_records",
    metadata,
    ref("actor_user_id", "users", primary=True),
    Column("operation", String(32), primary_key=True),
    Column("key", String(128), primary_key=True),
    Column("request_hash", String(64), nullable=False),
    ref("movement_id", "movements", optional=True, unique=True),
    ref("loan_id", "loans", optional=True, unique=True),
    Column("http_status", Integer),
    stamp(),
    Check("operation IN ('transfer','loan_request')"),
    Check("key ~ '^[A-Za-z0-9_-]{16,128}$'"),
    Check("request_hash ~ '^[0-9a-f]{64}$'"),
    Check(
        "(http_status IS NULL AND movement_id IS NULL AND loan_id IS NULL) OR (http_status IS NOT NULL AND http_status=201 AND ((operation='transfer' AND movement_id IS NOT NULL AND loan_id IS NULL) OR (operation='loan_request' AND loan_id IS NOT NULL AND movement_id IS NULL)))"
    ),
)

audit_events = Table(
    "audit_events",
    metadata,
    Column("id", BigInteger, Identity(always=True), primary_key=True),
    Column("request_id", Uuid, nullable=False),
    ref("actor_user_id", "users", optional=True),
    Column("action", String(48), nullable=False),
    Column("outcome", String(16), nullable=False),
    Column("target_type", String(24)),
    Column("target_id", Uuid),
    Column("reason_code", String(48)),
    stamp(),
    Check("action IN ('login','logout','authorization','transfer','loan_request','loan_approval')"),
    Check("outcome IN ('success','denied','error')"),
    Check("outcome<>'success' OR actor_user_id IS NOT NULL"),
    Check("target_type IN ('user','session','account','movement','loan')"),
    Check("(target_type IS NULL)=(target_id IS NULL)"),
    Check(
        "reason_code IN ('INVALID_AUTHENTICATION','FORBIDDEN','RESOURCE_NOT_FOUND','RATE_LIMITED','ACCOUNT_UNAVAILABLE','INTERNAL_ERROR','SERVICE_UNAVAILABLE','INSUFFICIENT_FUNDS','INTENT_CONFLICT','LOAN_NOT_PENDING','BALANCE_LIMIT_EXCEEDED','OUTCOME_UNKNOWN')"
    ),
    Index("ix_audit_request", "request_id"),
    Index("ix_audit_actor", "actor_user_id"),
    Index("ix_audit_time", "created_at", "id"),
)

login_windows = Table(
    "login_windows",
    metadata,
    Column("scope", String(16), primary_key=True),
    Column("key_digest", String(64), primary_key=True),
    Column("window_start", DateTime(timezone=True), primary_key=True),
    Column("count", Integer, nullable=False),
    Check("scope IN ('global','client','identity')"),
    Check("key_digest ~ '^[0-9a-f]{64}$'"),
    Check("count>=0"),
    Index("ix_window_cleanup", "window_start"),
)
