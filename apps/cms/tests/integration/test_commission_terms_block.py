"""CMS.19: the `commission_terms` block shows the default `CommissionRule` live (VEN.2).

Figures come from the rule, never from the template; no rule in force is the marked placeholder.
The assertions hold under `MPMV_LANGUAGES=it,de`: they read the rule's own numbers through the
same number format, and never match English UI text.
"""

import datetime as dt
import logging
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from django.utils import timezone, translation
from django.utils.formats import number_format
from django.utils.translation import gettext

from apps.cms import services
from apps.cms.blocks import CommissionTermsBlock
from apps.vendors import engine as vendors_engine
from apps.vendors.models import CommissionRule
from apps.vendors.tests.factories import CommissionRuleFactory, VendorFactory, VendorPlanFactory

pytestmark = pytest.mark.django_db


def _open_rule(**kwargs: object) -> CommissionRule:
    return CommissionRuleFactory.create(
        valid_from=timezone.now() - dt.timedelta(days=1), valid_to=None, **kwargs
    )


def _html() -> str:
    block = CommissionTermsBlock()
    return str(block.render(block.to_python({}), context={}))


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


def _percent(value: str) -> str:
    return number_format(Decimal(value), decimal_pos=0, use_l10n=True)


def test_a_new_rule_shows_its_new_value_at_once() -> None:
    old = _open_rule(percent=Decimal("20.00"))
    first = services.default_commission_terms()
    assert first is not None
    assert first.percent == _percent("20")
    now = timezone.now()
    CommissionRule.objects.filter(pk=old.pk).update(valid_to=now)
    CommissionRuleFactory.create(
        percent=Decimal("15.00"), version=old.version + 1, valid_from=now, valid_to=None
    )
    second = services.default_commission_terms()
    assert second is not None
    assert second.percent == _percent("15")
    assert f">{second.percent}% " in _html()


def test_a_vendor_rule_is_never_shown_as_the_default() -> None:
    CommissionRuleFactory.create(
        vendor=VendorFactory.create(),
        percent=Decimal("7.00"),
        valid_from=timezone.now() - dt.timedelta(days=1),
        valid_to=None,
    )
    assert services.default_commission_terms() is None


def test_a_plan_rule_is_never_shown_as_the_default() -> None:
    CommissionRuleFactory.create(
        plan=VendorPlanFactory.create(),
        percent=Decimal("7.00"),
        valid_from=timezone.now() - dt.timedelta(days=1),
        valid_to=None,
    )
    assert services.default_commission_terms() is None


def test_the_default_wins_next_to_a_vendor_and_a_plan_rule() -> None:
    past = timezone.now() - dt.timedelta(days=1)
    CommissionRuleFactory.create(
        vendor=VendorFactory.create(), percent=Decimal("7.00"), valid_from=past, valid_to=None
    )
    CommissionRuleFactory.create(
        plan=VendorPlanFactory.create(), percent=Decimal("9.00"), valid_from=past, valid_to=None
    )
    _open_rule(percent=Decimal("11.00"))
    terms = services.default_commission_terms()
    assert terms is not None
    assert terms.percent == _percent("11")


def test_a_future_default_rule_is_the_placeholder() -> None:
    CommissionRuleFactory.create(
        valid_from=timezone.now() + dt.timedelta(days=5), valid_to=None, percent=Decimal("9.00")
    )
    assert services.default_commission_terms() is None
    assert "<dl" not in _html()


def test_a_future_rule_does_not_win_over_the_current_one() -> None:
    switch = timezone.now() + dt.timedelta(days=5)
    CommissionRuleFactory.create(
        valid_from=timezone.now() - dt.timedelta(days=1), valid_to=switch, percent=Decimal("20.00")
    )
    CommissionRuleFactory.create(
        valid_from=switch, valid_to=None, percent=Decimal("9.00"), version=2
    )
    terms = services.default_commission_terms()
    assert terms is not None
    assert terms.percent == _percent("20")


def test_the_block_reads_the_rule_in_one_query(django_assert_num_queries: Any) -> None:
    _open_rule()
    with django_assert_num_queries(1):
        _html()


def test_two_blocks_on_one_page_share_one_query(django_assert_num_queries: Any) -> None:
    _open_rule()
    request = SimpleNamespace()
    block = CommissionTermsBlock()
    with django_assert_num_queries(1):
        for _i in range(2):
            block.render(block.to_python({}), context={"request": request})


