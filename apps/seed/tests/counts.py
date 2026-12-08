"""The row counts of the models the demo seed writes (ARC.10), to prove a run changed nothing."""

from apps.accounts.models import User
from apps.catalog.models import Product, ProductTranslation, Variant
from apps.catalog.taxonomy import Category
from apps.cms.models import LegalPage, StandardPage
from apps.core.models import AuditLog
from apps.events.models import EventPage
from apps.payments.models import ConnectedAccount
from apps.shipping.models import ShippingMethod, ShippingZone, SpecialAreaTreatment
from apps.tax.models import TaxRate
from apps.vendors.models import CommissionRule, Vendor

SEEDED_MODELS = (
    Vendor,
    Product,
    ProductTranslation,
    Variant,
    Category,
    ShippingZone,
    ShippingMethod,
    SpecialAreaTreatment,
    TaxRate,
    CommissionRule,
    StandardPage,
    LegalPage,
    EventPage,
    ConnectedAccount,
    User,
    AuditLog,
)


def counts() -> dict[str, int]:
    return {model.__name__: model.objects.count() for model in SEEDED_MODELS}
