"""VEN.8: the fake provider lists its transfers and reversals for the nightly reconciliation."""

import datetime as dt
import secrets
from decimal import Decimal

from apps.payments.engine import (
    MovementKind,
    PaymentRequest,
    TransferMovement,
    TransferMovementReader,
    TransferRequest,
    TransferReversal,
    VendorShare,
)
from apps.payments.fake import FakePaymentProvider

HOUR = dt.timedelta(hours=1)


def paid_transfer(provider: FakePaymentProvider, account: str) -> str:
    payment = provider.create_payment(
        PaymentRequest(
            "ORD-1",
            "EUR",
            Decimal("50.00"),
            [VendorShare(account, Decimal("45.00"))],
            Decimal("5.00"),
            secrets.token_hex(8),
        )
    )
    result = provider.transfer(
        TransferRequest(
            "ORD-1",
            payment.provider_ref,
            payment.charge_ref,
            account,
            Decimal("45.00"),
            "EUR",
            secrets.token_hex(8),
        )
    )
    return result.transfer_ref


def test_the_fake_lists_its_transfers_and_reversals_in_the_window() -> None:
    provider = FakePaymentProvider()
    assert isinstance(provider, TransferMovementReader)
    account = f"acct_{secrets.token_hex(8)}"
    transfer_ref = paid_transfer(provider, account)
    (reversal_ref,) = provider.reverse_transfers(
        idempotency_key=secrets.token_hex(8),
        currency="EUR",
        reversals=[TransferReversal(transfer_ref, Decimal("10.00"))],
    )
    now = dt.datetime.now(dt.UTC)

    listed = provider.list_transfer_movements(since=now - HOUR, until=now + HOUR)

    sent, back = sorted(listed, key=lambda m: m.kind != MovementKind.TRANSFER)
    assert (sent.ref, sent.kind, sent.account_ref, sent.amount) == (
        transfer_ref,
        MovementKind.TRANSFER,
        account,
        Decimal("45.00"),
    )
    assert (back.ref, back.kind, back.transfer_ref, back.account_ref, back.amount) == (
        reversal_ref,
        MovementKind.REVERSAL,
        transfer_ref,
        account,
        Decimal("10.00"),
    )
    assert not provider.list_transfer_movements(since=now + HOUR, until=now + 2 * HOUR)


def test_a_simulated_movement_is_listed_like_a_real_one() -> None:
    provider = FakePaymentProvider()
    at = dt.datetime(2026, 1, 2, 3, tzinfo=dt.UTC)
    made = TransferMovement(
        f"tr_{secrets.token_hex(8)}", MovementKind.TRANSFER, "acct", Decimal("1.00"), "eur", at
    )

    provider.simulate_movement(made)

    assert provider.list_transfer_movements(since=at, until=at + HOUR) == [made]
    assert not provider.list_transfer_movements(since=at - HOUR, until=at)  # the end is open
