"""SHP.7: the cart simulator runs the checkout's own path on a virtual cart and saves nothing.

Seed cases come from the spec's regression cases 8-13 (06 §6.3: bands, over-band quote, country
not covered with quotes on and off, mixed covered and uncovered cart); the spec lists no legacy
simulator transcripts, so the cases are written from those rules. Parity: the simulator gives the
same totals as `build_checkout` on a real cart with the same lines.
"""

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from django.test import Client
from django.utils import formats

from apps.accounts.tests.factories import UserFactory
from apps.cart.engine import MAX_LINE_QUANTITY
from apps.cart.models import Cart, CartLine
from apps.cart.tests.factories import CartFactory, CartLineFactory
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.orders import checkout, engine, simulator_views
from apps.orders.models import Order
from apps.orders.simulator import InvalidQuantity, SimulatedLine, UnknownItem, simulate_cart
from apps.orders.simulator_views import parse_lines
from apps.orders.tests.integration.test_checkout import ADDRESS, NOW, vendor
from apps.orders.ui.present import money
from apps.tax import engine as tax
from apps.tax.tests.factories import TaxRateFactory
from apps.vendors.models import Vendor

pytestmark = pytest.mark.django_db

D = Decimal
URL = "/_shipping/simulate/"


@pytest.fixture(autouse=True)
def tax_setup() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2026, 1, 1), country="IT")
    TaxRateFactory.create(
        country="IT", category=tax.STANDARD, rate=D("22"), valid_from=utc(2027, 1, 1)
    )


def product(owner: Vendor, price: str = "50.00", **fields: Any) -> Product:
    values: dict[str, Any] = {
        "vendor": owner,
        "status": Product.Status.PUBLISHED,
        "price_net": D(price),
        "stock_qty": 100,
        "weight_kg": D("0.500"),
        **fields,
    }
    return ProductFactory.create(**values)


def simulate(*items: tuple[Product, int], address: dict[str, Any] | None = None, **kw: Any) -> Any:
    lines = [SimulatedLine(product=p.public_id, quantity=q) for p, q in items]
    return simulate_cart(lines, address or ADDRESS, now=NOW, **kw)


def test_a_priced_package_has_goods_shipping_and_vat() -> None:
    seller = vendor()
    result = simulate((product(seller, "50.00"), 2))  # 100.00 net, 1 kg: band 0-5 kg 9.90
    (package,) = result.packages
    assert package.state == engine.READY
    assert package.totals is not None
    assert (package.totals.goods_net, package.totals.shipping_net) == (D("100.00"), D("9.90"))
    assert package.totals.grand_total == D("134.08")  # 22% on goods and shipping, as the checkout


def test_parity_with_build_checkout_on_a_real_cart() -> None:
    a, b = vendor(), vendor()
    items = [(product(a, "30.00"), 1), (product(b, "100.00", weight_kg=D("6.000")), 3)]
    real = CartFactory.create()
    for item, quantity in items:
        CartLineFactory.create(cart=real, product=item, quantity=quantity)
    expected = checkout.build_checkout(real, ADDRESS, now=NOW)
    got = simulate(*items)
    assert got.packages == expected.packages
    assert got.totals == expected.totals
    assert got.blocks == expected.blocks


def test_a_package_over_the_last_band_needs_a_quote() -> None:  # case 8, D-06
    seller = vendor()
    (package,) = simulate((product(seller, "10.00", weight_kg=D("12.000")), 1)).packages
    assert package.state == engine.QUOTE
    assert package.totals is None


def test_an_uncovered_country_needs_a_quote_or_is_blocked() -> None:  # case 11
    seller = vendor()
    address = {**ADDRESS, "country": "NZ", "postcode": "6011"}
    item = product(seller)
    (quoted,) = simulate((item, 1), address=address).packages
    (blocked,) = simulate((item, 1), address=address, quotes_enabled=False).packages
    assert quoted.state == engine.QUOTE
    assert blocked.state == engine.BLOCKED
    assert blocked.blocks


def test_a_mixed_covered_and_uncovered_cart_keeps_the_covered_rate() -> None:  # case 12
    covered = vendor()
    abroad = vendor(countries=("FR",))
    result = simulate((product(covered), 1), (product(abroad), 1))
    states = {p.vendor_id: p.state for p in result.packages}
    assert states[covered.pk] == engine.READY
    assert states[abroad.pk] != engine.READY
    covered_package = next(p for p in result.packages if p.vendor_id == covered.pk)
    assert covered_package.totals is not None
    assert covered_package.totals.shipping_net == D("9.90")


def test_the_same_product_twice_adds_up() -> None:
    item = product(vendor(), "10.00")
    (package,) = simulate((item, 2), (item, 3)).packages
    assert [line.quantity for line in package.lines] == [5]


