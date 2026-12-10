"""TAX.9 slice 1: `POST /api/v1/tax/simulate` (spec 05 §5.4, spec 02 API v1 table).

Done when: staff simulate a mixed cart. Parity: the simulator answers what `build_checkout`
charges for a real cart with the same lines and the same shipping net, for a domestic sale with
two rates (shipping split), an OSS sale, reverse charge, an export and a missing rate (blocked
with the checkout's message). Platform keys with `tax:simulate` only.
"""

from decimal import Decimal
from typing import Any

import pytest
from django.test import Client

from apps.api.tests.factories import ApiClientFactory
from apps.cart.tests.factories import CartFactory, CartLineFactory
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.orders import checkout
from apps.orders import engine as orders_engine
from apps.shipping.tests.factories import (
    ShippingMethodFactory,
    ShippingMethodTranslationFactory,
    ShippingZoneFactory,
    WeightBandFactory,
)
from apps.tax import engine as tax
from apps.tax.models import VatValidation
from apps.tax.tests.factories import TaxRateFactory, VatValidationFactory, VendorTaxProfileFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

D = Decimal
URL = "/api/v1/tax/simulate"
JSON = "application/json"
BOOK = Product.FiscalCategory.BOOK_ART74
COUNTRIES = ["IT", "DE", "FR", "CH"]


@pytest.fixture(autouse=True)
def tax_setup() -> None:
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2020, 1, 1), country="IT")
    for country, category, rate in (
        ("IT", tax.STANDARD, "22"),
        ("IT", tax.BOOKS, "4"),
        ("DE", tax.STANDARD, "19"),
    ):
        TaxRateFactory.create(
            country=country,
            category=category,
            rate=D(rate),
            valid_from=utc(2020, 1, 1),
            open_ended=True,
        )


def seller(*, oss: bool = False) -> Vendor:
    """An Italian vendor shipping to IT, DE, FR and CH at 10.00 net (0-30 kg)."""
    found = VendorFactory.create(status=Vendor.Status.ACTIVE, country="IT", sells_online=True)
    VendorTaxProfileFactory.create(vendor=found, valid_from=utc(2020, 1, 1), oss=oss)
    method = ShippingMethodFactory.create(
        vendor=found,
        zone=ShippingZoneFactory.create(countries=COUNTRIES),
        key="standard",
        is_default=True,
        min_delivery_days=1,
        max_delivery_days=5,
    )
    ShippingMethodTranslationFactory.create(method=method, name="Standard", status="published")
    WeightBandFactory.create(method=method, from_kg=D("0"), to_kg=D("30"), cost_net=D("10.00"))
    return found


def product(owner: Vendor, category: str, price: str) -> Product:
    return ProductFactory.create(
        vendor=owner,
        status=Product.Status.PUBLISHED,
        price_net=D(price),
        stock_qty=10,
        weight_kg=D("0.500"),
        fiscal_category=category,
    )


def headers(scopes: list[str] | None = None, vendor: Vendor | None = None) -> dict[str, str]:
    _, key = ApiClientFactory.create_with_key(
        vendor=vendor, scopes=["tax:simulate"] if scopes is None else scopes
    )
    return {"Authorization": f"Bearer {key}"}


def simulate(body: dict[str, Any], **kwargs: Any) -> Any:
    return Client().post(URL, body, content_type=JSON, headers=headers(**kwargs))


def decision(d: Any) -> tuple[Decimal, str, Any, Any, Any]:
    return (D(str(d.rate)), d.reason, d.nature_code, d.country_of_taxation, d.legal_note_key)


def decision_json(d: dict[str, Any]) -> tuple[Decimal, str, Any, Any, Any]:
    return (
        D(d["rate"]),
        d["reason"],
        d["nature_code"],
        d["country_of_taxation"],
        d["legal_note_key"],
    )


def assert_parity(
    lines: list[tuple[Product, int]],
    address: dict[str, str],
    *,
    business: VatValidation | None = None,
) -> dict[str, Any]:
    """The checkout of a real cart and the simulator of the same lines agree, VAT for VAT."""
    cart = CartFactory.create()
    for item, quantity in lines:
        CartLineFactory.create(
            cart=cart, product=item, quantity=quantity, added_price_net=item.price_net
        )
    preview = checkout.build_checkout(
        cart, address, email="buyer@example.com", customer_vat=business
    )
    summary = preview.packages[0]
    shipping_net = summary.totals.shipping_net if summary.totals is not None else D("0.00")
    owner = lines[0][0].vendor
    body: dict[str, Any] = {
        "lines": [{"product": str(item.public_id), "quantity": q} for item, q in lines],
        "country": address["country"],
        "postcode": address["postcode"],
        "shipping": [{"vendor": str(owner.public_id), "net": str(shipping_net)}],
    }
    if business is not None:
        body |= {
            "customer": "business",
            "vat_status": business.result,
            "vat_number": business.vat_number,
            "vat_country": business.country,
        }
    response = simulate(body)
    assert response.status_code == 200, response.content
    result: dict[str, Any] = response.json()
    package = result["packages"][0]
    assert package["vendor"] == str(owner.public_id)
    assert result["customer_tax_status"] == preview.customer_tax_status

    if summary.state == orders_engine.BLOCKED:
        (block,) = summary.blocks
        assert block.code == package["code"] == orders_engine.TAX_BLOCKED
        assert package["blocked"] is True
        assert package["message"] == block.message
        return result

    (placed,) = preview.vendors
    assert package["blocked"] is False
    got = [
        (D(line["net"]), D(line["tax"]), decision_json(line["decision"]))
        for line in package["lines"]
    ]
    want = [
        (s.net, s.tax, decision(p.tax)) for s, p in zip(summary.lines, placed.lines, strict=True)
    ]
    assert got == want
    assert [
        (D(s["net"]), D(s["tax"]), decision_json(s["decision"])) for s in package["shipping"]
    ] == [(p.net, p.tax, decision(p.decision)) for p in summary.shipping_portions]
    assert summary.totals is not None
    assert D(package["tax_total"]) == summary.totals.tax_total
    return result


