"""factory_boy factories for compliance (CMP.3).

Names, addresses and contacts are synthetic (example.* domains), never real manufacturers.
"""

import datetime as dt
import uuid
from decimal import Decimal

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.catalog.tests.factories import ProductFactory
from apps.compliance.models import (
    CountryWarningLanguages,
    ErasureRequest,
    GpsrInfo,
    GpsrSafetyText,
    Notice,
    ProductRestriction,
    SafetyCase,
    StatementOfReasons,
    SuppressedEmail,
    SwissCounterAlert,
    SwissCounterConfig,
    TerminationNotice,
    TransparencySubmission,
    VendorGpsrDefaults,
    WithdrawalStatement,
)
from apps.core.i18n import primary_language
from apps.core.privacy import suppression_digest
from apps.orders.tests.factories import VendorOrderFactory
from apps.vendors.tests.factories import VendorFactory


class VendorGpsrDefaultsFactory(DjangoModelFactory[VendorGpsrDefaults]):
    """A vendor that is its own manufacturer, in Italy."""

    class Meta:
        model = VendorGpsrDefaults

    vendor = factory.SubFactory(VendorFactory)
    manufacturer_name = factory.Sequence(lambda n: f"Maker {n} S.r.l.")
    manufacturer_address = "Via Esempio 1, 00100 Roma"
    manufacturer_contact = factory.Sequence(lambda n: f"safety{n}@maker.example")
    manufacturer_country = "IT"


class GpsrInfoFactory(DjangoModelFactory[GpsrInfo]):
    """A product's own GPSR data: only a model number; the vendor defaults fill the rest."""

    class Meta:
        model = GpsrInfo

    product = factory.SubFactory(ProductFactory)
    model_number = factory.Sequence(lambda n: f"MODEL-{n:04d}")


class GpsrSafetyTextFactory(DjangoModelFactory[GpsrSafetyText]):
    """English warnings for a product."""

    class Meta:
        model = GpsrSafetyText

    product = factory.SubFactory(ProductFactory)
    language = factory.LazyFunction(primary_language)
    warnings = "Keep out of the reach of children."


class SafetyCaseFactory(DjangoModelFactory[SafetyCase]):
    """An open safety notice about a vendor's product, due in three working days."""

    class Meta:
        model = SafetyCase

    product = factory.SubFactory(ProductFactory)
    vendor = factory.SelfAttribute("product.vendor")
    product_sku = factory.SelfAttribute("product.sku")
    kind = SafetyCase.Kind.SAFETY_NOTICE
    received_at = factory.LazyFunction(timezone.now)
    due_on = factory.LazyFunction(lambda: timezone.localdate() + dt.timedelta(days=3))
    summary = "A buyer reports a safety problem."


class CountryWarningLanguagesFactory(DjangoModelFactory[CountryWarningLanguages]):
    """A country outside the seeded EU and EEA rows, with one accepted language."""

    class Meta:
        model = CountryWarningLanguages

    country = factory.Iterator(["CH", "GB", "TR", "AL", "RS", "UA", "MD", "ME", "MK", "BA"])
    languages = factory.LazyFunction(lambda: ["de"])


class NoticeFactory(DjangoModelFactory[Notice]):
    """A received notice about a product, with a notifier (synthetic example.* data)."""

    class Meta:
        model = Notice

    target_kind = Notice.TargetKind.PRODUCT
    url = factory.Sequence(lambda n: f"https://shop.example.com/products/item-{n}/")
    category = Notice.Category.GENERAL
    explanation = "The item is counterfeit."
    notifier_name = "Ada Reporter"
    notifier_email = factory.Sequence(lambda n: f"reporter{n}@example.org")
    notifier_language = factory.LazyFunction(primary_language)
    status = Notice.Status.RECEIVED
    good_faith = True
    decided_at = factory.LazyAttribute(
        lambda n: timezone.now() if n.status in ("action_taken", "no_action") else None
    )


