from collections.abc import Callable
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, SecretStr
from sqlalchemy import Engine

from sentinel.application import access
from sentinel.domain.access import Principal, Unauthenticated
from sentinel.security.tokens import LIFETIME


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, hide_input_in_errors=True)


class Credentials(Strict):
    username: str = Field(pattern=r"^[a-zA-Z0-9_]{1,64}$")
    password: SecretStr = Field(min_length=1, max_length=128)


class LoginResult(Strict):
    access_token: str = Field(repr=False)
    token_type: Literal["bearer"] = "bearer"  # noqa: S105
    expires_in: int = LIFETIME
    account_id: UUID | None


class Account(Strict):
    account_id: UUID
    balance_cents: int
    currency: Literal["USD"]
    status: Literal["active", "frozen"]


class Entry(Strict):
    entry_id: int
    movement_id: UUID
    kind: Literal["transfer", "loan_disbursement"]
    delta_cents: int
    currency: Literal["USD"]
    created_at: datetime


class Page(Strict):
    items: list[Entry]
    next_before_id: int | None


def principal_dependency(engine: Engine, signing: bytes) -> Callable[[Request], Principal]:
    def current(request: Request) -> Principal:
        values = request.headers.getlist("authorization")
        if len(values) != 1:
            raise Unauthenticated()
        scheme, _, token = values[0].partition(" ")
        if scheme.lower() != "bearer" or not token or any(c.isspace() for c in token):
            raise Unauthenticated()
        return access.authenticate(engine, signing, token)

    return current


def identity_router(engine: Engine, signing: bytes, limiter: bytes) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    authenticated = Depends(principal_dependency(engine, signing))

    @router.post("/auth/login")
    def login(request: Request, credentials: Credentials) -> LoginResult:
        token, aid = access.login(
            engine,
            signing,
            limiter,
            UUID(request.state.request_id),
            request.client.host if request.client else "unknown",
            credentials.username,
            credentials.password.get_secret_value(),
        )
        return LoginResult(access_token=token, account_id=aid)

    @router.post("/auth/logout", status_code=204)
    def logout(request: Request, principal: Principal = authenticated) -> Response:
        access.logout(engine, principal, UUID(request.state.request_id))
        return Response(status_code=204)

    @router.get("/accounts/{account_id}")
    def account(account_id: UUID, principal: Principal = authenticated) -> Account:
        return Account.model_validate(access.owned_account(engine, principal, account_id))

    @router.get("/accounts/{account_id}/transactions")
    def history(
        account_id: UUID,
        principal: Principal = authenticated,
        limit: int = Query(25, ge=1, le=100),
        before_id: int | None = Query(None, gt=0, le=9223372036854775807),
    ) -> Page:
        return Page.model_validate(access.history(engine, principal, account_id, limit, before_id))

    return router