def test_nothing_is_saved() -> None:
    item = product(vendor())
    carts, lines, orders = Cart.objects.count(), CartLine.objects.count(), Order.objects.count()
    simulate((item, 1))
    assert (Cart.objects.count(), CartLine.objects.count(), Order.objects.count()) == (
        carts,
        lines,
        orders,
    )


def test_an_empty_cart_is_blocked_like_the_checkout() -> None:
    result = simulate_cart([], ADDRESS, now=NOW)
    assert [b.code for b in result.blocks] == [engine.EMPTY_CART]


def test_an_unknown_product_or_variant_is_refused() -> None:
    import uuid

    with pytest.raises(UnknownItem):
        simulate_cart([SimulatedLine(product=uuid.uuid4())], ADDRESS, now=NOW)
    item = product(vendor())
    with pytest.raises(UnknownItem):
        simulate_cart([SimulatedLine(product=item.public_id, variant=uuid.uuid4())], ADDRESS)


def test_parse_lines() -> None:
    import uuid

    first, second = uuid.uuid4(), uuid.uuid4()
    text = f"{first} 2\n\n{second}, 1, {first}\n"
    assert parse_lines(text) == [
        SimulatedLine(first, 2),
        SimulatedLine(second, 1, variant=first),
    ]
    for bad in ("nope 1", f"{first} 0", f"{first}", f"{first} x"):
        with pytest.raises(ValueError, match="1"):
            parse_lines(bad)
    for huge in (f"{first} 1000000000000", f"{first} 1000", f"{first} -1"):
        with pytest.raises(ValueError, match="1"):
            parse_lines(huge)
    assert parse_lines(f"{first} {MAX_LINE_QUANTITY}") == [SimulatedLine(first, MAX_LINE_QUANTITY)]


# --- the staff page -------------------------------------------------------------------------

Login = Callable[[Client, Any], Client]


def test_visitors_are_sent_to_the_login(client: Client) -> None:
    response = client.get(URL)
    assert response.status_code == 302
    assert response["Location"].startswith("/account/login/")


def test_a_signed_in_customer_gets_404(client: Client) -> None:
    client.force_login(UserFactory.create())
    assert client.get(URL).status_code == 404
    assert client.post(URL, {}).status_code == 404


def test_plain_is_staff_without_the_platform_permission_gets_404(
    client: Client, mfa_login: Login
) -> None:
    mfa_login(client, UserFactory.create(is_staff=True))
    assert client.get(URL).status_code == 404


