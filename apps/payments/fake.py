"""In-memory payment provider for tests and local development (PAY.5).

The only double the project allows for a payment provider: tests mock the provider through the
`PaymentProvider` interface, never Stripe's SDK. It makes no network call and holds no secret;
the webhook "signature" is an HMAC over a key generated for the instance.
"""

import hashlib
import hmac
import json
import secrets
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal

from .engine import (
    FeeCollection,
    InvalidSignature,
    MovementKind,
    PaymentMismatch,
    PaymentRequest,
    PaymentResult,
    PaymentStatus,
    PayoutRecord,
    ProviderError,
    RefundRequest,
    RefundResult,
    TransferConflict,
    TransferMovement,
    TransferRequest,
    TransferResult,
    TransferReversal,
    WebhookEvent,
    validate_payment_request,
)


class FakePaymentProvider:
    code = "fake"
    fee_collection = FeeCollection.SPLIT_AT_SOURCE
    collects_on_operator_account = False
    refund_cost = Decimal("0.30")

    def __init__(self) -> None:
        self.webhook_key = secrets.token_bytes(32)
        self._payments: dict[str, tuple[PaymentRequest, PaymentResult]] = {}
        self._by_key: dict[str, str] = {}
        self._refunds: dict[str, RefundResult] = {}
        self._refunded: dict[str, Decimal] = {}
        self._payouts: list[PayoutRecord] = []
        self._transfers: dict[str, TransferResult] = {}
        # (payment, vendor order) -> (destination, transfer): one transfer per vendor order
        self._by_reference: dict[tuple[str, str], tuple[str, TransferResult]] = {}
        self.reversed_transfers: list[str] = []
        self._movements: dict[str, TransferMovement] = {}  # VEN.8, by provider reference

    def supported_methods(self) -> Sequence[str]:
        return ("card",)

    def create_payment(self, request: PaymentRequest) -> PaymentResult:
        if request.idempotency_key in self._by_key:
            return self._payments[self._by_key[request.idempotency_key]][1]
        problems = validate_payment_request(request)
        if problems:
            raise ProviderError("; ".join(problems))
        if request.method not in self.supported_methods():
            raise ProviderError(f"unsupported method {request.method}")
        ref = f"fake_pay_{len(self._payments) + 1}"
        charge = f"fake_ch_{len(self._payments) + 1}"
        transfers = tuple(f"{ref}_tr_{i}" for i, _ in enumerate(request.shares, start=1))
        result = PaymentResult(
            ref,
            PaymentStatus.SUCCEEDED,
            charge,
            transfers,
            client_secret=f"{ref}_secret_{secrets.token_urlsafe(12)}",
        )
        self._payments[ref] = (request, result)
        self._by_key[request.idempotency_key] = ref
        for transfer, share in zip(transfers, request.shares, strict=True):
            self._payouts.append(
                PayoutRecord(
                    transfer,
                    share.vendor_account_ref,
                    share.amount,
                    request.currency,
                    datetime.now().astimezone(),
                    ref,
                )
            )
        return result

    def transfer(self, request: TransferRequest) -> TransferResult:
        if request.idempotency_key in self._transfers:
            return self._transfers[request.idempotency_key]
        if request.provider_ref not in self._payments:
            raise ProviderError("unknown payment")
        if request.amount <= 0:
            raise ProviderError("transfer amount must be positive")
        made = self._by_reference.get((request.provider_ref, request.reference))
        if request.reference and made is not None and made[0] != request.vendor_account_ref:
            raise TransferConflict(
                "a transfer of this vendor order to another account exists",
                transfer_ref=made[1].transfer_ref,
            )
        result = TransferResult(f"fake_tr_x{len(self._transfers) + 1}", request.amount)
        self._transfers[request.idempotency_key] = result
        if request.reference:
            self._by_reference[(request.provider_ref, request.reference)] = (
                request.vendor_account_ref,
                result,
            )
        self._payouts.append(
            PayoutRecord(
                result.transfer_ref,
                request.vendor_account_ref,
                request.amount,
                request.currency,
                datetime.now().astimezone(),
                request.provider_ref,
            )
        )
        self.simulate_movement(
            TransferMovement(
                result.transfer_ref,
                MovementKind.TRANSFER,
                request.vendor_account_ref,
                request.amount,
                request.currency,
                datetime.now().astimezone(),
            )
        )
        return result

    def refunded_amount(self, *, provider_ref: str, charge_ref: str, currency: str) -> Decimal:
        return self._refunded.get(provider_ref, Decimal("0"))

    def payment_client_secret(self, provider_ref: str, order_ref: str) -> str:
        if (
            provider_ref not in self._payments
            or self._payments[provider_ref][0].order_ref != order_ref
        ):
            raise PaymentMismatch(provider_ref)
        return self._payments[provider_ref][1].client_secret

    def refund(self, request: RefundRequest) -> RefundResult:
        key = f"refund:{request.idempotency_key}"
        if key in self._refunds:
            return self._refunds[key]
        if request.provider_ref not in self._payments:
            raise ProviderError("unknown payment")
        paid, result = self._payments[request.provider_ref]
        already = self._refunded.get(request.provider_ref, Decimal("0"))
        if request.amount <= 0 or already + request.amount > paid.amount:
            raise ProviderError("refund exceeds the payment")
        self._refunded[request.provider_ref] = already + request.amount
        reversal_refs: tuple[str, ...] = ()
        if request.reversals is not None:
            reversal_refs = self._reverse(request.reversals, request.currency)
        elif request.reverse_vendor_shares:
            self.reversed_transfers.extend(result.transfer_refs)
        refund = RefundResult(
            f"fake_re_{len(self._refunds) + 1}", request.amount, self.refund_cost, reversal_refs
        )
        self._refunds[key] = refund
        return refund

    def reverse_transfers(
        self, *, idempotency_key: str, currency: str, reversals: Sequence[TransferReversal]
    ) -> Sequence[str]:
        return self._reverse(reversals, currency)

    def _reverse(self, reversals: Sequence[TransferReversal], currency: str) -> tuple[str, ...]:
        self.reversed_transfers.extend(r.transfer_ref for r in reversals)
        refs = tuple(f"fake_trr_{r.transfer_ref}" for r in reversals)
        for ref, reversal in zip(refs, reversals, strict=True):
            sent = self._movements.get(reversal.transfer_ref)
            self.simulate_movement(
                TransferMovement(
                    ref,
                    MovementKind.REVERSAL,
                    sent.account_ref if sent else "",
                    reversal.amount,
                    currency,
                    datetime.now().astimezone(),
                    reversal.transfer_ref,
                )
            )
        return refs

    def list_transfer_movements(
        self, *, since: datetime, until: datetime
    ) -> list[TransferMovement]:
        return [m for m in self._movements.values() if since <= m.created_at < until]

    def simulate_movement(self, movement: TransferMovement) -> None:
        """Test seam (VEN.8): a movement as the provider would list it, e.g. one made in the
        provider's dashboard with no platform call. A later one with the same reference wins."""
        self._movements[movement.ref] = movement

    def list_payouts(self, since: datetime) -> Sequence[PayoutRecord]:
        return [payout for payout in self._payouts if payout.paid_at >= since]

    def sign(self, body: bytes) -> str:
        return hmac.new(self.webhook_key, body, hashlib.sha256).hexdigest()

    def parse_webhook(self, body: bytes, signature: str) -> WebhookEvent:
        if not hmac.compare_digest(self.sign(body), signature):
            raise InvalidSignature("signature does not match")
        data = json.loads(body)
        return WebhookEvent(str(data["id"]), str(data["type"]), dict(data.get("data", {})))
