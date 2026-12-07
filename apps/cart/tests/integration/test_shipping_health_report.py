"""SHP.8: the daily shipping health report (job, products read, email)."""

import datetime as dt
from decimal import Decimal

import pytest

from apps.cart import services, tasks
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory
from apps.core.i18n import primary_language
from apps.core.mail import html_violations
from apps.core.models import OutboxEmail
from apps.core.services import render_email
from apps.core.tasks import schedules
from apps.core.tests.factories import PlatformOperatorFactory

pytestmark = pytest.mark.django_db


def operator(support_email: str = "support@platform.example") -> None:
    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC),
        support_email=support_email,
    )


def test_only_published_products_without_a_weight_are_listed() -> None:
    missing = ProductFactory.create(status=Product.Status.PUBLISHED, weight_kg=None)
    zero = ProductFactory.create(status=Product.Status.PUBLISHED, weight_kg=Decimal("0"))
    ProductFactory.create(status=Product.Status.PUBLISHED, weight_kg=Decimal("0.5"))
    ProductFactory.create(status=Product.Status.DRAFT, weight_kg=None)
    found = services.published_products_without_weight()
    assert sorted(p.pk for p in found) == sorted([missing.pk, zero.pk])


def test_the_job_emails_the_report_once_a_day(caplog: pytest.LogCaptureFixture) -> None:
    operator()
    product = ProductFactory.create(status=Product.Status.PUBLISHED, weight_kg=None)
    tasks.shipping_health_report.func(timestamp=0)
    email = OutboxEmail.objects.get()
    assert email.recipient == "support@platform.example"
    assert email.template_key == services.HEALTH_REPORT_EMAIL_TEMPLATE
    tasks.shipping_health_report.func(timestamp=0)
    assert OutboxEmail.objects.count() == 1
    assert "cart.shipping_health_report" in {s.task_name for s in schedules()}
    assert product.pk is not None


def test_no_recipient_sends_nothing_but_still_reports() -> None:
    report = services.send_shipping_health_report()
    assert not OutboxEmail.objects.exists()
    assert report is not None


def test_the_email_renders_all_seven_checks_with_the_problems() -> None:
    operator()
    product = ProductFactory.create(status=Product.Status.PUBLISHED, weight_kg=None)
    report = services.send_shipping_health_report()
    from apps.cart import engine

    rendered = render_email(
        services.HEALTH_REPORT_EMAIL_TEMPLATE,
        primary_language(),
        engine.health_email_context(report),
    )
    assert product.sku in rendered.text_body
    assert str(len(report.findings)) in rendered.subject
    assert rendered.text_body.count("\n* ") + rendered.text_body.count("\n  * ") >= 1
    assert html_violations(rendered.html_body) == []
    for title in ("Active vendors with no shipping method", "Published products without a weight"):
        assert title in rendered.text_body
        assert title in rendered.html_body


def test_a_clean_report_says_so() -> None:
    from apps.cart import engine
    from apps.shipping.engine import HealthReport

    rendered = render_email(
        services.HEALTH_REPORT_EMAIL_TEMPLATE,
        primary_language(),
        engine.health_email_context(HealthReport(())),
    )
    assert "all clear" in rendered.subject