ROME = {"line1": "1 Via Test", "city": "Roma", "postcode": "00100", "country": "IT"}
BERLIN = {"line1": "1 Teststrasse", "city": "Berlin", "postcode": "10115", "country": "DE"}
GENEVA = {"line1": "1 Rue Test", "city": "Geneve", "postcode": "1201", "country": "CH"}
PARIS = {"line1": "1 Rue Test", "city": "Paris", "postcode": "75001", "country": "FR"}


def test_domestic_mixed_cart_splits_the_shipping_like_the_checkout() -> None:
    owner = seller()
    result = assert_parity(
        [(product(owner, tax.STANDARD, "33.33"), 3), (product(owner, BOOK, "50.00"), 1)], ROME
    )
    package = result["packages"][0]
    assert [line["decision"]["rate"] for line in package["lines"]] == ["22.0000", "4.0000"]
    assert len(package["shipping"]) == 2  # shipping follows the goods (TAX.17)


def test_oss_vendor_charges_the_destination_rate_like_the_checkout() -> None:
    owner = seller(oss=True)
    result = assert_parity([(product(owner, tax.STANDARD, "40.00"), 2)], BERLIN)
    line = result["packages"][0]["lines"][0]
    assert (line["decision"]["reason"], D(line["tax"])) == (
        tax.REASON_STANDARD_DESTINATION,
        D("15.20"),
    )


def test_reverse_charge_with_a_valid_vat_number_like_the_checkout() -> None:
    owner = seller()
    valid = VatValidationFactory.create(country="DE")
    result = assert_parity([(product(owner, tax.STANDARD, "40.00"), 1)], BERLIN, business=valid)
    assert result["customer_tax_status"] == "b2b"
    assert result["packages"][0]["lines"][0]["decision"]["reason"] == tax.REASON_REVERSE_CHARGE


def test_an_invalid_vat_number_stays_a_consumer_sale_like_the_checkout() -> None:
    owner = seller()
    invalid = VatValidationFactory.create(country="DE", result=tax.VAT_INVALID)
    result = assert_parity([(product(owner, tax.STANDARD, "40.00"), 1)], BERLIN, business=invalid)
    assert result["customer_tax_status"] == "b2c"


def test_export_like_the_checkout() -> None:
    owner = seller()
    result = assert_parity([(product(owner, tax.STANDARD, "40.00"), 1)], GENEVA)
    assert result["packages"][0]["lines"][0]["decision"]["reason"] == tax.REASON_EXPORT


def test_a_missing_rate_blocks_the_package_like_the_checkout() -> None:
    owner = seller(oss=True)  # OSS to France, and no French rate is configured
    result = assert_parity([(product(owner, tax.STANDARD, "40.00"), 1)], PARIS)
    assert result["packages"][0]["lines"] == []


def test_the_simulation_writes_nothing() -> None:
    owner = seller()
    before = VatValidation.objects.count()
    response = simulate(
        {
            "lines": [
                {"product": str(product(owner, tax.STANDARD, "10.00").public_id), "quantity": 1}
            ],
            "country": "DE",
            "customer": "business",
            "vat_status": "valid",
            "vat_number": "123456789",
        }
    )
    assert response.status_code == 200
    assert VatValidation.objects.count() == before


def test_unknown_product_and_bad_country_are_422_problems() -> None:
    owner = seller()
    missing = simulate(
        {"lines": [{"product": str(owner.public_id), "quantity": 1}], "country": "IT"}
    )
    assert missing.status_code == 422
    assert missing["Content-Type"].startswith("application/problem+json")
    bad = simulate(
        {
            "lines": [
                {"product": str(product(owner, tax.STANDARD, "1.00").public_id), "quantity": 1}
            ],
            "country": "XX",
        }
    )
    assert bad.status_code == 422


def test_without_a_key_or_the_scope_or_with_a_vendor_key_it_is_refused() -> None:
    body = {"lines": [], "country": "IT"}
    assert Client().post(URL, body, content_type=JSON).status_code == 401
    assert simulate(body, scopes=["catalog:read"]).status_code == 403
    assert (
        simulate(body, vendor=VendorFactory.create(status=Vendor.Status.ACTIVE)).status_code == 403
    )


def test_the_operation_is_in_the_openapi_schema_with_its_scope() -> None:
    schema = Client().get("/api/v1/openapi.json").json()
    operation = schema["paths"][URL]["post"]
    assert operation["security"] == [{"ApiKey": ["tax:simulate"]}]
    assert "dry_run" in {p["name"] for p in operation["parameters"]}
    body = operation["requestBody"]["content"]["application/json"]["schema"]
    assert body == {"$ref": "#/components/schemas/SimulateIn"}
    assert {"lines", "country"} <= set(schema["components"]["schemas"]["SimulateIn"]["required"])
