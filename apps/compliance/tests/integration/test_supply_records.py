"""CMP.12 Done when: the export of a seed period holds every field of article 54c(2) of Reg.
282/2011 (VAT directive art. 242a) and an erasure request leaves the records in place. The export
reads the order snapshots and the VEN.12 identity, never a live price."""

import datetime as dt
from dataclasses import replace
from decimal import Decimal

import pytest

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.compliance import gdpr, supply_records
from apps.compliance import supply_records_engine as engine
from apps.core.audit import AuditContext
from apps.core.models import AuditLog, PlatformOperator
from apps.core.tests.factories import PlatformOperatorFactory
from apps.orders import amendment_engine as am
from apps.orders import services as order_services
from apps.orders import versions
from apps.orders.models import Order
from apps.orders.services import LineInput, VendorOrderInput
from apps.orders.tests.factories import OrderAmendmentFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory
from tests.i18n import other_language

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="system:test", source=AuditLog.Source.SYSTEM)
MARCH = (dt.date(2027, 3, 1), dt.date(2027, 3, 31))
COMMISSION = {
    "rule_id": "default",
    "version": 1,
    "percent": "10.00",
    "base": "goods",
    "fee_percent": "1.40",
    "fee_fixed": "0.25",
    "fee_base": "gross",
}


@pytest.fixture(autouse=True)
def operator() -> None:
    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=dt.datetime(2026, 1, 1, tzinfo=dt.UTC),
        legal_name="Platform Operator GmbH",
        vat_number="ATU99999999",
        business_time_zone="Europe/Rome",
    )


@pytest.fixture
def vendor() -> Vendor:
    return VendorFactory.create(italian_company=True, contact_email="shop@example.com")


def place(
    vendor: Vendor,
    *,
    paid_at: dt.datetime | None = dt.datetime(2027, 3, 15, 10, 0, tzinfo=dt.UTC),
    user: User | None = None,
    state: str = "closed",
    package_state: str = "completed",
    placed_at: dt.datetime | None = None,
) -> Order:
    sub = VendorOrderInput(
        vendor=vendor,
        lines=[
            LineInput(
                product=None,
                sku="S1",
                title="Brake pads",
                variant_label="Front",
                unit_price_net=Decimal("10.00"),
                quantity=2,
                tax_rate=Decimal("22"),
                tax_reason="domestic_vendor_country",
            )
        ],
        shipping_net=Decimal("5.00"),
        shipping_tax_rate=Decimal("22"),
        shipping_tax_reason="domestic_vendor_country",
        shipping_choice={"key": "std", "label": "Courier"},
        commission_snapshot=COMMISSION,
        state=package_state if paid_at else "pending",
    )
    placed = paid_at or dt.datetime(2027, 3, 15, 10, 0, tzinfo=dt.UTC)
    order, _ = order_services.create_order(
        email=user.email if user else "guest@example.com",
        language=other_language(),
        billing_address={"line1": "1 Via Test", "city": "Roma", "postcode": "00100"},
        billing_country="IT",
        shipping_address={"line1": "2 Via Test", "city": "Milano", "postcode": "20100"},
        shipping_country="IT",
        customer=user,
        customer_name="Mario Rossi",
        vendor_orders=[sub],
        ctx=CTX,
        state=state if paid_at else "checkout",
        legacy_wp_order_id=9000 + Order.objects.count() if paid_at else None,
        paid_at=paid_at,
        placed_at=placed_at,
        now=placed,
    )
    assert order is not None
    return order


def place_live(vendor: Vendor) -> tuple[dt.date, dt.date]:
    """An order placed and paid in this system (no legacy id), paid now: the period of its day."""
    order = place(vendor, paid_at=None)
    for state in ("awaiting_payment", "paid"):
        order_services.transition_order(order, state, ctx=CTX)
    day = versions.tax_date(order.vendor_orders.select_related("order").get())
    return day, day


def without_contact_freeze(monkeypatch: pytest.MonkeyPatch) -> None:
    """Orders built from now on carry the snapshot shape of before CMP.12 2a."""

    def identity_before_the_freeze(v: Vendor) -> dict[str, str]:
        return {
            "display_name": v.display_name,
            "legal_name": v.legal_name,
            "vat_number": v.vat_number,
            "country": str(v.country),
        }

    monkeypatch.setattr(order_services, "_vendor_identity", identity_before_the_freeze)