def test_the_memo_never_leaks_from_one_request_to_the_next() -> None:
    """The memo lives on the request object: a rule change between two requests is seen."""
    old = _open_rule(percent=Decimal("20.00"))
    block = CommissionTermsBlock()
    first = str(block.render(block.to_python({}), context={"request": SimpleNamespace()}))
    assert f">{_percent('20')}% " in first
    now = timezone.now()
    CommissionRule.objects.filter(pk=old.pk).update(valid_to=now)
    CommissionRuleFactory.create(
        percent=Decimal("15.00"), version=old.version + 1, valid_from=now, valid_to=None
    )
    second = str(block.render(block.to_python({}), context={"request": SimpleNamespace()}))
    assert f">{_percent('15')}% " in second
    assert f">{_percent('20')}% " not in second


def test_an_unknown_base_or_fee_base_is_not_worded() -> None:
    rule = _open_rule()
    for field in ("base", "fee_base"):
        stub = SimpleNamespace(
            percent=rule.percent,
            base=rule.base,
            fee_percent=rule.fee_percent,
            fee_fixed=rule.fee_fixed,
            fee_base=rule.fee_base,
            promo_label="",
        )
        setattr(stub, field, "something_new")
        assert services._commission_terms_from(stub) is None


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_a_promo_default_shows_its_label_and_the_known_one_is_translated(language: str) -> None:
    _open_rule(percent=Decimal("0.00"), promo_label="Launch promo")
    with translation.override(language):
        translated = gettext("Launch promo")
        assert translated.strip()
        assert translated != "Launch promo"
        assert f"({translated})" in _html()


def test_another_promo_label_is_shown_as_written() -> None:
    _open_rule(percent=Decimal("0.00"), promo_label="Spring offer")
    assert "(Spring offer)" in _html()


def test_overlapping_default_rules_show_the_placeholder_not_an_error(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """The database refuses overlaps; if one ever existed, the public page keeps rendering."""
    _open_rule()

    def _overlap(*args: object, **kwargs: object) -> None:
        raise vendors_engine.OverlappingCommissionRules("two rules")

    monkeypatch.setattr(vendors_engine, "select_rule", _overlap)
    with caplog.at_level(logging.ERROR, logger="apps.vendors.services"):
        assert services.default_commission_terms() is None
    assert any(
        r.levelno == logging.ERROR and "Overlapping default commission rules" in r.getMessage()
        for r in caplog.records
    )
    assert "<dl" not in _html()


@pytest.mark.parametrize("language", ["it", "de", "fr", "es"])
def test_the_block_texts_are_translated_in_every_language(language: str) -> None:
    """The public block never shows English in a translated language (placeholder and live
    terms both): each msgid has a non-empty translation that differs from the English."""
    msgids = (
        "Example fee, set by the operator.",
        "of the goods, net of VAT",
        "of the goods and shipping, net of VAT",
        "Payment fee",
        "Launch promo",
        "Commission",
    )
    with translation.override(language):
        placeholder = _html()
        _open_rule(promo_label="Launch promo")
        live = _html()
        for msgid in msgids:
            assert gettext(msgid).strip()
            if (language, msgid) != ("fr", "Commission"):  # the same word in French
                assert gettext(msgid) != msgid
    assert gettext_in(language, "Example fee, set by the operator.") in placeholder
    assert gettext_in(language, "of the goods, net of VAT") in live
    assert gettext_in(language, "Payment fee") in live
    assert f"({gettext_in(language, 'Launch promo')})" in live


def gettext_in(language: str, msgid: str) -> str:
    with translation.override(language):
        return gettext(msgid)


def test_the_heading_and_the_terms_render_in_the_same_block() -> None:
    """The heading is part of the block: one wrapper holds the h2 and the dl, in that order."""
    _open_rule()
    block = CommissionTermsBlock()
    html = str(block.render(block.to_python({"heading": "Fees"}), context={}))
    assert html.count('class="block block-commission-terms"') == 1
    assert html.index("<h2>Fees</h2>") < html.index("<dl")
    assert html.index("</dl>") < html.index("</div>")


def test_the_heading_also_leads_the_placeholder_and_is_optional() -> None:
    block = CommissionTermsBlock()
    with_heading = str(block.render(block.to_python({"heading": "Fees"}), context={}))
    assert with_heading.index("<h2>Fees</h2>") < with_heading.index(
        gettext("Example fee, set by the operator.")
    )
    assert "<h2>" not in _html()
