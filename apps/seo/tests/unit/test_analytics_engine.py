"""SEO.5: analytics event mapping, PII absence and consent gating are pure."""

import json
from decimal import Decimal

import pytest

from apps.seo import analytics_engine as ae
from apps.seo import engine
from apps.seo.analytics import AnalyticsProvider

ITEMS = [
    ae.AnalyticsItem("SKU-1", 2, Decimal("10.005")),
    ae.AnalyticsItem("SKU-2", 1, Decimal("3.10")),
]


def decided(*granted: str) -> engine.ConsentState:
    return engine.ConsentState(True, frozenset(granted), engine.BANNER_VERSION, "a" * 32)


@pytest.mark.parametrize("name", ae.EVENTS)
def test_every_event_maps_with_strings_for_money(name: str) -> None:
    payload = ae.build_event(
        name, ITEMS, currency="EUR", transaction_code="Zx9-abc", order_number="ORD-100"
    )
    assert payload["event"] == name
    assert payload["currency"] == "EUR"
    assert payload["value"] == "23.11"  # 20.01 + 3.10, each line rounded half up
    assert payload["items"][0] == {"item_id": "SKU-1", "quantity": 2, "price": "10.01"}
    assert all(isinstance(i["price"], str) for i in payload["items"])


def test_currency_is_an_input_not_a_literal() -> None:
    assert ae.build_event(ae.VIEW_ITEM, ITEMS, currency="CHF")["currency"] == "CHF"
    for bad in ("", "eur", "EURO", "€"):
        with pytest.raises(ae.AnalyticsError):
            ae.build_event(ae.VIEW_ITEM, ITEMS, currency=bad)


def test_floats_and_negative_amounts_are_refused() -> None:
    with pytest.raises(ae.AnalyticsError):
        ae.money(1.5)  # type: ignore[arg-type]
    with pytest.raises(ae.AnalyticsError):
        ae.money(Decimal("-1"))
    with pytest.raises(ae.AnalyticsError):
        ae.money(Decimal("NaN"))


def test_purchase_needs_an_anonymous_code_that_hides_the_order_number() -> None:
    with pytest.raises(ae.AnalyticsError):
        ae.build_event(ae.PURCHASE, ITEMS, currency="EUR")
    for code in ("ORD-100", "xORD-100x", "ORD"):
        with pytest.raises(ae.AnalyticsError):
            ae.build_event(
                ae.PURCHASE, ITEMS, currency="EUR", transaction_code=code, order_number="ORD-100"
            )
    ok = ae.build_event(
        ae.PURCHASE,
        ITEMS,
        currency="EUR",
        transaction_code="k3j9",
        order_number="ORD-100",
        shipping=Decimal("4.9"),
        tax=Decimal("1.234"),
    )
    assert (ok["transaction_code"], ok["shipping"], ok["tax"]) == ("k3j9", "4.90", "1.23")


def test_only_purchase_carries_a_transaction() -> None:
    payload = ae.build_event(ae.ADD_TO_CART, ITEMS, currency="EUR", transaction_code="k3j9")
    assert "transaction_code" not in payload


@pytest.mark.parametrize(
    "bad_id", ["", "a@b.example", "Mario Rossi", "via Roma 1", "198.51.100.7 x", "x" * 65]
)
def test_free_text_item_ids_are_refused(bad_id: str) -> None:
    with pytest.raises(ae.AnalyticsError):
        ae.build_event(ae.VIEW_ITEM, [ae.AnalyticsItem(bad_id, 1, Decimal("1"))], currency="EUR")


def test_bad_quantities_and_item_counts_are_refused() -> None:
    for qty in (0, -1, True):
        with pytest.raises(ae.AnalyticsError):
            ae.build_event(ae.VIEW_ITEM, [ae.AnalyticsItem("A", qty, Decimal("1"))], currency="EUR")
    with pytest.raises(ae.AnalyticsError):
        ae.build_event(ae.VIEW_ITEM, [], currency="EUR")
    with pytest.raises(ae.AnalyticsError):
        ae.build_event("click", ITEMS, currency="EUR")


def test_payload_has_a_fixed_key_set_and_no_personal_data() -> None:
    pii = ["mario.rossi@example.test", "Mario Rossi", "Via Roma 1", "198.51.100.7"]
    payload = ae.build_event(
        ae.PURCHASE,
        ITEMS,
        currency="EUR",
        transaction_code="k3j9",
        order_number="ORD-100",
    )
    text = json.dumps(payload)
    for value in pii:
        assert value not in text
    assert set(payload) == {
        "event",
        "currency",
        "value",
        "items",
        "transaction_code",
        "shipping",
        "tax",
    }
    assert all(set(i) == {"item_id", "quantity", "price"} for i in payload["items"])
    for forbidden in ("email", "name", "address", "ip", "user", "make", "model", "year"):
        assert forbidden not in payload


def test_no_consent_no_event() -> None:
    payload = ae.build_event(ae.VIEW_ITEM, ITEMS, currency="EUR")
    assert ae.gated_event(engine.UNDECIDED, payload) is None
    assert ae.gated_event(decided(), payload) is None
    assert ae.gated_event(decided(engine.MARKETING, engine.PREFERENCES), payload) is None


def test_statistics_consent_lets_the_event_through() -> None:
    payload = ae.build_event(ae.VIEW_ITEM, ITEMS, currency="EUR")
    assert ae.gated_event(decided(engine.STATISTICS), payload) is payload


def test_a_stale_banner_version_counts_as_no_consent() -> None:
    cookie = engine.encode_cookie(decided(engine.STATISTICS))
    stale = engine.parse_cookie(cookie, banner_version="2")
    assert not ae.may_fire(stale)


def test_necessary_or_unknown_is_not_an_analytics_category() -> None:
    assert not ae.may_fire(engine.UNDECIDED, engine.NECESSARY)
    assert not ae.may_fire(decided(engine.STATISTICS), "unknown")


def test_consent_free_skips_the_choice_but_never_an_opt_out() -> None:
    assert ae.may_fire(engine.UNDECIDED, consent_free=True)
    assert not ae.may_fire(engine.UNDECIDED, consent_free=True, opted_out=True)
    assert not ae.may_fire(decided(engine.STATISTICS), opted_out=True)


def test_provider_interface_is_abstract_and_sends_nothing_by_default() -> None:
    with pytest.raises(TypeError):
        AnalyticsProvider()  # type: ignore[abstract]

    class Fake(AnalyticsProvider):
        name = "fake"

        def client_config(self) -> dict[str, object]:
            return {}

        def csp_sources(self) -> dict[str, tuple[str, ...]]:
            return {}

        def map_event(self, payload: dict[str, object]) -> dict[str, object]:
            return dict(payload)

    fake = Fake()
    assert not fake.consent_free_capable
    assert fake.consent_category == engine.STATISTICS
    fake.send_purchase({})
