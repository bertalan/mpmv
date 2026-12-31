"""SHP.9 3a: `engine.quoted_package`, the VAT of a package with a quoted shipping and discount."""

from decimal import Decimal

from apps.orders import engine
from apps.tax.engine import TaxDecision


def decision(rate: str) -> TaxDecision:
    return TaxDecision(Decimal(rate), "domestic_vendor_country", "IT", None)


def test_the_discount_is_shared_over_the_lines_and_shipping_follows_the_goods() -> None:
    high, low = decision("22"), decision("10")
    package = engine.quoted_package(
        [(Decimal("10.00"), high), (Decimal("10.00"), low), (Decimal("10.00"), high)],
        shipping_net=Decimal("5.00"),
        discount=Decimal("10.00"),
    )
    assert [a.amounts.net for a in package.lines] == [
        Decimal("6.67"),
        Decimal("6.67"),
        Decimal("6.66"),
    ]
    assert [a.amounts.tax for a in package.lines] == [
        Decimal("1.47"),
        Decimal("0.67"),
        Decimal("1.47"),
    ]
    assert [(p.net, p.tax) for p in package.shipping_portions] == [
        (Decimal("3.33"), Decimal("0.73")),
        (Decimal("1.67"), Decimal("0.17")),
    ]
    assert package.totals.goods_net == Decimal("20.00")
    assert package.totals.tax_total == Decimal("4.51")
    assert package.totals.grand_total == Decimal("29.51")


def test_free_shipping_has_no_shipping_vat() -> None:
    package = engine.quoted_package(
        [(Decimal("10.00"), decision("22"))], shipping_net=Decimal("0"), discount=Decimal("0")
    )
    assert package.shipping_portions == ()
    assert package.totals.grand_total == Decimal("12.20")