class ErasureRequestFactory(DjangoModelFactory[ErasureRequest]):
    """A pending account erasure for a new user."""

    class Meta:
        model = ErasureRequest

    user = factory.SubFactory(UserFactory)


class StatementOfReasonsFactory(DjangoModelFactory[StatementOfReasons]):
    """A sent statement for a removed product of a vendor, on the platform's own initiative."""

    class Meta:
        model = StatementOfReasons

    vendor = factory.SubFactory(VendorFactory)
    target_kind = StatementOfReasons.TargetKind.PRODUCT
    target_ref = factory.LazyFunction(uuid.uuid4)
    restriction = "remove"
    scope = "The product is no longer shown or sold"
    facts = "The listing offers a counterfeit item."
    ground_kind = "illegal_content"
    ground = "Trade mark infringement"
    transparency_explanation = "Counterfeit item offered."
    language = factory.LazyFunction(primary_language)
    sent_at = factory.LazyFunction(timezone.now)


class TransparencySubmissionFactory(DjangoModelFactory[TransparencySubmission]):
    """A pending article 24(5) record of a statement."""

    class Meta:
        model = TransparencySubmission

    statement = factory.SubFactory(StatementOfReasonsFactory)
    payload = factory.LazyFunction(lambda: {"puid": "x"})


class ProductRestrictionFactory(DjangoModelFactory[ProductRestriction]):
    """An active hold on a product."""

    class Meta:
        model = ProductRestriction

    product = factory.SubFactory(ProductFactory)
    statement = factory.SubFactory(StatementOfReasonsFactory)


class TerminationNoticeFactory(DjangoModelFactory[TerminationNotice]):
    """A pending notice of termination given now, effective in 30 days, to an active vendor."""

    class Meta:
        model = TerminationNotice

    vendor = factory.SubFactory(VendorFactory, status="active")
    facts = "The storefront keeps selling goods the terms forbid."
    ground = "Platform terms, prohibited goods"
    notice_days = 30
    language = factory.LazyFunction(primary_language)
    issued_at = factory.LazyFunction(timezone.now)
    effective_at = factory.LazyAttribute(lambda n: n.issued_at + dt.timedelta(days=30))


class SuppressedEmailFactory(DjangoModelFactory[SuppressedEmail]):
    """A suppressed address, digested through the real keyed hash."""

    class Meta:
        model = SuppressedEmail

    digest = factory.Sequence(lambda n: suppression_digest(f"suppressed{n}@example.com"))
    reason = SuppressedEmail.Reason.UNSUBSCRIBED


class WithdrawalStatementFactory(DjangoModelFactory[WithdrawalStatement]):
    """A recorded withdrawal from a vendor order; the order is the vendor order's own."""

    class Meta:
        model = WithdrawalStatement

    vendor_order = factory.SubFactory(VendorOrderFactory)
    order = factory.SelfAttribute("vendor_order.order")
    submitted_at = factory.LazyFunction(timezone.now)
    language = factory.LazyFunction(primary_language)


class SwissCounterConfigFactory(DjangoModelFactory[SwissCounterConfig]):
    """Swiss counter data (CMP.15), open-ended. Tests that change it use the audited service."""

    class Meta:
        model = SwissCounterConfig

    eur_chf_rate = Decimal("0.94")
    import_vat_rate = Decimal("8.1")
    valid_from = factory.LazyFunction(lambda: dt.datetime(2020, 1, 1, tzinfo=dt.UTC))


class SwissCounterAlertFactory(DjangoModelFactory[SwissCounterAlert]):
    """A Swiss counter alert level already sent this year (CMP.15)."""

    class Meta:
        model = SwissCounterAlert

    year = factory.LazyFunction(lambda: timezone.now().year)
    level = factory.Sequence(lambda n: 70 + n)  # distinct per row: (year, level) is unique
    total_chf = Decimal("70000.00")
    threshold_chf = Decimal("100000.00")
    sent_at = factory.LazyFunction(timezone.now)
