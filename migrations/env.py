"""Accept only an explicit migration connection from the future lab runner."""

from alembic import context
from sqlalchemy import Connection

connection = context.config.attributes.get("connection")
if not isinstance(connection, Connection):
    raise RuntimeError("Supply a dedicated migration connection. No runtime credential fallback.")
context.configure(connection=connection)
with context.begin_transaction():
    context.run_migrations()
