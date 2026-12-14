"""VEN.11: the vendor owner withdraws a pending regime change request. No ORM."""

import pytest

from apps.tax import engine


def test_only_a_pending_request_can_be_withdrawn() -> None:
    engine.check_withdrawable(engine.PENDING)


@pytest.mark.parametrize("status", ["approved", "rejected", "withdrawn"])
def test_a_closed_request_cannot_be_withdrawn(status: str) -> None:
    with pytest.raises(engine.RequestNotPending, match=status):
        engine.check_withdrawable(status)