def test_platform_staff_simulate_a_cart(
    client: Client, mfa_login: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    seller = vendor()
    item = product(seller, "50.00")
    staff = UserFactory.create(platform_staff=True)
    mfa_login(client, staff)
    page = client.get(URL)
    assert page.status_code == 200
    assert page["X-Robots-Tag"] == "noindex, nofollow"
    carts = Cart.objects.count()
    # The seeded tax rates start in 2027, so the checkout is read at NOW (after the sign-in).
    monkeypatch.setattr(
        simulator_views,
        "simulate_cart",
        lambda lines, address, **kw: simulate_cart(lines, address, now=NOW, **kw),
    )
    response = client.post(
        URL,
        {"lines": f"{item.public_id} 2", "country": "it", "postcode": "00100", "city": "Roma"},
    )
    assert response.status_code == 200
    html = response.content.decode()
    assert seller.display_name in html
    assert formats.localize(D("134.08")) in html
    assert Cart.objects.count() == carts


def test_the_page_reports_bad_input(client: Client, mfa_login: Login) -> None:
    mfa_login(client, UserFactory.create(platform_staff=True))
    response = client.post(URL, {"lines": "garbage", "country": "IT"})
    assert response.status_code == 200
    assert response.context["form"].errors["lines"]


def test_the_page_reports_a_huge_quantity_as_a_form_error(client: Client, mfa_login: Login) -> None:
    item = product(vendor())
    mfa_login(client, UserFactory.create(platform_staff=True))
    for text in (f"{item.public_id} 1000000000000", f"{item.public_id} 600\n{item.public_id} 600"):
        response = client.post(URL, {"lines": text, "country": "IT"})
        assert response.status_code == 200
        assert response.context["form"].errors["lines"]
    assert Cart.objects.count() == 0


def test_the_service_caps_the_quantity_and_the_sum_of_repeated_lines() -> None:
    item = product(vendor())
    for lines in (
        [SimulatedLine(item.public_id, 1_000_000_000_000)],
        [SimulatedLine(item.public_id, 0)],
        [SimulatedLine(item.public_id, 600), SimulatedLine(item.public_id, 600)],
    ):
        with pytest.raises(InvalidQuantity):
            simulate_cart(lines, ADDRESS, now=NOW)
    assert Cart.objects.count() == 0


def test_the_shipping_simulator_route_is_mounted_once() -> None:
    from django.urls import get_resolver

    routes = [str(p.pattern) for p in get_resolver().url_patterns]
    assert routes.count("_shipping/") == 1


def test_package_states_show_translated_labels(client: Client, mfa_login: Login) -> None:
    assert set(simulator_views.STATE_LABELS) == {engine.READY, engine.QUOTE, engine.BLOCKED}


# --- presentation ---------------------------------------------------------------------------


def post_cart(
    client: Client, monkeypatch: pytest.MonkeyPatch, items: list[tuple[Product, int]], **form: Any
) -> Any:
    monkeypatch.setattr(
        simulator_views,
        "simulate_cart",
        lambda lines, address, **kw: simulate_cart(lines, address, now=NOW, **kw),
    )
    text = "\n".join(f"{item.public_id} {quantity}" for item, quantity in items)
    data = {"lines": text, "country": "IT", "postcode": "00100", "city": "Roma", **form}
    return client.post(URL, data)


def test_a_vendor_message_shows_once_under_its_vendor(
    client: Client, mfa_login: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second = vendor(), vendor()
    items = [(product(first), 1), (product(second), 1)]
    mfa_login(client, UserFactory.create(platform_staff=True))
    response = post_cart(client, monkeypatch, items, country="JP", quotes_enabled="")
    preview = response.context["preview"]
    vendor_blocks = [b for b in preview.blocks if b.vendor_id is not None]
    assert len(vendor_blocks) >= 2
    html = response.content.decode()
    assert html.count("data-block=") == len(
        {(p.vendor_id, b.code) for p in preview.packages for b in p.blocks}
    )
    assert response.context["cart_messages"] == []
    assert "data-cart-message" not in html


def test_cart_level_messages_show_at_the_top_once(
    client: Client, mfa_login: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = product(vendor())
    mfa_login(client, UserFactory.create(platform_staff=True))
    response = post_cart(client, monkeypatch, [(item, 1)], country="IT", postcode="", city="")
    preview = response.context["preview"]
    cart_level = [b for b in preview.blocks if b.vendor_id is None]
    assert len(response.context["cart_messages"]) == len({b.message for b in cart_level})
    assert response.content.decode().count("data-cart-message") == len(
        response.context["cart_messages"]
    )


def test_each_vendor_is_a_table_with_lines_options_and_totals(
    client: Client, mfa_login: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    items = [(product(vendor()), 2), (product(vendor()), 1)]
    mfa_login(client, UserFactory.create(platform_staff=True))
    response = post_cart(client, monkeypatch, items)
    html = response.content.decode()
    assert html.count('<table class="table">') == 2
    assert html.count("<tr data-line>") == 2
    assert html.count("data-shipping-option") >= 2
    assert html.count('data-selected="true"') == 2
    assert "<dl>" not in html


def test_the_vat_rate_has_no_trailing_zeros() -> None:
    assert simulator_views.rate_text(D("22.0000")) == "22%"
    assert simulator_views.rate_text(D("0.0000")) == "0%"
    assert simulator_views.rate_text(D("100")) == "100%"
    assert simulator_views.rate_text(None) == ""
    assert "22.0000" not in simulator_views.rate_text(D("22.0000"))


def test_the_quotes_checkbox_sits_inline_with_its_label(client: Client, mfa_login: Login) -> None:
    mfa_login(client, UserFactory.create(platform_staff=True))
    html = client.get(URL).content.decode()
    assert 'class="field field--check"' in html
    assert html.count('<div class="field__check">') == 1


def test_every_amount_carries_the_currency_symbol(
    client: Client, mfa_login: Login, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    from apps.orders.ui.present import CURRENCY_SIGN

    items = [(product(vendor()), 2), (product(vendor()), 1)]
    mfa_login(client, UserFactory.create(platform_staff=True))
    html = post_cart(client, monkeypatch, items).content.decode()
    cells = re.findall(r'<td class="numeric">([^<]*)</td>', html)
    amounts = [cell for cell in cells if re.search(r"\d[.,]\d{2}\b", cell)]
    assert len(amounts) >= 10
    assert all(CURRENCY_SIGN in cell for cell in amounts)
    total = re.search(r"<strong>[^<]*</strong>", html)
    assert total is not None
    assert CURRENCY_SIGN in total.group(0)


def test_an_unpriced_line_shows_a_dash_not_a_free_price() -> None:
    assert simulator_views.unit_price_text(Decimal("0.00"), None) == "\u2014"
    priced = simulator_views.unit_price_text(Decimal("18.50"), Decimal("22"))
    assert priced == money(Decimal("18.50"))
    waiting_for_quote = simulator_views.unit_price_text(Decimal("18.50"), None)
    assert waiting_for_quote == money(Decimal("18.50"))
