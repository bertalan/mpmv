"""CMP.15: the Swiss small-consignment counter reads paid orders and its data through the
audited configuration service (article 20a of the Swiss VAT act, D-21)."""

import datetime as dt
import itertools
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from apps.compliance import services
from apps.compliance.models import SwissCounterConfig
from apps.compliance.tests.factories import SwissCounterConfigFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.validity import NoValidRow
from apps.orders.models import VendorOrder
from apps.orders.tests.factories import OrderFactory, OrderLineFactory, VendorOrderFactory

pytestmark = pytest.mark.django_db

D = Decimal
CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
START = dt.datetime(2025, 12, 1, tzinfo=dt.UTC)
_LEGACY_IDS = itertools.count(91000)


def configure(**fields: object) -> SwissCounterConfig:
    values: dict[str, object] = {
        "eur_chf_rate": D("0.94"),
        "import_vat_rate": D("8.1"),
        "valid_from": START,
        "reason": "Monthly rate",
    }
    values.update(fields)
    services.configure_swiss_counter(ctx=CTX, **values)  # type: ignore[arg-type]
    return services.swiss_counter_config(values["valid_from"])  # type: ignore[arg-type]


def sell(gross: str, *, paid: dt.datetime | None, country: str = "CH", **fields: object) -> None:
    """One paid consignment of `gross` EUR, exported without VAT, on one line."""
    amount = D(gross)
    # Only a migrated (legacy) order may carry its own `paid_at`; others get it from the database.
    order = OrderFactory.create(
        shipping_country=country,
        state="checkout" if paid is None else "paid",
        legacy_wp_order_id=None if paid is None else next(_LEGACY_IDS),
        paid_at=paid,
        customer_tax_status=fields.pop("tax_status", "b2c"),
        goods_net=amount,
        grand_total=amount,
    )
    state = fields.pop("state", None)
    sub = VendorOrderFactory.create(order=order, goods_net=amount, gross_total=amount, **fields)
    OrderLineFactory.create(
        vendor_order=sub,
        unit_price_net=amount,
        net_total=amount,
        tax_rate=D("0"),
        tax_reason="export",
        tax_amount=D("0.00"),
    )
    if state is not None:  # a later state, without walking the order flow
        VendorOrder.objects.filter(pk=sub.pk).update(state=state)


def test_seed_orders_above_and_below_the_chf_5_limit_count_correctly() -> None:
    configure()
    paid = dt.datetime(2026, 3, 1, 10, tzinfo=dt.UTC)
    sell("50.00", paid=paid)  # CHF 47.00, tax 3.81: counted
    sell("65.66", paid=paid)  # CHF 61.72, tax 5.00: counted
    sell("65.80", paid=paid)  # tax 5.01: not small
    sell("50.00", paid=paid, country="IT")  # not Swiss
    sell("50.00", paid=paid, country="DE")  # not Swiss
    sell("50.00", paid=paid, tax_status="b2b")  # not a consumer
    sell("50.00", paid=paid, state="cancelled")
    sell("50.00", paid=None)  # never paid

    counter = services.swiss_counter(2026)

    assert counter.total_chf == D("108.72")
    assert (counter.consignments, counter.small_consignments) == (3, 2)
    assert counter.threshold_chf == D("100000.00")


def test_a_liechtenstein_consignment_counts_as_swiss_territory() -> None:
    configure()
    paid = dt.datetime(2026, 3, 1, 10, tzinfo=dt.UTC)
    sell("50.00", paid=paid, country="LI")  # CHF 47.00, same VAT territory as Switzerland
    sell("50.00", paid=paid, country="AT")  # not counted

    counter = services.swiss_counter(2026)

    assert counter.total_chf == D("47.00")
    assert (counter.consignments, counter.small_consignments) == (1, 1)


def test_the_counter_restarts_on_1_january_in_the_business_zone() -> None:
    configure()
    sell("50.00", paid=dt.datetime(2026, 12, 31, 22, 59, tzinfo=dt.UTC))  # 23:59 in Rome
    sell("60.00", paid=dt.datetime(2026, 12, 31, 23, 0, tzinfo=dt.UTC))  # 2027 in Rome

    assert services.swiss_counter(2026).total_chf == D("47.00")
    assert services.swiss_counter(2027).total_chf == D("56.40")


def test_each_consignment_converts_at_the_rate_valid_when_it_was_paid() -> None:
    configure()
    configure(eur_chf_rate=D("1.00"), valid_from=dt.datetime(2026, 6, 1, tzinfo=dt.UTC))
    sell("50.00", paid=dt.datetime(2026, 5, 31, 12, tzinfo=dt.UTC))
    sell("50.00", paid=dt.datetime(2026, 6, 1, 12, tzinfo=dt.UTC))

    assert services.swiss_counter(2026).total_chf == D("97.00")


def test_a_sale_before_any_configuration_is_a_clear_error() -> None:
    configure(valid_from=dt.datetime(2026, 6, 1, tzinfo=dt.UTC))
    sell("50.00", paid=dt.datetime(2026, 5, 1, tzinfo=dt.UTC))

    with pytest.raises(NoValidRow):
        services.swiss_counter(2026)


def test_a_change_is_a_new_audited_version_and_dry_run_writes_nothing() -> None:
    first = configure()
    later = dt.datetime(2026, 2, 1, tzinfo=dt.UTC)

    preview = services.configure_swiss_counter(
        alert_levels=[60, 85],
        valid_from=later,
        reason="Owner wants earlier alerts",
        ctx=CTX,
        dry_run=True,
    )
    assert preview.summary() == {"create": 1, "update": 1, "delete": 0}
    assert SwissCounterConfig.objects.count() == 1

    services.configure_swiss_counter(
        alert_levels=[60, 85], valid_from=later, reason="Owner wants earlier alerts", ctx=CTX
    )

    first.refresh_from_db()
    assert first.valid_to == later
    current = services.swiss_counter_config(later)
    assert current.alert_levels == [60, 85]
    assert current.eur_chf_rate == D("0.94")  # copied from the latest version
    entry = AuditLog.objects.filter(action=services.SWISS_CONFIG_CHANGED).latest("id")
    assert entry.after is not None
    assert entry.after["alert_levels"] == [60, 85]
    assert entry.after["reason"] == "Owner wants earlier alerts"
    assert entry.before is not None
    assert entry.before["alert_levels"] == [70, 90]


@pytest.mark.parametrize(
    ("fields", "key"),
    [
        ({"alert_levels": [70, 70]}, "alert_levels"),
        ({"alert_levels": []}, "alert_levels"),
        ({"reason": " "}, "reason"),
        ({"eur_chf_rate": D("0")}, "eur_chf_rate"),
    ],
)
def test_invalid_changes_are_refused(fields: dict[str, object], key: str) -> None:
    with pytest.raises(ValidationError) as exc:
        configure(**fields)
    assert key in exc.value.message_dict


def test_the_first_version_needs_the_rates() -> None:
    with pytest.raises(ValidationError) as exc:
        services.configure_swiss_counter(
            import_vat_rate=D("8.1"), valid_from=START, reason="Start", ctx=CTX
        )
    assert "eur_chf_rate" in exc.value.message_dict


def test_the_counter_data_valid_at_a_moment() -> None:
    row = SwissCounterConfigFactory.create()
    assert services.swiss_counter_config(dt.datetime(2026, 1, 1, tzinfo=dt.UTC)) == row
    with pytest.raises(NoValidRow):
        services.swiss_counter_config(dt.datetime(2019, 1, 1, tzinfo=dt.UTC))
