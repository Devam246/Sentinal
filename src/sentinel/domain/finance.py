"""Shared financial bounds and the loan transition guard."""

from sentinel.domain.money import MAX_CENTS


class FinancialError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def require_amount(cents: int) -> None:
    if type(cents) is not int or not 1 <= cents <= MAX_CENTS:
        raise FinancialError("INVALID_INPUT")


def require_pending(status: str) -> None:
    if status != "pending":
        raise FinancialError("LOAN_NOT_PENDING")