def test_the_export_of_a_seed_period_holds_every_article_54c2_field(vendor: Vendor) -> None:
    order = place(vendor)

    rows = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    assert [row["line_kind"] for row in rows] == ["goods", "shipping"]
    for row in rows:
        for item, columns in engine.ARTICLE_54C2.items():
            assert all(row[column] for column in columns), item
    goods = rows[0]
    assert goods["order_number"] == order.number
    assert goods["description"] == "Brake pads - Front"
    assert (goods["value_net"], goods["vat"], goods["value_gross"]) == ("20.00", "4.40", "24.40")
    assert goods["time_of_supply"] == "2027-03-15"
    assert (goods["dispatch_country"], goods["arrival_country"]) == ("IT", "IT")
    assert (goods["arrival_postcode"], goods["arrival_city"]) == ("20100", "Milano")
    assert goods["supplier_name"] == vendor.legal_name
    assert goods["supplier_vat_number"] == vendor.vat_number
    assert goods["supplier_tax_number"] == vendor.tax_code
    assert goods["supplier_bank_account"] == vendor.iban
    assert goods["supplier_electronic_address"] == "shop@example.com"
    assert "Rome" in goods["supplier_postal_address"]
    assert (goods["platform_name"], goods["platform_vat_number"]) == (
        "Platform Operator GmbH",
        "ATU99999999",
    )
    assert (rows[1]["value_net"], rows[1]["vat"]) == ("5.00", "1.10")


def test_only_the_vendors_paid_orders_of_the_period_are_listed(vendor: Vendor) -> None:
    kept = place(vendor)
    place(vendor, paid_at=None)  # never paid: no supply
    place(vendor, paid_at=dt.datetime(2027, 4, 2, 10, 0, tzinfo=dt.UTC))
    place(VendorFactory.create(italian_company=True))

    rows = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    assert {row["order_number"] for row in rows} == {kept.number}


def test_the_period_follows_the_recorded_tax_date_in_the_business_time_zone(
    vendor: Vendor,
) -> None:
    # 23:30 UTC on 31 March is 1 April in Rome: the tax date, so the April period.
    late = place(vendor, paid_at=dt.datetime(2027, 3, 31, 23, 30, tzinfo=dt.UTC))

    march = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)
    april = supply_records.export_supply_records(
        vendor, dt.date(2027, 4, 1), dt.date(2027, 4, 30), ctx=CTX
    )

    assert march == []
    assert {row["order_number"] for row in april} == {late.number}
    assert {row["time_of_supply"] for row in april} == {"2027-04-01"}


def test_the_export_reads_the_snapshot_not_the_live_vendor_name(vendor: Vendor) -> None:
    snapshot_name, snapshot_vat = vendor.legal_name, vendor.vat_number
    place(vendor)
    Vendor.objects.filter(pk=vendor.pk).update(legal_name="Renamed Srl", vat_number="IT0")

    [goods, _] = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    assert goods["supplier_name"] == snapshot_name
    assert goods["supplier_vat_number"] == snapshot_vat


def test_an_address_or_email_change_after_the_order_does_not_change_the_row(
    vendor: Vendor,
) -> None:
    period = place_live(vendor)
    [before, _] = supply_records.export_supply_records(vendor, *period, ctx=CTX)
    Vendor.objects.filter(pk=vendor.pk).update(
        registered_street="Via Nuova",
        registered_city="Napoli",
        registered_postal_code="80100",
        contact_email="new@example.com",
    )

    [after, _] = supply_records.export_supply_records(vendor, *period, ctx=CTX)

    assert after["supplier_postal_address"] == before["supplier_postal_address"]
    assert "Rome" in after["supplier_postal_address"]
    assert after["supplier_electronic_address"] == "shop@example.com"
    assert after["supplier_contact_source"] == engine.CONTACT_FROM_ORDER


