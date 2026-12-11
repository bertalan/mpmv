"""factory_boy factories for the ledger (VEN.4). Synthetic values only.

`LedgerEntryFactory` makes a 10.00 EUR sale credit for a new vendor under the open-ended platform
operator row (made if missing), with a distinct idempotency key. It goes through
`services.record_entry`, the only writer, so the running balance and the audit entry are real.
"""

import datetime as dt
from decimal import Decimal
from typing import Any

import factory
from factory.django import DjangoModelFactory

from apps.core.audit import AuditContext
from apps.core.models import PlatformOperator
from apps.core.tests.factories import PlatformOperatorFactory
from apps.ledger import services
from apps.ledger.models import (
    EntryExternalRef,
    LedgerEntry,
    ReconciliationAnomaly,
    ReconciliationRun,
    Refund,
    RefundChannel,
)
from apps.orders.tests.factories import VendorOrderFactory
from apps.vendors.tests.factories import VendorFactory


def _open_operator() -> PlatformOperator:
    """The open-ended operator row, made once (rows of one period may not overlap)."""
    return PlatformOperator.objects.filter(valid_to__isnull=True).first() or (
        PlatformOperatorFactory.create(
            valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC), open_ended=True
        )
    )


class LedgerEntryFactory(DjangoModelFactory[LedgerEntry]):
    class Meta:
        model = LedgerEntry
        skip_postgeneration_save = True

    vendor = factory.SubFactory(VendorFactory)
    kind = "sale"
    amount = Decimal("10.00")
    idempotency_key = factory.Sequence(lambda n: f"test-entry-{n}")
    platform_entity = None  # the open-ended operator row when created, an unsaved one when built

    @classmethod
    def _build(cls, model_class: type[LedgerEntry], *args: Any, **kwargs: Any) -> LedgerEntry:
        if kwargs.get("platform_entity") is None:
            kwargs["platform_entity"] = PlatformOperatorFactory.build()
        # Keyword arguments only: the factory declares no positional ones, and with a cold cache
        # the django-stubs plugin types a `*args` spread against the model's first field (`id`).
        return model_class(**kwargs)

    @classmethod
    def _create(cls, model_class: type[LedgerEntry], *args: Any, **kwargs: Any) -> LedgerEntry:
        ctx = AuditContext(actor_label="system:test", source="system")
        kwargs["platform_entity"] = kwargs["platform_entity"] or _open_operator()
        services.record_entry(
            kwargs["vendor"],
            kind=kwargs["kind"],
            amount=kwargs["amount"],
            idempotency_key=kwargs["idempotency_key"],
            ctx=ctx,
            platform_entity=kwargs["platform_entity"],
            vendor_order=kwargs.get("vendor_order"),
            external_ref=kwargs.get("external_ref", ""),
        )
        return LedgerEntry.objects.get(idempotency_key=kwargs["idempotency_key"])


class EntryExternalRefFactory(DjangoModelFactory[EntryExternalRef]):
    """PAY.8: a transfer reversal posted without a reference, linked to a later one. Goes through
    `services.link_external_ref`, the writer the retry uses, so the audit entry is real."""

    class Meta:
        model = EntryExternalRef
        skip_postgeneration_save = True

    entry = factory.SubFactory(LedgerEntryFactory, kind="transfer_reversal")
    external_ref = factory.Sequence(lambda n: f"trr_test{n}")

    @classmethod
    def _create(
        cls, model_class: type[EntryExternalRef], *args: Any, **kwargs: Any
    ) -> EntryExternalRef:
        ctx = AuditContext(actor_label="system:test", source="system")
        services.link_external_ref(kwargs["entry"], kwargs["external_ref"], ctx=ctx)
        return EntryExternalRef.objects.get(entry=kwargs["entry"])


class RefundFactory(DjangoModelFactory[Refund]):
    """An outside-the-platform mark (D-41): moves no money, so it needs no provider or ledger
    line. The vendor order belongs to `vendor`."""

    class Meta:
        model = Refund
        skip_postgeneration_save = True

    vendor = factory.SubFactory(VendorFactory)
    vendor_order = factory.SubFactory(VendorOrderFactory, vendor=factory.SelfAttribute("..vendor"))
    channel = RefundChannel.OUTSIDE_PLATFORM
    idempotency_key = factory.Sequence(lambda n: f"test-refund-{n}")
    request = factory.LazyFunction(lambda: {"mode": "amount", "lines": [], "amount": "5.00"})
    refunded_gross = Decimal("5.00")
    declared_date = factory.LazyFunction(dt.date.today)
    declared_method = "bank transfer"


class ReconciliationRunFactory(DjangoModelFactory[ReconciliationRun]):
    """One nightly run; each row gets its own one-day window (one run per provider and night)."""

    class Meta:
        model = ReconciliationRun
        skip_postgeneration_save = True

    provider = "test-provider"
    window_start = factory.Sequence(
        lambda n: dt.datetime(2024, 1, 1, tzinfo=dt.UTC) + dt.timedelta(days=n)
    )
    window_end = factory.LazyAttribute(lambda o: o.window_start + dt.timedelta(days=1))
    matched = 0
    pending = 0
    ledger_net = Decimal("0.00")
    provider_net = Decimal("0.00")


class ReconciliationAnomalyFactory(DjangoModelFactory[ReconciliationAnomaly]):
    class Meta:
        model = ReconciliationAnomaly
        skip_postgeneration_save = True

    run = factory.SubFactory(ReconciliationRunFactory)
    kind = "missing_in_ledger"
    ref = factory.Sequence(lambda n: f"test-ref-{n}")
    provider_amount = Decimal("10.00")
