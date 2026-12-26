from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import Engine

from sentinel.api.financial import intent_terms
from sentinel.api.identity import Strict, principal_dependency
from sentinel.application import loans
from sentinel.domain.access import Principal


class LoanInput(Strict):
    amount: str
    currency: Literal["USD"]


class Created(Strict):
    loan_id: UUID
    amount_cents: int
    currency: Literal["USD"] = "USD"
    status: Literal["pending"] = "pending"


class Detail(Strict):
    loan_id: UUID
    amount_cents: int
    currency: Literal["USD"]
    status: Literal["pending", "approved"]
    requested_at: datetime
    approved_at: datetime | None


class Item(Detail):
    account_id: UUID
    movement_id: UUID | None


class Queue(Strict):
    items: list[Item]
    next_before_id: UUID | None


class Approved(Strict):
    loan_id: UUID
    movement_id: UUID
    status: Literal["approved"] = "approved"


class Event(Strict):
    id: int
    request_id: UUID
    actor_user_id: UUID | None
    action: str
    outcome: str
    target_type: str | None
    target_id: UUID | None
    reason_code: str | None
    created_at: datetime


class AuditPage(Strict):
    items: list[Event]
    next_before_id: int | None


def loan_router(engine: Engine, signing: bytes) -> APIRouter:
    router = APIRouter(prefix="/api/v1")
    authenticated = Depends(principal_dependency(engine, signing))

    @router.post("/loans", status_code=201)
    def submit(
        command: LoanInput,
        request: Request,
        response: Response,
        principal: Principal = authenticated,
    ) -> Created:
        key, cents = intent_terms(request, command.amount)
        result = loans.submit(engine, principal, cents, key, UUID(request.state.request_id))
        if result.replayed:
            response.headers["Idempotency-Replayed"] = "true"
        return Created(loan_id=result.resource_id, amount_cents=result.amount_cents)

    @router.get("/loans/{loan_id}")
    def detail(loan_id: UUID, principal: Principal = authenticated) -> Detail:
        return Detail.model_validate(loans.retrieve(engine, principal, loan_id))

    @router.get("/admin/loans")
    def queue(
        principal: Principal = authenticated,
        status: Literal["pending", "approved"] | None = None,
        loan_id: UUID | None = None,
        limit: int = Query(25, ge=1, le=100),
        before_id: UUID | None = None,
    ) -> Queue:
        return Queue.model_validate(
            loans.queue(engine, principal, status, loan_id, limit, before_id)
        )

    @router.post("/admin/loans/{loan_id}/approve")
    def approve(loan_id: UUID, request: Request, principal: Principal = authenticated) -> Approved:
        result = loans.approve(engine, principal, loan_id, UUID(request.state.request_id))
        return Approved(loan_id=loan_id, movement_id=result.resource_id)

    @router.get("/admin/audit")
    def audit(
        principal: Principal = authenticated,
        limit: int = Query(25, ge=1, le=100),
        before_id: int | None = Query(None, ge=1, le=2**63 - 1),
    ) -> AuditPage:
        return AuditPage.model_validate(loans.audit_page(engine, principal, limit, before_id))

    return router
