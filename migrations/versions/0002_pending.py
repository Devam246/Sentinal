"""Require pending at insertion even if funding would otherwise be consistent."""

from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("""CREATE FUNCTION pending_at_creation() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        RAISE EXCEPTION 'loan must start pending' USING ERRCODE='23514';
    END $$""")
    op.execute("""CREATE CONSTRAINT TRIGGER check_creation AFTER INSERT ON loans
        DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.status <> 'pending')
        EXECUTE FUNCTION pending_at_creation()""")


def downgrade() -> None:
    op.execute("DROP TRIGGER check_creation ON loans")
    op.execute("DROP FUNCTION pending_at_creation()")
