"""CMS.19: the `commission_terms` block shows the default `CommissionRule` live (VEN.2).

Figures come from the rule, never from the template; no rule in force is the marked placeholder.
The assertions hold under `MPMV_LANGUAGES=it,de`: they read the rule's own numbers through the
same number format, and never match English UI text.
"""

import datetime as dt
from decimal import Decimal

import pytest
from django.utils import timezone
from django.utils.formats import number_format

from apps.cms import services
from apps.cms.blocks import CommissionTermsBlock
from apps.vendors.models import CommissionRule
from apps.vendors.tests.factories import CommissionRuleFactory

pytestmark = pytest.mark.django_db


def _open_rule(**kwargs: object) -> CommissionRule:
    return CommissionRuleFactory.create(
        valid_from=timezone.now() - dt.timedelta(days=1), valid_to=None, **kwargs
    )


def _html() -> str:
    block = CommissionTermsBlock()
    return str(block.render(block.to_python(None), context={}))


def test_the_default_rule_renders_its_percentages_and_fixed_part() -> None:
    _open_rule(percent=Decimal("12.50"), fee_percent=Decimal("3.00"), fee_fixed=Decimal("0.35"))
    html = _html()
    assert number_format(Decimal("12.5"), decimal_pos=1, use_l10n=True) + "%" in html
    assert number_format(Decimal("3"), decimal_pos=0, use_l10n=True) + "%" in html
    assert number_format(Decimal("0.35"), decimal_pos=2, use_l10n=True) in html
    assert "\N{NO-BREAK SPACE}" in html
    assert "<dl" in html


def test_no_default_rule_is_the_placeholder_without_a_figure() -> None:
    html = _html()
    assert "<dl" not in html
    assert not any(ch.isdigit() for ch in html.split(">", 1)[1])


def test_a_closed_default_rule_is_the_placeholder() -> None:
    CommissionRuleFactory.create(
        valid_from=timezone.now() - dt.timedelta(days=9),
        valid_to=timezone.now() - dt.timedelta(days=1),
    )
    assert services.default_commission_terms() is None


def test_a_new_rule_shows_its_new_value_at_once() -> None:
    old = _open_rule(percent=Decimal("20.00"))
    assert services.default_commission_terms() is not None
    assert services.default_commission_terms().percent == number_format(  # type: ignore[union-attr]
        Decimal("20"), decimal_pos=0, use_l10n=True
    )
    now = timezone.now()
    CommissionRule.objects.filter(pk=old.pk).update(valid_to=now)
    CommissionRuleFactory.create(
        percent=Decimal("15.00"), version=old.version + 1, valid_from=now, valid_to=None
    )
    assert "15" in _html()
    assert "20" not in _html().replace("2026", "")


def test_a_vendor_or_plan_rule_is_never_shown_as_the_default() -> None:
    from apps.vendors.tests.factories import VendorFactory

    CommissionRuleFactory.create(
        vendor=VendorFactory.create(),
        percent=Decimal("7.00"),
        valid_from=timezone.now() - dt.timedelta(days=1),
        valid_to=None,
    )
    assert services.default_commission_terms() is None


def test_the_block_texts_are_translated_in_italian() -> None:
    """The public block never shows English in a translated language (the placeholder and the
    live terms both)."""
    from django.utils import translation

    with translation.override("it"):
        placeholder = _html()
        _open_rule()
        live = _html()
    assert "Commissione di esempio" in placeholder
    assert "Example fee" not in placeholder
    assert "sulla merce, IVA esclusa" in live
    assert "net of VAT" not in live
    assert "Commissione" in live
