import hmac
from datetime import datetime

from sqlalchemy import Connection, Engine, func, select
from sqlalchemy.dialects.postgresql import insert

from sentinel.domain.access import Limited
from sentinel.persistence.models import login_windows as windows


def window_time(conn: Connection) -> datetime:
    now: datetime = conn.execute(select(func.clock_timestamp())).scalar_one()
    return now


def consume(engine: Engine, key: bytes, client: str, name: str) -> None:
    # Exit normally on exhausted buckets to retain earlier increments.
    with engine.begin() as conn:
        now = window_time(conn)
        start = now.replace(second=0, microsecond=0)
        for scope, value, limit in (
            ("global", "lab", 100),
            ("client", client, 20),
            ("identity", name, 5),
        ):
            digest = hmac.digest(key, f"{scope}:{value}".encode(), "sha256").hex()
            command = insert(windows).values(
                scope=scope, key_digest=digest, window_start=start, count=1
            )
            result = conn.scalar(
                command.on_conflict_do_update(
                    index_elements=["scope", "key_digest", "window_start"],
                    set_={"count": windows.c.count + 1},
                    where=windows.c.count < limit,
                ).returning(windows.c.count)
            )
            if result is None:
                break
        else:
            return
    raise Limited(60 - now.second)
