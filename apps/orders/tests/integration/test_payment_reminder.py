"""PRM.11: the payment-incomplete service message, end to end on a real database."""

import datetime as dt

import pytest
from django.utils import timezone

from apps.catalog.tests.factories import ProductFactory
from apps.core import services as core_services
from apps.core.models import AuditLog, OutboxEmail
from apps.orders import payment_reminder as reminder
from apps.orders import services
from apps.orders.models import Order, StockReservation
from apps.orders.tests.factories import unchecked
from apps.orders.tests.integration.test_services import CTX, place

pytestmark = pytest.mark.django_db

LANGS = ("en", "it", "de", "fr", "es")


def waiting(age_minutes: int = 30, hold_minutes: int = 30) -> Order:
    order = place(state="awaiting_payment")
    now = timezone.now()
    with unchecked():  # the order guard refuses a changed date: age the order on purpose
        Order.objects.filter(pk=order.pk).update(created_at=now - dt.timedelta(minutes=age_minutes))
    StockReservation.objects.create(
        product=ProductFactory.create(),
        order=order,
        quantity=1,
        expires_at=now + dt.timedelta(minutes=hold_minutes),
    )
    order.refresh_from_db()
    return order


def mails() -> list[OutboxEmail]:
    return list(OutboxEmail.objects.filter(template_key=reminder.PAYMENT_INCOMPLETE))


def test_sent_once_inside_the_window() -> None:
    waiting()
    assert reminder.send_due_reminders().sent == 1
    again = reminder.send_due_reminders()  # a rerun or a second worker
    assert again.sent == 0
    assert again.skipped == {"already_sent": 1}
    assert len(mails()) == 1


def test_dry_run_queues_nothing() -> None:
    waiting()
    assert reminder.send_due_reminders(dry_run=True).sent == 1
    assert mails() == []


def test_too_early_too_late_and_paid_get_nothing() -> None:
    waiting(age_minutes=5)
    waiting(age_minutes=90, hold_minutes=30)
    paid = waiting()
    services.transition_order(paid, "paid", ctx=CTX)
    run = reminder.send_due_reminders()
    assert run.sent == 0
    assert mails() == []


def test_no_hold_means_no_deadline_and_no_message() -> None:
    order = waiting()
    StockReservation.objects.filter(order=order).delete()
    assert reminder.send_due_reminders().skipped == {"no_deadline": 1}


@pytest.mark.parametrize("language", LANGS)
def test_message_renders_in_each_language_without_marketing(language: str) -> None:
    order = waiting()
    with unchecked():
        Order.objects.filter(pk=order.pk).update(language=language)
    reminder.send_due_reminders()
    (mail,) = mails()
    rendered = core_services.render_email(mail.template_key, mail.language, mail.context_data)
    assert order.number in rendered.subject
    assert "/account/orders/" in rendered.text_body
    assert "coupon" not in rendered.text_body.lower()


def test_real_payment_failure_restarts_the_clock() -> None:
    """The failure is audited by the real service path; the reminder must find that entry."""
    order = waiting(age_minutes=50, hold_minutes=30)
    failed_at = timezone.now() - dt.timedelta(minutes=5)
    services.record_payment_failed(services.payment_order_ref(order), ctx=CTX)
    AuditLog.objects.filter(action=reminder.PAYMENT_FAILED_ACTION).update(created_at=failed_at)
    assert reminder._candidate(order).failed_at == failed_at
    # Failed 5 minutes ago: inside the 15 minute minimum, so nothing yet, whatever the order's age.
    assert reminder.send_due_reminders().sent == 0
    later = failed_at + dt.timedelta(minutes=20)
    assert reminder.send_due_reminders(now=later).sent == 1


def test_deadline_text_names_the_business_time_zone() -> None:
    text = reminder._deadline_text(timezone.now(), "en")
    assert text.endswith(")")
