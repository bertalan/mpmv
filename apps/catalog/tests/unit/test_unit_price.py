"""SEO.28: the unit price of an item (Directive 98/6/EC), a pure function."""

from decimal import Decimal

import pytest

from apps.catalog import engine
from apps.catalog.engine import UnitPrice, net_quantity_error, unit_price

D = Decimal


def test_a_500_ml_item_at_12_20_costs_24_40_per_litre() -> None:
    assert unit_price(D("12.20"), D("500"), "ml") == UnitPrice(D("24.40"), 1, "l")


@pytest.mark.parametrize(
    ("price", "quantity", "unit", "base", "amount", "base_label"),
    [
        ("12.20", "1", "l", "", "12.20", "l"),  # a 1 l variant
        ("12.20", "500", "ml", "100ml", "2.44", "100 ml"),
        ("3.00", "250", "g", "", "12.00", "kg"),  # weight defaults to 1 kg
        ("3.00", "250", "g", "100g", "1.20", "100 g"),
        ("3.00", "0.25", "kg", "100g", "1.20", "100 g"),  # kg to 100 g
        ("2.00", "1.5", "l", "100ml", "0.13", "100 ml"),  # 0.1333 rounds down
        ("1.00", "3", "l", "1l", "0.33", "l"),
        ("0.05", "1", "kg", "100g", "0.01", "100 g"),  # 0.005 rounds half up
        ("0.25", "2", "l", "", "0.13", "l"),  # 0.125 rounds up (half-even gives 0.12)
        ("1.25", "2", "l", "", "0.63", "l"),  # 0.625 rounds up (half-even gives 0.62)
        ("12.20", "8", "l", "", "1.53", "l"),  # 1.525 rounds up (half-even gives 1.52)
    ],
)
def test_units_convert_and_round_half_up(
    price: str, quantity: str, unit: str, base: str, amount: str, base_label: str
) -> None:
    result = unit_price(D(price), D(quantity), unit, base)
    assert result is not None
    assert (result.amount, result.base_label) == (D(amount), base_label)


@pytest.mark.parametrize("base", ["1kg", "100g", "nonsense", " 1l", "10l"])
def test_a_base_of_another_dimension_or_unknown_uses_the_default(base: str) -> None:
    assert unit_price(D("12.20"), D("500"), "ml", base) == UnitPrice(D("24.40"), 1, "l")


def test_a_litre_base_for_a_weight_falls_back_to_the_kilogram() -> None:
    assert unit_price(D("3.00"), D("250"), "g", "1l") == UnitPrice(D("12.00"), 1, "kg")


@pytest.mark.parametrize(
    ("price", "quantity", "unit"),
    [
        (None, D("500"), "ml"),
        (D("-1"), D("500"), "ml"),
        (D("12.20"), None, "ml"),
        (D("12.20"), D("0"), "ml"),
        (D("12.20"), D("-5"), "ml"),
        (D("12.20"), D("500"), ""),
        (D("12.20"), D("500"), "oz"),
        (D("0"), D("500"), "ml"),  # a free item has no unit price
        (D("0.01"), D("1000000"), "kg"),  # rounds to 0.00: never shown
    ],
)
def test_a_missing_or_invalid_input_shows_no_unit_price(
    price: Decimal | None, quantity: Decimal | None, unit: str
) -> None:
    assert unit_price(price, quantity, unit) is None


def test_the_result_is_a_decimal_never_a_float() -> None:
    result = unit_price(D("12.20"), D("500"), "ml")
    assert result is not None
    assert isinstance(result.amount, Decimal)


@pytest.mark.parametrize(
    ("quantity", "unit", "problem"),
    [
        (None, "", False),
        (D("500"), "ml", False),
        (D("0.001"), "kg", False),
        (D("500"), "", True),
        (None, "ml", True),
        (D("0"), "ml", True),
        (D("-1"), "ml", True),
        (D("500"), "oz", True),
        (D("0.0001"), "ml", True),  # more than 3 decimals
        (D("10000000"), "ml", True),  # more than 7 digits before the point
        (D("NaN"), "ml", True),
        (500, "ml", True),  # not an exact decimal
    ],
)
def test_the_net_quantity_and_its_unit_go_together(
    quantity: object, unit: object, problem: bool
) -> None:
    error = net_quantity_error(quantity, unit)
    assert (error is not None) is problem
    assert error is None or error.endswith(".")


class _Measured:
    def __init__(
        self, quantity: Decimal | None, unit: str, override: Decimal | None = None
    ) -> None:
        self.net_quantity, self.net_quantity_unit = quantity, unit
        self.price_net_override = override


def test_a_variant_uses_its_own_quantity() -> None:
    product = _Measured(D("500"), "ml")
    assert engine.variant_net_quantity(product, _Measured(D("1"), "l")) == (D("1"), "l")
    # Its own measure wins whatever its price.
    own = _Measured(D("2"), "l", D("20.00"))
    assert engine.variant_net_quantity(product, own) == (D("2"), "l")


def test_a_variant_inherits_the_products_quantity_only_without_a_price_override() -> None:
    product = _Measured(D("500"), "ml")
    assert engine.variant_net_quantity(product, _Measured(None, "")) == (D("500"), "ml")
    # A surcharged variant without a measure may be another size: no unit price, never a guess.
    assert engine.variant_net_quantity(product, _Measured(None, "", D("20.00"))) == (None, "")


class _Product:
    """A product whose category must not be read unless it has a net quantity."""

    def __init__(self, quantity: Decimal | None, category_id: int | None) -> None:
        self.net_quantity, self.category_id = quantity, category_id

    @property
    def category(self) -> object:
        class Category:
            unit_price_base = "100ml"

        return Category()


def test_the_category_base_is_read_only_for_a_product_with_a_net_quantity_and_a_category() -> None:
    assert engine.category_unit_price_base(_Product(D("500"), 1)) == "100ml"
    assert engine.category_unit_price_base(_Product(None, 1)) == ""
    assert engine.category_unit_price_base(_Product(D("500"), None)) == ""