def test_an_order_placed_before_the_freeze_exports_the_live_contact(
    vendor: Vendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    # An order built before CMP.12 2a froze only the name, VAT number and country; snapshots are
    # append-only, so such an order is never rewritten and the export reads VEN.12 for it.
    without_contact_freeze(monkeypatch)
    place(vendor)
    Vendor.objects.filter(pk=vendor.pk).update(
        registered_city="Napoli", contact_email="new@example.com"
    )

    [goods, shipping] = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    assert "Napoli" in goods["supplier_postal_address"]
    assert goods["supplier_electronic_address"] == "new@example.com"
    assert {goods["supplier_contact_source"], shipping["supplier_contact_source"]} == {
        engine.CONTACT_FROM_PROFILE
    }


def test_an_imported_legacy_order_says_its_contact_is_of_the_import_day(vendor: Vendor) -> None:
    # A legacy order is built at the import, so its snapshot holds the profile of that day, not
    # of the order day: its rows must not claim the contact was frozen with the order.
    place(vendor)  # a legacy id, as the import gives
    Vendor.objects.filter(pk=vendor.pk).update(contact_email="new@example.com")

    rows = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    assert {row["supplier_contact_source"] for row in rows} == {engine.CONTACT_FROM_IMPORT}
    assert {row["supplier_electronic_address"] for row in rows} == {"shop@example.com"}


@pytest.mark.parametrize("frozen_contact", [True, False], ids=["frozen", "before-the-freeze"])
def test_an_anonymised_order_exports_no_supplier_contact_not_todays_profile(
    vendor: Vendor, monkeypatch: pytest.MonkeyPatch, frozen_contact: bool
) -> None:
    """Past its retention the order is anonymised and its frozen contact dropped (orders 0026).
    The export must not fill the gap with today's VEN.12 profile, whatever shape the snapshot
    had: the address, e-mail, tax code and IBAN cells are empty and the source says why."""
    # Today's values exist, so an empty cell below is a choice.
    assert vendor.tax_code
    assert vendor.iban
    if not frozen_contact:
        without_contact_freeze(monkeypatch)
    paid = dt.datetime(2014, 3, 14, 10, 0, tzinfo=dt.UTC)  # retention ended 31 Dec 2024
    order = place(vendor, paid_at=paid, placed_at=paid)
    order_services.anonymise_order(order, ctx=CTX)
    order.refresh_from_db()
    assert order.privacy_status == "anonymized"
    assert "contact_email" not in order.vendor_orders.get().vendor_snapshot

    rows = supply_records.export_supply_records(
        vendor, dt.date(2014, 3, 1), dt.date(2014, 3, 31), ctx=CTX
    )

    assert rows
    for row in rows:
        assert row["supplier_contact_source"] == engine.CONTACT_ERASED
        assert row["supplier_postal_address"] == ""
        assert row["supplier_electronic_address"] == ""
        assert row["supplier_tax_number"] == ""  # read live only: today's, so never here
        assert row["supplier_bank_account"] == ""
        assert row["supplier_vat_number"] == vendor.vat_number  # the business identity stays


def test_one_export_holds_frozen_and_older_orders_each_with_its_source(
    vendor: Vendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    period = place_live(vendor)
    with monkeypatch.context() as patch:
        without_contact_freeze(patch)
        older = place_live(vendor)
    period = (min(period[0], older[0]), max(period[1], older[1]))  # around midnight: two days
    Vendor.objects.filter(pk=vendor.pk).update(
        registered_city="Napoli", contact_email="new@example.com"
    )

    rows = supply_records.export_supply_records(vendor, *period, ctx=CTX)

    by_source: dict[str, set[tuple[str, str]]] = {}
    for row in rows:
        by_source.setdefault(row["supplier_contact_source"], set()).add(
            (row["supplier_electronic_address"], row["supplier_postal_address"])
        )
    assert set(by_source) == {engine.CONTACT_FROM_ORDER, engine.CONTACT_FROM_PROFILE}
    [(frozen_email, frozen_office)] = by_source[engine.CONTACT_FROM_ORDER]
    [(live_email, live_office)] = by_source[engine.CONTACT_FROM_PROFILE]
    assert (frozen_email, live_email) == ("shop@example.com", "new@example.com")
    assert "Rome" in frozen_office
    assert "Napoli" in live_office


def test_a_snapshot_with_the_office_but_no_email_falls_back_on_both(
    vendor: Vendor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def office_only(v: Vendor) -> dict[str, object]:
        return {
            "display_name": v.display_name,
            "legal_name": v.legal_name,
            "vat_number": v.vat_number,
            "country": str(v.country),
            "registered_office": {**v.registered_office(), "city": "Frozen City"},
        }

    monkeypatch.setattr(order_services, "_vendor_identity", office_only)
    period = place_live(vendor)
    Vendor.objects.filter(pk=vendor.pk).update(contact_email="new@example.com")

    [goods, _] = supply_records.export_supply_records(vendor, *period, ctx=CTX)

    assert goods["supplier_contact_source"] == engine.CONTACT_FROM_PROFILE
    assert goods["supplier_electronic_address"] == "new@example.com"
    assert "Frozen City" not in goods["supplier_postal_address"]
    assert "Rome" in goods["supplier_postal_address"]


def test_the_tax_code_and_iban_are_still_read_live(vendor: Vendor) -> None:
    place(vendor)
    vendor.refresh_from_db()

    [goods, _] = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    assert goods["supplier_tax_number"] == vendor.tax_code
    assert goods["supplier_bank_account"] == vendor.iban


def test_an_erasure_request_leaves_the_records_in_place(vendor: Vendor) -> None:
    user = UserFactory.create(full_name="Mario Rossi", email="mario@example.com")
    place(vendor, user=user)
    before = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    gdpr.anonymise_customer(user, ctx=CTX)

    assert Order.objects.get().privacy_status == "restricted_tax_only"
    assert supply_records.export_supply_records(vendor, *MARCH, ctx=CTX) == before


def test_an_export_is_audited_without_the_record_contents(vendor: Vendor) -> None:
    place(vendor)

    supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    entry = AuditLog.objects.get(action=supply_records.ACTION_EXPORTED)
    assert entry.target_key == str(vendor.public_id)
    assert entry.after == {"first": "2027-03-01", "last": "2027-03-31", "packages": 1, "rows": 2}


def test_a_reversed_period_is_refused(vendor: Vendor) -> None:
    with pytest.raises(ValueError, match="period"):
        supply_records.export_supply_records(vendor, MARCH[1], MARCH[0], ctx=CTX)


def test_the_period_start_follows_the_business_time_zone_too(vendor: Vendor) -> None:
    # 23:30 UTC on 28 February is 1 March in Rome: the March period, not February.
    early = place(vendor, paid_at=dt.datetime(2027, 2, 28, 23, 30, tzinfo=dt.UTC))

    march = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)
    february = supply_records.export_supply_records(
        vendor, dt.date(2027, 2, 1), dt.date(2027, 2, 28), ctx=CTX
    )

    assert {row["order_number"] for row in march} == {early.number}
    assert {row["time_of_supply"] for row in march} == {"2027-03-01"}
    assert february == []


def amend(order: Order, *, extra_on: dt.date) -> None:
    """v2 of the order's package: one more unit of the goods line, taxed on `extra_on`."""
    sub = order.vendor_orders.get()
    v1 = sub.versions.get(number=1)
    snapshot = am.VersionSnapshot.from_json(v1.snapshot)
    [line] = snapshot.lines
    extra = replace(line.portions[0], net=Decimal("10.00"), tax=Decimal("2.20"), tax_on=extra_on)
    after = replace(snapshot, lines=(replace(line, quantity=3, portions=(*line.portions, extra)),))
    versions.create_next_version(
        sub,
        after,
        number=2,
        amendment=OrderAmendmentFactory.create(vendor_order=sub, from_version=v1),
        shipping_address=None,
    )


def test_an_amended_order_exports_its_current_version_in_the_period_of_v1(vendor: Vendor) -> None:
    order = place(vendor)
    amend(order, extra_on=dt.date(2027, 4, 3))

    march = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)
    april = supply_records.export_supply_records(
        vendor, dt.date(2027, 4, 1), dt.date(2027, 4, 30), ctx=CTX
    )

    goods = [row for row in march if row["line_kind"] == "goods"]
    assert {row["package_version"] for row in march} == {"2"}
    assert [(row["quantity"], row["value_net"], row["time_of_supply"]) for row in goods] == [
        ("3", "20.00", "2027-03-15"),
        ("3", "10.00", "2027-04-03"),
    ]
    assert april == []


def test_a_paid_then_cancelled_or_refunded_order_stays_with_its_state(vendor: Vendor) -> None:
    cancelled = place(vendor, state="cancelled", package_state="cancelled")
    refunded = place(vendor, state="refunded", package_state="refunded")

    rows = supply_records.export_supply_records(vendor, *MARCH, ctx=CTX)

    states = {(row["order_number"], row["package_state"]) for row in rows}
    assert states == {(cancelled.number, "cancelled"), (refunded.number, "refunded")}


def test_a_supply_paid_before_the_first_operator_uses_todays_operator(vendor: Vendor) -> None:
    paid = dt.datetime(2025, 6, 1, 10, 0, tzinfo=dt.UTC)
    assert not PlatformOperator.objects.filter(valid_from__lte=paid).exists()
    place(vendor, paid_at=paid)

    rows = supply_records.export_supply_records(
        vendor, dt.date(2025, 6, 1), dt.date(2025, 6, 30), ctx=CTX
    )

    assert rows
    assert {(row["platform_name"], row["platform_vat_number"]) for row in rows} == {
        ("Platform Operator GmbH", "ATU99999999")
    }
