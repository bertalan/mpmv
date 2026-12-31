"""SEO.28: the unit price (Directive 98/6/EC) next to a price shown in a template.

    {% load unit_prices %}
    {% consumer_price card.price card.fiscal_category card.vendor as shown %}
    {% unit_price shown.amount card.net_quantity card.net_quantity_unit card.unit_price_base as u %}
    {% if u %}{% include "catalog/includes/unit_price.html" %}{% endif %}

The first argument is the amount the page shows, so the unit price is the same gross figure for
the same country (never a second tax computation). None when no unit price applies.
"""

from decimal import Decimal

from django import template

from apps.catalog import engine

register = template.Library()


@register.simple_tag(name="unit_price")
def unit_price_tag(
    amount: Decimal | None, quantity: Decimal | None, unit: str, base: str = ""
) -> engine.UnitPrice | None:
    return engine.unit_price(amount, quantity, unit, base)
