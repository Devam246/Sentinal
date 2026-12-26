"""Direct calls only. No app, server, sockets or changes to runtime configuration."""

from uuid import UUID

import pytest

from sentinel.domain import access, finance


def observes_denial(guard, argument, exception):
    try:
        guard(argument)
    except exception:
        return True
    return False


@pytest.mark.parametrize(
    ("module", "name", "argument", "exception"),
    [
        (
            access,
            "require_admin",
            access.Principal(UUID(int=1), UUID(int=2), "customer"),
            access.Forbidden,
        ),
        (finance, "require_amount", 0, finance.FinancialError),
        (finance, "require_pending", "approved", finance.FinancialError),
    ],
    ids=["role", "amount", "state"],
)
def test_sensitivity(monkeypatch, module, name, argument, exception):
    def oracle():
        assert observes_denial(getattr(module, name), argument, exception), (
            "missing expected rejection"
        )

    oracle()
    with monkeypatch.context() as isolated:
        isolated.setattr(module, name, lambda _: None)
        with pytest.raises(AssertionError, match="missing expected rejection"):
            oracle()
    oracle()
