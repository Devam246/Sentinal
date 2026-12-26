from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Principal:
    user_id: UUID
    session_id: UUID
    role: str


class Denial(Exception):
    def __init__(self, actor: UUID | None = None):
        self.actor = actor


class Unauthenticated(Denial):
    pass


class Forbidden(Denial):
    pass


class Concealed(Denial):
    pass


class Limited(Denial):
    def __init__(self, delay: int):
        super().__init__()
        self.delay = delay


def require_customer(principal: Principal) -> None:
    if principal.role != "customer":
        raise Forbidden(principal.user_id)


def require_admin(principal: Principal) -> None:
    if principal.role != "admin":
        raise Forbidden(principal.user_id)
