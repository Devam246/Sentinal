from secrets import token_hex
from threading import BoundedSemaphore

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError
from sqlalchemy import Connection, select, update

from sentinel.persistence.models import users

hasher = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)
_slots = BoundedSemaphore(2)
_dummy = hasher.hash(token_hex(32))


def matches(encoded: str | None, password: str) -> bool:
    if encoded is not None and not encoded.startswith("$argon2id$"):
        raise RuntimeError("Invalid credential configuration")
    with _slots:
        try:
            valid = hasher.verify(_dummy if encoded is None else encoded, password)
        except VerifyMismatchError:
            return False
        return valid and encoded is not None


def provision_passwords(conn: Connection, passwords: dict[str, str]) -> None:
    if (
        set(passwords) != {"alice", "bob", "admin"}
        or len(set(passwords.values())) != 3
        or any(not 32 <= len(v) <= 128 for v in passwords.values())
    ):
        raise RuntimeError("Expected independent generated demo credentials")
    for name, password in passwords.items():
        identity = users.c.username_normalized == name
        current = conn.execute(select(users.c.password_hash).where(identity)).scalar_one()
        if current == "!":
            conn.execute(update(users).where(identity).values(password_hash=hasher.hash(password)))
        elif not matches(current, password):
            raise RuntimeError("Demo credentials differ. Refusing implicit rotation.")
