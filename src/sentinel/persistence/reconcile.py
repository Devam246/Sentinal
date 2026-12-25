"""Independent committed-state checks without ORM relationships."""

from sqlalchemy import Engine, text


def reconcile(engine: Engine) -> list[str]:
    checks = {
        "accounts": """SELECT a.id FROM accounts a LEFT JOIN journal_entries j ON j.account_id=a.id
          GROUP BY a.id HAVING a.balance_cents<>a.opening_cents+coalesce(sum(j.delta_cents),0)""",
        "treasury": "SELECT 1 WHERE (SELECT count(*) FROM accounts WHERE kind='treasury')<>1",
        "ownership": """SELECT u.id FROM users u LEFT JOIN accounts a ON a.owner_user_id=u.id
          WHERE (u.role='customer')<>(a.id IS NOT NULL)""",
        "journal": """SELECT m.id FROM movements m LEFT JOIN journal_entries j ON m.id=j.movement_id
          GROUP BY m.id HAVING count(j.id)<>2 OR sum(j.delta_cents)<>0
          OR count(*) FILTER (WHERE j.account_id=m.source_account_id AND j.delta_cents=-m.amount_cents)<>1
          OR count(*) FILTER (WHERE j.account_id=m.destination_account_id AND j.delta_cents=m.amount_cents)<>1""",
        "loans": """SELECT l.id FROM loans l LEFT JOIN movements m ON m.loan_id=l.id
          LEFT JOIN accounts a ON a.id=m.source_account_id
          WHERE (l.status='approved')<>(m.id IS NOT NULL) OR m.destination_account_id<>l.account_id
          OR m.amount_cents<>l.requested_cents OR m.created_by<>l.approved_by OR a.kind<>'treasury'""",
        "intents": """SELECT 1 FROM idempotency_records i LEFT JOIN movements m ON m.id=i.movement_id
          LEFT JOIN loans l ON l.id=i.loan_id LEFT JOIN accounts a ON a.id=l.account_id
          WHERE i.http_status IS NULL OR m.kind<>'transfer' OR m.created_by<>i.actor_user_id OR a.owner_user_id<>i.actor_user_id""",
    }
    with engine.begin() as conn:
        conn.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        return [
            name for name, query in checks.items() if conn.execute(text(query)).first() is not None
        ]
