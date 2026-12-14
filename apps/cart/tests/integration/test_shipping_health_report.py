"""SHP.8: the daily shipping health report (job, products read, email)."""

import datetime as dt
import re
from decimal import Decimal

import pytest

from apps.cart import engine, services, tasks
from apps.catalog.models import Product
from apps.catalog.tests.factories import ProductFactory, VariantFactory
from apps.core.i18n import primary_language
from apps.core.mail import html_violations
from apps.core.models import OutboxEmail
from apps.core.services import render_email
from apps.core.tasks import schedules
from apps.core.tests.factories import PlatformOperatorFactory
from apps.shipping import engine as shipping
from apps.shipping.engine import HealthReport
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory
from tests.i18n import translated

pytestmark = pytest.mark.django_db


def operator(support_email: str = "support@platform.example") -> None:
    PlatformOperatorFactory.create(
        open_ended=True,
        valid_from=dt.datetime(2020, 1, 1, tzinfo=dt.UTC),
        support_email=support_email,
    )


def test_only_published_products_without_a_weight_are_listed() -> None:
    missing = published(weight_kg=None)
    zero = published(weight_kg=Decimal("0"))
    published(weight_kg=Decimal("0.5"))
    ProductFactory.create(status=Product.Status.DRAFT, weight_kg=None)
    assert listed() == {missing.pk, zero.pk}


def test_the_job_emails_the_report_once_a_day() -> None:
    operator()
    published(weight_kg=None)
    tasks.shipping_health_report.func(timestamp=0)
    email = OutboxEmail.objects.get()
    assert email.recipient == "support@platform.example"
    assert email.template_key == services.HEALTH_REPORT_EMAIL_TEMPLATE
    tasks.shipping_health_report.func(timestamp=0)
    assert OutboxEmail.objects.count() == 1
    assert "cart.shipping_health_report" in {s.task_name for s in schedules()}


def test_a_report_without_findings_sends_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    operator()
    monkeypatch.setattr(services, "run_health_check", lambda _products=(): HealthReport(()))
    report = services.send_shipping_health_report()
    assert report.ok
    assert not OutboxEmail.objects.exists()


def test_no_recipient_sends_nothing_but_still_reports() -> None:
    product = published(weight_kg=None)
    report = services.send_shipping_health_report()
    assert not OutboxEmail.objects.exists()
    assert [f.subject for f in report.of(shipping.PRODUCTS_WITHOUT_WEIGHT)] == [product.sku]


def test_the_email_renders_the_findings_in_the_requested_language() -> None:
    operator()
    product = published(weight_kg=None)
    report = services.send_shipping_health_report()
    rendered = render_email(
        services.HEALTH_REPORT_EMAIL_TEMPLATE,
        primary_language(),
        engine.health_email_context(report),
    )
    assert product.sku in rendered.text_body
    assert str(len(report.findings)) in rendered.subject
    assert html_violations(rendered.html_body) == []
    for msgid in ("Active vendors with no shipping method", "Published products without a weight"):
        title = translated(msgid)
        assert title in rendered.text_body
        assert title in rendered.html_body


def test_a_clean_report_says_so() -> None:
    rendered = render_email(
        services.HEALTH_REPORT_EMAIL_TEMPLATE,
        primary_language(),
        engine.health_email_context(HealthReport(())),
    )
    assert rendered.subject.strip() == translated("Shipping health check: all clear")


@pytest.mark.parametrize("check", shipping.HEALTH_CHECKS)
def test_every_check_has_a_title_in_the_email(check: str) -> None:
    report = HealthReport((shipping.Finding(check, "ref:1", "Subject"),))
    rendered = render_email(
        services.HEALTH_REPORT_EMAIL_TEMPLATE,
        primary_language(),
        engine.health_email_context(report),
    )
    assert re.search(r"^1 - \S", rendered.text_body, re.MULTILINE), check
    assert re.search(r"<h3>\S[^<]* \(1\)</h3>", rendered.html_body), check


# --- Check 5 reads variants (the weight of a unit is the variant's override, else the product's)


def published(**fields: object) -> Product:
    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE)
    return ProductFactory.create(vendor=vendor, status=Product.Status.PUBLISHED, **fields)


def listed() -> set[int]:
    return {p.pk for p in services.published_products_without_weight()}


def test_a_variable_product_whose_variants_all_carry_a_weight_is_fine() -> None:
    product = published(kind=Product.Kind.VARIABLE, weight_kg=None)
    VariantFactory.create(product=product, weight_kg_override=Decimal("0.4"))
    VariantFactory.create(product=product, weight_kg_override=Decimal("0.6"))
    assert product.pk not in listed()


def test_a_variant_without_any_weight_is_reported() -> None:
    product = published(kind=Product.Kind.VARIABLE, weight_kg=None)
    VariantFactory.create(product=product, weight_kg_override=Decimal("0.4"))
    VariantFactory.create(product=product, weight_kg_override=None)
    assert product.pk in listed()


def test_a_variant_override_of_zero_is_a_missing_weight() -> None:
    product = published(kind=Product.Kind.VARIABLE, weight_kg=Decimal("0.5"))
    VariantFactory.create(product=product, weight_kg_override=Decimal("0"))
    assert product.pk in listed()


def test_a_variant_without_override_uses_the_product_weight() -> None:
    product = published(kind=Product.Kind.VARIABLE, weight_kg=Decimal("0.5"))
    VariantFactory.create(product=product, weight_kg_override=None)
    assert product.pk not in listed()


def test_products_of_vendors_that_are_not_active_are_not_listed() -> None:
    gone = ProductFactory.create(
        vendor=VendorFactory.create(status=Vendor.Status.SUSPENDED),
        status=Product.Status.PUBLISHED,
        weight_kg=None,
    )
    assert gone.pk not in listed()
