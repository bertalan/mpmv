"""SHP.9 slice 3a: what `send_quote` recomputes, checks and emails.

Done-when (slice): VAT and commission are recomputed from the order's line snapshots with the
quoted shipping and discount, and kept with the link; the order's own amounts never change; a
vendor without an active payout account blocks the send (D-19); the customer gets one email with
the link, in the order's language; `dry_run` writes and sends nothing. Needs human review: tax,
commission, payments.
"""

import json
from decimal import Decimal

import pytest

from apps.core.models import AuditLog, OutboxEmail
from apps.orders import quotes
from apps.orders.models import Order, PrivacyStatus, QuoteLink, VendorOrder
from apps.orders.tests.factories import unchecked
from apps.orders.tests.integration.test_quote_services import CTX, NOW, Case, account_model
from mpmv.log_redaction import has_secret_path

pytestmark = pytest.mark.django_db


def quoted() -> Case:
    case = Case()
    case.quote(0, "9.90")
    case.quote(1, "4.00", "5.00")
    return case


def send(case: Case, **kw: object) -> quotes.QuoteResult:
    return quotes.send_quote(case.order, case.staff, ctx=CTX, now=NOW, **kw)  # type: ignore[arg-type]


def mails() -> list[OutboxEmail]:
    return list(OutboxEmail.objects.filter(template_key="orders.quote_ready"))


def test_the_offer_recomputes_vat_and_commission_for_both_vendors() -> None:
    case = quoted()
    link = send(case).link
    assert link is not None
    link.refresh_from_db()
    first, second = link.offer["packages"]
    assert (first["goods_net"], first["shipping_net"], first["shipping_tax"]) == (
        "100.00",
        "9.90",
        "2.18",
    )
    assert (first["tax_total"], first["gross_total"]) == ("24.18", "134.08")
    assert (first["commission"], first["payment_fee"]) == ("10.00", "2.13")
    assert (second["goods_net"], second["discount_net"], second["shipping_net"]) == (
        "95.00",
        "5.00",
        "4.00",
    )
    assert (second["tax_total"], second["gross_total"]) == ("21.78", "120.78")
    assert second["commission"] == "9.50"
    assert link.offer["totals"] == {
        "goods_net": "195.00",
        "shipping_net": "13.90",
        "tax_total": "45.96",
        "grand_total": "254.86",
    }


def test_the_order_amounts_are_not_rewritten() -> None:
    case = quoted()
    send(case)
    order = Order.objects.get(pk=case.order.pk)
    assert (order.shipping_net, order.grand_total) == (Decimal("0.00"), Decimal("244.00"))
    packages = VendorOrder.objects.filter(order=order)
    assert {p.gross_total for p in packages} == {Decimal("122.00")}


def test_a_revision_uses_the_latest_quote_and_keeps_the_old_offer() -> None:
    case = quoted()
    first = send(case).link
    case.quote(0, "20.00")
    second = send(case).link
    assert first is not None
    assert second is not None
    first.refresh_from_db()
    second.refresh_from_db()
    assert first.offer["totals"]["shipping_net"] == "13.90"
    assert second.offer["totals"]["shipping_net"] == "24.00"
    assert len(mails()) == 2


@pytest.mark.parametrize("status", ["pending", "restricted", None])
def test_a_vendor_without_an_active_payout_account_blocks_the_send(status: str | None) -> None:
    case = quoted()
    accounts = account_model().objects.filter(vendor=case.vendors[1])
    if status is None:
        accounts.delete()
    else:
        accounts.update(status=status)
    for dry_run in (True, False):
        with pytest.raises(quotes.QuoteRefused):
            send(case, dry_run=dry_run)
    assert not QuoteLink.objects.exists()
    assert not mails()


def test_a_package_without_a_usable_commission_rule_is_not_sent() -> None:
    case = quoted()
    with unchecked():
        VendorOrder.objects.filter(pk=case.packages[0].pk).update(commission_snapshot={})
    with pytest.raises(quotes.QuoteRefused):
        send(case)
    assert not QuoteLink.objects.exists()


def test_lines_that_do_not_add_up_to_the_package_are_not_sent() -> None:
    case = quoted()
    with unchecked():
        VendorOrder.objects.filter(pk=case.packages[0].pk).update(
            goods_net=Decimal("101.00"), gross_total=Decimal("123.00")
        )
    with pytest.raises(quotes.QuoteRefused):
        send(case)
    assert not QuoteLink.objects.exists()


def test_the_customer_gets_one_email_with_the_link_and_no_commission() -> None:
    case = quoted()
    result = send(case)
    (mail,) = mails()
    assert mail.recipient == case.order.email
    assert mail.order_ref == case.order.public_id
    assert f"/account/quote/{result.token}/" in mail.text_body
    assert "254.86" in mail.text_body
    assert "254.86" in mail.html_body
    assert "2.13" not in mail.text_body + mail.html_body
    audit = json.dumps(list(AuditLog.objects.values_list("before", "after")))
    assert result.token not in audit


def test_a_dry_run_shows_the_amounts_and_sends_nothing() -> None:
    case = quoted()
    result = send(case, dry_run=True)
    assert result.link is not None
    assert result.link.offer["totals"]["grand_total"] == "254.86"
    assert not QuoteLink.objects.exists()
    assert not OutboxEmail.objects.exists()


def test_nothing_is_sent_once_the_customer_data_is_gone() -> None:
    case = quoted()
    with unchecked():
        Order.objects.filter(pk=case.order.pk).update(privacy_status=PrivacyStatus.ANONYMIZED)
    with pytest.raises(quotes.QuoteRefused):
        send(case)
    assert not QuoteLink.objects.exists()


def test_the_link_path_is_redacted_from_logs() -> None:
    assert has_secret_path("/account/quote/abc123/")
    assert has_secret_path("/it/account/quote/abc123/")


def test_an_account_of_another_provider_is_not_a_payout_account() -> None:
    """Settlement only transfers to accounts of one provider (D-19)."""
    case = quoted()
    account_model().objects.filter(vendor=case.vendors[1]).update(provider="other")
    with pytest.raises(quotes.QuoteRefused):
        send(case)
    assert not QuoteLink.objects.exists()
    assert not mails()
