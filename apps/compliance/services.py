"""Compliance services. GPSR product data, vendor defaults and the publication block (CMP.3).

Every write is validated, returned as a ChangeSet (dry-run) and audited: GPSR data is a legal
fact shown to consumers and to market surveillance authorities. The publication block is
registered with `apps.catalog.publishing` by `ComplianceConfig.ready()`, so the catalog
publishing services (CAT.10) refuse a product whose GPSR data is incomplete.

Also here: the warnings and safety information per language, the GPSR block of the product page
(`gpsr_display`, rendered by `{% product_safety %}`), and the article 22 safety cases (authority
orders, safety notices) with their working-day deadlines and the overdue alert (log, audit and an
email to the operator's compliance address), and the warnings-language check per destination
country (owner decisions 2026-11-09) with its staff-edited country -> languages map.

A published product never silently loses its GPSR data: a product edit, a product GPSR write or a
vendor defaults write that would make a published product incomplete is refused, and a nightly
job flags any published product that fails the check anyway
(`flag_published_products_failing_gpsr`).
"""

import datetime as dt
import json
import logging
import re
import uuid
from collections.abc import Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlsplit, urlunsplit

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.utils.translation import get_language_info
from django.utils.translation import gettext_lazy as _

from apps.catalog.models import Product, ProductStatus
from apps.catalog.services import save_product
from apps.cms.services import legal_page_plain_text, legal_section_tags, legal_section_texts
from apps.core.audit import AuditContext, record
from apps.core.changeset import ChangeSet
from apps.core.countries import OFFICIAL_LANGUAGES, InvalidCountry, normalize_country
from apps.core.flags import TtlCache
from apps.core.i18n import configured_languages
from apps.core.models import PLATFORM_OWNER_CODENAME, AuditLog
from apps.core.privacy import keyed_hash, normalise_email, suppression_digest
from apps.core.services import (
    NoPlatformOperator,
    audit_changes,
    business_tz,
    consume_rate_limit,
    current_operator,
    email_language,
    enqueue_email,
    is_platform_owner,
    run_mutation,
    save_audited,
)
from apps.core.validity import NoValidRow, next_start_error, pick_valid
from apps.events.models import EventPage
from apps.events.services import hide_event
from apps.orders.models import CustomerTaxStatus, VendorOrder, VendorOrderState
from apps.vendors.engine import CLOSED as _CLOSED
from apps.vendors.engine import SUSPENDED as _SUSPENDED
from apps.vendors.engine import InvalidTransition
from apps.vendors.models import Vendor, VendorContract, VendorContractTranslation, VendorMember
from apps.vendors.scoping import is_platform_staff
from apps.vendors.services import change_status as change_vendor_status
from apps.vendors.services import current_contract, save_contract

from . import engine, terms_clauses
from .models import (
    CountryWarningLanguages,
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
)

if TYPE_CHECKING:
    from django.db.models import QuerySet

logger = logging.getLogger(__name__)

VENDOR_DEFAULTS_CREATED: Final = "compliance.gpsr_defaults.created"
VENDOR_DEFAULTS_UPDATED: Final = "compliance.gpsr_defaults.updated"
PRODUCT_GPSR_CREATED: Final = "compliance.gpsr.created"
PRODUCT_GPSR_UPDATED: Final = "compliance.gpsr.updated"

VENDOR_DEFAULTS_FIELDS: Final = engine.PARTY_FIELDS
PRODUCT_GPSR_FIELDS: Final = (*engine.PARTY_FIELDS, "model_number", "batch")

MISSING_MESSAGES: Final = {
    "manufacturer_name": _("GPSR: the manufacturer's name is missing."),
    "manufacturer_address": _("GPSR: the manufacturer's postal address is missing."),
    "manufacturer_contact": _("GPSR: the manufacturer's email or web address is missing."),
    "manufacturer_country": _("GPSR: the manufacturer's country is missing."),
    engine.PRODUCT_IDENTIFIER: _(
        "GPSR: the product needs an identifier (GTIN, MPN, model or batch number)."
    ),
    "eu_responsible_name": _(
        "GPSR: the manufacturer is outside the EU; the EU responsible person is missing."
    ),
    "eu_responsible_address": _(
        "GPSR: the postal address of the EU responsible person is missing."
    ),
    "eu_responsible_contact": _(
        "GPSR: the email or web address of the EU responsible person is missing."
    ),
}


def vendor_defaults_snapshot(defaults: VendorGpsrDefaults) -> dict[str, Any]:
    return {
        "vendor": str(defaults.vendor.public_id),
        **{name: getattr(defaults, name) for name in VENDOR_DEFAULTS_FIELDS},
    }


def gpsr_snapshot(info: GpsrInfo) -> dict[str, Any]:
    return {
        "product": str(info.product.public_id),
        "vendor": str(info.product.vendor.public_id),
        **{name: getattr(info, name) for name in PRODUCT_GPSR_FIELDS},
    }


def _assign(
    instance: VendorGpsrDefaults | GpsrInfo, data: Mapping[str, Any], allowed: tuple[str, ...]
) -> None:
    """Set `data` on `instance` and validate it; raise ValidationError, also before a dry run."""
    unknown = sorted(set(data) - set(allowed))
    if unknown:
        raise ValidationError({name: "This field cannot be set here." for name in unknown})
    for name, value in data.items():
        setattr(instance, name, "" if value is None else str(value).strip())
    errors: dict[str, list[str]] = {}
    for name in engine.CONTACT_FIELDS:
        message = engine.contact_error(getattr(instance, name))
        if message is not None:
            errors.setdefault(name, []).append(message)
    try:
        instance.full_clean(validate_unique=False, validate_constraints=False)
    except ValidationError as exc:
        for name, messages in exc.message_dict.items():
            errors.setdefault(name, []).extend(messages)
    if errors:
        raise ValidationError(errors)


def set_vendor_gpsr_defaults(
    vendor: Vendor, data: Mapping[str, Any], *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Create or update `vendor`'s GPSR defaults with the fields in `data` (others are kept).

    Raises ValidationError for unknown fields, an invalid country or a contact that is not an
    email or web address, or when a published product that uses the defaults would lose
    mandatory GPSR data, also on dry-run.
    """
    with transaction.atomic():
        stored = VendorGpsrDefaults.objects.select_for_update().filter(vendor=vendor).first()
        defaults = stored or VendorGpsrDefaults(vendor=vendor)
        before = _parties(stored)
        _assign(defaults, data, VENDOR_DEFAULTS_FIELDS)
        _refuse_breaking_published_products(vendor, before, _parties(defaults))
        return save_audited(
            defaults,
            vendor_defaults_snapshot,
            key=str(vendor.public_id),
            ctx=ctx,
            created=VENDOR_DEFAULTS_CREATED,
            updated=VENDOR_DEFAULTS_UPDATED,
            dry_run=dry_run,
        )


def set_product_gpsr(
    product: Product, data: Mapping[str, Any], *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Create or update `product`'s own GPSR data with the fields in `data` (others are kept).

    Leave a whole block empty to use the vendor defaults for it. Raises ValidationError as
    `set_vendor_gpsr_defaults`, and when `product` is published and would lose mandatory GPSR
    data, also on dry-run.
    """
    with transaction.atomic():
        info = (
            GpsrInfo.objects.select_for_update()
            .select_related("product__vendor")
            .filter(product=product)
            .first()
        ) or GpsrInfo(product=product)
        published = Product.objects.filter(pk=product.pk, status=ProductStatus.PUBLISHED).exists()
        if published:
            stored_defaults = VendorGpsrDefaults.objects.filter(vendor_id=product.vendor_id)
            defaults = _parties(stored_defaults.first())
            before = gpsr_facts(product, info if info.pk else None, defaults)
        _assign(info, data, PRODUCT_GPSR_FIELDS)
        if published:
            _refuse_new_gaps(before, gpsr_facts(product, info, defaults))
        changes = save_audited(
            info,
            gpsr_snapshot,
            key=str(product.public_id),
            ctx=ctx,
            created=PRODUCT_GPSR_CREATED,
            updated=PRODUCT_GPSR_UPDATED,
            dry_run=dry_run,
        )
    if not dry_run:
        product.gpsr = info
    return changes


def _parties(row: VendorGpsrDefaults | GpsrInfo | None) -> engine.GpsrParties | None:
    if row is None:
        return None
    return engine.GpsrParties(**{name: getattr(row, name) for name in engine.PARTY_FIELDS})


def gpsr_facts(
    product: Product, info: GpsrInfo | None, defaults: engine.GpsrParties | None
) -> engine.GpsrFacts:
    """The GPSR data of `product` with its own row `info` and its vendor's `defaults`."""
    identifiers = [product.gtin, product.mpn]
    if info is not None:
        identifiers += [info.model_number, info.batch]
    return engine.GpsrFacts(
        parties=engine.merge_parties(_parties(info), defaults), identifiers=tuple(identifiers)
    )


def effective_gpsr(product: Product) -> engine.GpsrFacts:
    """The GPSR data `product` would be published with: its own, then its vendor's defaults."""
    info = GpsrInfo.objects.filter(product_id=product.pk).first()
    defaults = VendorGpsrDefaults.objects.filter(vendor_id=product.vendor_id).first()
    return gpsr_facts(product, info, _parties(defaults))


PUBLISHED_LOSES_GPSR: Final = _(
    "This product is published: the change would remove mandatory GPSR data. Unpublish it "
    "first or keep the data complete."
)
MAX_SKUS_IN_MESSAGE: Final = 20


def _new_gaps(before: engine.GpsrFacts, after: engine.GpsrFacts) -> tuple[str, ...]:
    """The mandatory GPSR data `after` lacks that `before` had."""
    had = set(engine.gpsr_missing(before))
    return tuple(code for code in engine.gpsr_missing(after) if code not in had)


def _refuse_new_gaps(before: engine.GpsrFacts, after: engine.GpsrFacts) -> None:
    gaps = _new_gaps(before, after)
    if gaps:
        raise ValidationError(
            {
                "gpsr": [
                    ValidationError(str(PUBLISHED_LOSES_GPSR), code="gpsr_published"),
                    *(ValidationError(str(MISSING_MESSAGES[code])) for code in gaps),
                ]
            }
        )


def _refuse_breaking_published_products(
    vendor: Vendor, before: engine.GpsrParties | None, after: engine.GpsrParties | None
) -> None:
    """Refuse new vendor defaults that would leave a published product of `vendor` without
    mandatory GPSR data it has now (products already incomplete are the nightly check's)."""
    products = list(Product.objects.filter(vendor=vendor, status=ProductStatus.PUBLISHED))
    infos = {info.product_id: info for info in GpsrInfo.objects.filter(product__in=products)}
    broken = sorted(
        product.sku
        for product in products
        if _new_gaps(
            gpsr_facts(product, infos.get(product.pk), before),
            gpsr_facts(product, infos.get(product.pk), after),
        )
    )
    if broken:
        shown = ", ".join(broken[:MAX_SKUS_IN_MESSAGE])
        more = len(broken) - MAX_SKUS_IN_MESSAGE
        raise ValidationError(
            {
                "gpsr": _(
                    "These defaults would remove mandatory GPSR data from published products "
                    "that use them: %(skus)s%(more)s. Complete those products' own GPSR data or "
                    "unpublish them first."
                )
                % {"skus": shown, "more": f" (+{more})" if more > 0 else ""}
            }
        )


def gpsr_publication_blockers(product: Product) -> tuple[str, ...]:
    """Codes of the mandatory GPSR data `product` lacks (`engine.gpsr_missing`)."""
    return engine.gpsr_missing(effective_gpsr(product))


def gpsr_blocking_messages(product: Product) -> list[str]:
    """The publication check registered with `apps.catalog.publishing`."""
    return [str(MISSING_MESSAGES[code]) for code in gpsr_publication_blockers(product)]


def check_gpsr_publishable(product: Product) -> None:
    """Raise ValidationError (field "gpsr", code "gpsr_missing") unless GPSR data is complete."""
    messages = gpsr_blocking_messages(product)
    if messages:
        raise ValidationError(
            {"gpsr": [ValidationError(message, code="gpsr_missing") for message in messages]}
        )


# --- Warnings and safety information, per language (GPSR art. 19(c))

SAFETY_TEXT_CREATED: Final = "compliance.gpsr_text.created"
SAFETY_TEXT_UPDATED: Final = "compliance.gpsr_text.updated"
SAFETY_TEXT_FIELDS: Final = ("warnings", "safety_information")


def safety_text_snapshot(text: GpsrSafetyText) -> dict[str, Any]:
    return {
        "product": str(text.product.public_id),
        "vendor": str(text.product.vendor.public_id),
        "language": text.language,
        **{name: getattr(text, name) for name in SAFETY_TEXT_FIELDS},
    }


def set_product_safety_text(
    product: Product,
    language: str,
    data: Mapping[str, Any],
    *,
    ctx: AuditContext,
    dry_run: bool = False,
) -> ChangeSet:
    """Create or update `product`'s warnings and safety information in `language` with the
    fields in `data` (others are kept). Raises ValidationError for an unknown field or a language
    that is not configured, also on dry-run."""
    unknown = sorted(set(data) - set(SAFETY_TEXT_FIELDS))
    if unknown:
        raise ValidationError({name: "This field cannot be set here." for name in unknown})
    with transaction.atomic():
        text = (
            GpsrSafetyText.objects.select_for_update()
            .select_related("product__vendor")
            .filter(product=product, language=language)
            .first()
        ) or GpsrSafetyText(product=product, language=language)
        for name, value in data.items():
            setattr(text, name, "" if value is None else str(value).strip())
        text.full_clean(validate_unique=False, validate_constraints=False)
        return save_audited(
            text,
            safety_text_snapshot,
            key=f"{product.public_id}:{language}",
            ctx=ctx,
            created=SAFETY_TEXT_CREATED,
            updated=SAFETY_TEXT_UPDATED,
            dry_run=dry_run,
        )


# --- What the product page shows (GPSR art. 19; the page is CAT.7)


@dataclass(frozen=True)
class GpsrDisplay:
    """The GPSR block of a product page: who answers for the product, how to identify it, and
    its warnings in `text_language` ("" when it has none), named `text_language_name`."""

    parties: engine.GpsrParties
    identifiers: tuple[tuple[str, str], ...]
    needs_eu_responsible: bool
    warnings: str = ""
    safety_information: str = ""
    text_language: str = ""
    text_language_name: str = ""


def _language_name(code: str) -> str:
    try:
        return str(get_language_info(code)["name_local"])
    except KeyError:
        return code


def display_language(
    available: frozenset[str] | set[str], language: str, accepted: tuple[str, ...] = ()
) -> str:
    """Which of the `available` text languages the page shows: `language`, else one the
    destination accepts (`accepted`, in order), else the primary language, else the first
    available one; "" when there is none. The warnings always show when they exist (art. 19(c))."""
    for code in (language, *accepted, settings.LANGUAGE_CODE):
        if code in available:
            return code
    return min(available, default="")


def gpsr_display(product: Product, language: str, country: str = "") -> GpsrDisplay:
    """The GPSR data shown on `product`'s page in `language` for a visitor shipping to
    `country` (optional): its own data, then its vendor's defaults; texts as `display_language`
    picks them."""
    facts = effective_gpsr(product)
    info = GpsrInfo.objects.filter(product_id=product.pk).first()
    labelled = [("GTIN", product.gtin), ("MPN", product.mpn)]
    if info is not None:
        labelled += [("Model", info.model_number), ("Batch", info.batch)]
    texts = {
        row.language: row
        for row in GpsrSafetyText.objects.filter(product_id=product.pk)
        if row.warnings.strip() or row.safety_information.strip()
    }
    accepted: tuple[str, ...] = ()
    if country:
        try:
            accepted = country_warning_languages().get(normalize_country(country), ())
        except InvalidCountry:
            accepted = ()
    text = texts.get(display_language(set(texts), language, accepted))
    return GpsrDisplay(
        parties=facts.parties,
        identifiers=tuple((label, value) for label, value in labelled if value.strip()),
        needs_eu_responsible=engine.needs_eu_responsible(facts.parties.manufacturer_country),
        warnings=text.warnings if text else "",
        safety_information=text.safety_information if text else "",
        text_language=text.language if text else "",
        text_language_name=_language_name(text.language) if text else "",
    )


# --- GPSR article 22: authority orders and safety notices with working-day deadlines

SAFETY_CASE_OPENED: Final = "compliance.safety_case.opened"
SAFETY_CASE_CLOSED: Final = "compliance.safety_case.closed"
SAFETY_CASE_OVERDUE: Final = "compliance.safety_case.overdue"
SAFETY_CASE_MODEL: Final = "compliance.safetycase"
SAFETY_CASE_FIELDS: Final = (
    "kind",
    "product_sku",
    "reference",
    "authority",
    "summary",
    "received_at",
    "due_on",
    "status",
    "closed_at",
    "resolution",
    "overdue_alerted_at",
)
#: The overdue check runs as a background job (`compliance.flag_overdue_safety_cases`).
SYSTEM_CTX: Final = AuditContext(
    actor_label="task:compliance.flag_overdue_safety_cases", source=AuditLog.Source.TASK
)


def safety_case_snapshot(case: SafetyCase) -> dict[str, Any]:
    return {
        "vendor": str(case.vendor.public_id),
        "product": str(case.product.public_id) if case.product else None,
        **{name: getattr(case, name) for name in SAFETY_CASE_FIELDS},
    }


def public_holidays() -> frozenset[dt.date]:
    """The public holidays the deadlines skip: `settings.COMPLIANCE_PUBLIC_HOLIDAYS` (ISO dates).

    Empty by default: working days are Monday to Friday, which gives the earliest deadline
    (owner decision 2026-11-09). The engine still takes a holiday set for when that changes.
    """
    return frozenset(
        dt.date.fromisoformat(day) for day in getattr(settings, "COMPLIANCE_PUBLIC_HOLIDAYS", ())
    )


def _business_date(moment: dt.datetime) -> dt.date:
    """The calendar day of `moment` in business time (`business_tz(moment)`, ARC.27)."""
    return timezone.localtime(moment, business_tz(moment)).date()


#: How far in the future a receipt time may be (clocks of different machines).
RECEIPT_CLOCK_SKEW: Final = dt.timedelta(minutes=5)


def open_safety_case(
    *,
    vendor: Vendor,
    kind: str,
    received_at: dt.datetime,
    summary: str,
    ctx: AuditContext,
    product: Product | None = None,
    reference: str = "",
    authority: str = "",
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Record an authority order or a safety notice about `vendor` (and `product`), with its
    deadline: the 2nd (order) or 3rd (notice) working day after the day of receipt in business
    time. Raises ValidationError for another vendor's product, a receipt later than `now` (plus
    `RECEIPT_CLOCK_SKEW`: a future receipt would push the deadline out) or missing data, also on
    dry-run.
    """
    if received_at > (now or timezone.now()) + RECEIPT_CLOCK_SKEW:
        raise ValidationError({"received_at": "The receipt cannot be in the future."})
    case = SafetyCase(
        vendor=vendor,
        product=product,
        product_sku=product.sku if product is not None else "",
        kind=kind,
        reference=reference.strip(),
        authority=authority.strip(),
        summary=summary.strip(),
        received_at=received_at,
    )
    if product is not None and product.vendor_id != vendor.pk:
        raise ValidationError({"product": "The product belongs to another vendor."})
    if kind in engine.WORKING_DAYS_TO_ACT:
        case.due_on = engine.safety_case_due_on(
            kind, _business_date(received_at), public_holidays()
        )
    case.full_clean(validate_unique=False)
    changes = ChangeSet()
    changes.create(SAFETY_CASE_MODEL, str(case.public_id), safety_case_snapshot(case))
    if dry_run:
        return changes
    with transaction.atomic():
        case.save()
        audit_changes(changes, ctx=ctx, action=SAFETY_CASE_OPENED)
    return changes


def _locked(case: SafetyCase) -> SafetyCase:
    return (
        SafetyCase.objects.select_for_update(of=("self",))
        .select_related("vendor", "product")
        .get(pk=case.pk)
    )


def close_safety_case(
    case: SafetyCase,
    *,
    resolution: str,
    ctx: AuditContext,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Close an open case with what was done. Raises ValidationError when it is already closed
    or the resolution is empty, also on dry-run."""
    if not resolution.strip():
        raise ValidationError({"resolution": "Say what was done."})
    changes = ChangeSet()
    with transaction.atomic():
        stored = _locked(case)
        if stored.status == SafetyCase.Status.CLOSED:
            raise ValidationError("The case is already closed.")
        before = safety_case_snapshot(stored)
        stored.status = SafetyCase.Status.CLOSED
        stored.closed_at = now or timezone.now()
        stored.resolution = resolution.strip()
        changes.update(
            SAFETY_CASE_MODEL, str(stored.public_id), before, safety_case_snapshot(stored)
        )
        if dry_run:
            return changes
        stored.save(update_fields=["status", "closed_at", "resolution", "updated_at"])
        audit_changes(changes, ctx=ctx, action=SAFETY_CASE_CLOSED)
    case.status, case.closed_at, case.resolution = (
        stored.status,
        stored.closed_at,
        stored.resolution,
    )
    return changes


@dataclass(frozen=True)
class Deadline:
    """A case's deadline as staff see it."""

    due_on: dt.date
    working_days_left: int
    overdue: bool


def safety_case_deadline(case: SafetyCase, *, now: dt.datetime | None = None) -> Deadline:
    today = _business_date(now or timezone.now())
    return Deadline(
        due_on=case.due_on,
        working_days_left=engine.working_days_left(
            case.due_on, today=today, holidays=public_holidays()
        ),
        overdue=engine.is_overdue(
            case.due_on, today=today, closed=case.status == SafetyCase.Status.CLOSED
        ),
    )


def overdue_safety_cases(*, now: dt.datetime | None = None) -> "QuerySet[SafetyCase]":
    """Open cases whose due day has passed (business time)."""
    today = _business_date(now or timezone.now())
    return SafetyCase.objects.filter(status=SafetyCase.Status.OPEN, due_on__lt=today)


OVERDUE_EMAIL_TEMPLATE: Final = "compliance.safety_case_overdue"


def staff_alert_address(at: dt.datetime | None = None) -> str:
    """Where compliance alerts go: the operator's compliance address, else its support address;
    "" when neither is set (or no operator is configured)."""
    try:
        operator = current_operator(at)
    except NoPlatformOperator:
        return ""
    return (operator.compliance_email or operator.support_email).strip()


def overdue_email_context(case: SafetyCase) -> dict[str, Any]:
    """What the overdue alert email shows: the case, never personal data."""
    return {
        "case_id": str(case.public_id),
        "kind": str(case.get_kind_display()),
        "reference": case.reference,
        "authority": case.authority,
        "vendor_name": case.vendor.display_name,
        "product_sku": case.product_sku,
        "received_on": _business_date(case.received_at).isoformat(),
        "due_on": case.due_on.isoformat(),
    }


def _email_overdue(case: SafetyCase, recipient: str) -> None:
    if not recipient:
        logger.warning(
            "GPSR safety case %s is overdue and no compliance or support email address is "
            "configured on the platform operator: no email sent",
            case.public_id,
        )
        return
    enqueue_email(
        recipient=recipient,
        template_key=OVERDUE_EMAIL_TEMPLATE,
        language=settings.LANGUAGE_CODE,
        context=overdue_email_context(case),
        idempotency_key=f"compliance:safety_case:{case.public_id}:overdue",
    )


def flag_overdue_safety_cases(
    *, now: dt.datetime | None = None, ctx: AuditContext = SYSTEM_CTX, dry_run: bool = False
) -> ChangeSet:
    """Alert staff once about each overdue open case: an error in the log (monitoring alerts on
    it), an email to the operator's compliance address (else its support address, through the
    transactional outbox), `overdue_alerted_at` set and an audit entry. A case already flagged
    is left alone. With no compliance or support address configured the case is still flagged
    (the log error is the alert): setting an address later does not resend it. The in-app
    notice for the Catalogue and moderation role is a follow-up (it needs the Manager notices)."""
    moment = now or timezone.now()
    changes = ChangeSet()
    recipient = "" if dry_run else staff_alert_address(moment)
    with transaction.atomic():
        cases = (
            overdue_safety_cases(now=moment)
            .filter(overdue_alerted_at__isnull=True)
            .select_for_update(of=("self",))
            .select_related("vendor", "product")
        )
        for case in cases:
            before = safety_case_snapshot(case)
            case.overdue_alerted_at = moment
            key = str(case.public_id)
            changes.update(SAFETY_CASE_MODEL, key, before, safety_case_snapshot(case))
            if dry_run:
                continue
            case.save(update_fields=["overdue_alerted_at", "updated_at"])
            logger.error(
                "GPSR safety case %s (%s, vendor %s) is overdue: due on %s",
                key,
                case.kind,
                case.vendor.public_id,
                case.due_on.isoformat(),
            )
            _email_overdue(case, recipient)
        if not dry_run:
            audit_changes(changes, ctx=ctx, action=SAFETY_CASE_OVERDUE)
    return changes


# --- GPSR article 19(c): warnings in a language of the destination country (owner decision
# 2026-11-09). A product with warnings is not sold into a country until they exist in one of its
# languages; it stays published and on sale for the other countries.

SALE_CHECK_NAME: Final = "gpsr_warnings"

COUNTRY_LANGUAGES_MODEL: Final = "compliance.countrywarninglanguages"
COUNTRY_LANGUAGES_CREATED: Final = "compliance.country_languages.created"
COUNTRY_LANGUAGES_UPDATED: Final = "compliance.country_languages.updated"
_LANGUAGE_CODE: Final = re.compile(r"[a-z]{2,3}")

CountryLanguages = Mapping[str, tuple[str, ...]]
# This process's copy of the map, kept COMPLIANCE_COUNTRY_LANGUAGES_CACHE_SECONDS (0: no cache).
# An edit clears only the editing process's copy (on commit). Other web and worker processes
# keep the old map until their copy expires, so an edit takes effect everywhere within that
# TTL (300 s by default). Removing a language is the only harmful direction: for that window
# other processes may still allow sale into the country. Edits are rare; accepted as is.
COUNTRY_LANGUAGES_CACHE: TtlCache[CountryLanguages] = TtlCache()


def load_country_warning_languages() -> CountryLanguages:
    """The stored map, over the official languages for a country without a row."""
    stored = {
        country: tuple(languages)
        for country, languages in CountryWarningLanguages.objects.values_list(
            "country", "languages"
        )
    }
    return {**OFFICIAL_LANGUAGES, **stored}


def country_warning_languages() -> CountryLanguages:
    """Country -> the languages its consumers accept warnings in (one is enough). Staff edit it
    (`set_country_warning_languages`); cached per process."""
    return COUNTRY_LANGUAGES_CACHE.get(
        load_country_warning_languages,
        ttl=getattr(settings, "COMPLIANCE_COUNTRY_LANGUAGES_CACHE_SECONDS", 0),
    )


def country_languages_changed_now() -> None:
    """Drop this process's cached map now (tests; the services wait for the commit)."""
    COUNTRY_LANGUAGES_CACHE.clear()


def country_languages_snapshot(row: CountryWarningLanguages) -> dict[str, Any]:
    return {"country": row.country, "languages": list(row.languages)}


def clean_languages(raw: Iterable[str]) -> list[str]:
    """ISO 639-1 codes, lower case, in the given order, without duplicates. Raises
    ValidationError for an empty list or a value that is not a language code."""
    languages: list[str] = []
    for value in raw:
        code = str(value).strip().lower()
        if not _LANGUAGE_CODE.fullmatch(code):
            raise ValidationError({"languages": f"{value!r} is not an ISO 639-1 language code."})
        if code not in languages:
            languages.append(code)
    if not languages:
        raise ValidationError({"languages": "Give at least one language."})
    return languages


def set_country_warning_languages(
    country: str, languages: Iterable[str], *, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Set the languages `country` accepts warnings in (staff only; audited). Warnings in any
    one of them unblock sale into `country`. Raises ValidationError for an invalid country or
    language list, also on dry-run."""
    try:
        code = normalize_country(country)
    except InvalidCountry as exc:
        raise ValidationError({"country": str(exc)}) from exc
    cleaned = clean_languages(languages)
    with transaction.atomic():
        row = CountryWarningLanguages.objects.select_for_update().filter(
            country=code
        ).first() or CountryWarningLanguages(country=code)
        row.languages = cleaned
        row.full_clean(validate_unique=False, validate_constraints=False)
        changes = save_audited(
            row,
            country_languages_snapshot,
            key=code,
            ctx=ctx,
            created=COUNTRY_LANGUAGES_CREATED,
            updated=COUNTRY_LANGUAGES_UPDATED,
            dry_run=dry_run,
        )
        if not dry_run:
            transaction.on_commit(COUNTRY_LANGUAGES_CACHE.clear)
    return changes


def warning_languages(product: Product) -> frozenset[str]:
    """The languages `product` has non-empty warnings in."""
    return frozenset(
        language
        for language, warnings in GpsrSafetyText.objects.filter(product_id=product.pk).values_list(
            "language", "warnings"
        )
        if warnings.strip()
    )


def warnings_sale_check(product: Product, country: str) -> engine.WarningsSaleCheck:
    """May `product` be sold into `country` as far as its warnings' language goes?
    Raises ValidationError for a value that is not a country code."""
    try:
        return engine.warnings_sale_check(
            warning_languages(product), country, country_warning_languages()
        )
    except InvalidCountry as exc:
        raise ValidationError({"country": str(exc)}) from exc


def warnings_sale_messages(product: Product, country: str) -> list[str]:
    """The sale check registered with `apps.catalog.selling` (the checkout, ORD.3, asks)."""
    check = warnings_sale_check(product, country)
    if check.allowed:
        return []
    return [
        str(
            _(
                "This product cannot be shipped to %(country)s: its safety warnings are not "
                "available in a language of that country (%(languages)s)."
            )
            % {"country": check.country, "languages": ", ".join(check.country_languages)}
        )
    ]


@dataclass(frozen=True)
class WarningsGap:
    """A country `product` is not sold into: its `languages` (warnings in one is enough), and
    those among them the platform offers (`offered`): the vendor can add those right away; the
    others need the platform to add the language first."""

    country: str
    languages: tuple[str, ...]
    offered: tuple[str, ...]


def _gaps(languages: frozenset[str]) -> list[WarningsGap]:
    offered = set(configured_languages())
    return [
        WarningsGap(
            country=country,
            languages=needed,
            offered=tuple(code for code in needed if code in offered),
        )
        for country, needed in engine.warnings_language_gaps(
            languages, country_warning_languages()
        ).items()
    ]


def warnings_language_gaps(product: Product) -> list[WarningsGap]:
    """The countries `product` cannot be sold into for lack of warnings in their language."""
    return _gaps(warning_languages(product))


def vendor_warnings_language_gaps(vendor: Vendor) -> list[tuple[Product, list[WarningsGap]]]:
    """Per product of `vendor` with warnings, the countries it is not sold into (Manager shop
    space, CORE.17): only products with at least one gap."""
    by_product: dict[int, set[str]] = {}
    for product_id, language, warnings in GpsrSafetyText.objects.filter(
        product__vendor=vendor
    ).values_list("product_id", "language", "warnings"):
        if warnings.strip():
            by_product.setdefault(product_id, set()).add(language)
    products = Product.objects.filter(pk__in=by_product).order_by("sku")
    rows = []
    for product in products:
        gaps = _gaps(frozenset(by_product[product.pk]))
        if gaps:
            rows.append((product, gaps))
    return rows


# --- Nightly consistency check: no published product without complete GPSR data


PUBLISHED_INCOMPLETE_EMAIL_TEMPLATE: Final = "compliance.gpsr_published_incomplete"
MAX_PRODUCTS_IN_EMAIL: Final = 200


def published_products_failing_gpsr() -> list[tuple[Product, tuple[str, ...]]]:
    """Every published product whose GPSR data is incomplete, with the missing codes. The
    publication gate and the write guards keep this empty; products published another way
    (an import that bypassed `save_product`, a raw write) show up here."""
    products = list(
        Product.objects.filter(status=ProductStatus.PUBLISHED)
        .select_related("vendor")
        .order_by("vendor_id", "sku")
    )
    infos = {info.product_id: info for info in GpsrInfo.objects.filter(product__in=products)}
    defaults = {
        row.vendor_id: _parties(row)
        for row in VendorGpsrDefaults.objects.filter(
            vendor_id__in={product.vendor_id for product in products}
        )
    }
    rows = []
    for product in products:
        missing = engine.gpsr_missing(
            gpsr_facts(product, infos.get(product.pk), defaults.get(product.vendor_id))
        )
        if missing:
            rows.append((product, missing))
    return rows


def published_incomplete_email_context(
    rows: list[tuple[Product, tuple[str, ...]]],
) -> dict[str, Any]:
    return {
        "count": len(rows),
        "products": [
            {
                "sku": product.sku,
                "vendor_name": product.vendor.display_name,
                "missing": ", ".join(missing),
            }
            for product, missing in rows[:MAX_PRODUCTS_IN_EMAIL]
        ],
        "more": max(0, len(rows) - MAX_PRODUCTS_IN_EMAIL),
    }


def flag_published_products_failing_gpsr(
    *, now: dt.datetime | None = None, notify: bool = True
) -> list[tuple[Product, tuple[str, ...]]]:
    """List the published products failing the GPSR check and, with `notify`, alert staff: an
    error in the log per product (monitoring alerts on it) and one email a day to the staff
    alert address. No data changes: nothing is unpublished automatically, staff decide."""
    rows = published_products_failing_gpsr()
    if not notify or not rows:
        return rows
    moment = now or timezone.now()
    for product, missing in rows:
        logger.error(
            "Published product %s (vendor %s) fails the GPSR check: missing %s",
            product.sku,
            product.vendor.public_id,
            ", ".join(missing),
        )
    recipient = staff_alert_address(moment)
    if not recipient:
        logger.warning(
            "%d published product(s) fail the GPSR check and no compliance or support email "
            "address is configured on the platform operator: no email sent",
            len(rows),
        )
        return rows
    enqueue_email(
        recipient=recipient,
        template_key=PUBLISHED_INCOMPLETE_EMAIL_TEMPLATE,
        language=settings.LANGUAGE_CODE,
        context=published_incomplete_email_context(rows),
        idempotency_key=f"compliance:gpsr_published_incomplete:{_business_date(moment).isoformat()}",
    )
    return rows


# --- DSA points of contact, platform terms and ranking page (CMP.5 part 1)


@dataclass(frozen=True)
class ContactPoints:
    """What the public contact page shows (DSA articles 11 and 12), from the platform operator."""

    legal_name: str
    authority_email: str
    authority_languages: tuple[str, ...]
    user_email: str
    user_url: str
    user_languages: tuple[str, ...]


def contact_points(at: dt.datetime | None = None) -> ContactPoints:
    """The operator's points of contact valid at `at` (default now); `NoPlatformOperator` when
    there is none. The data is staff configuration (`configure_platform_operator`), audited."""
    operator = current_operator(at)
    return ContactPoints(
        legal_name=operator.legal_name,
        authority_email=operator.authority_contact_email,
        authority_languages=tuple(operator.authority_contact_languages),
        user_email=operator.support_email,
        user_url=operator.user_contact_url,
        user_languages=tuple(operator.user_contact_languages),
    )


def language_name(code: str) -> str:
    """A language's name in its own language; the code itself for one Django does not know."""
    try:
        return str(get_language_info(code)["name_local"]).capitalize()
    except KeyError:
        return code


def golive_messages(languages: Sequence[str] | None = None) -> list[str]:
    """`dsa_p2b_readiness` as the messages `golive_readiness` lists (registered in `ready()`)."""
    return [problem.message for problem in dsa_p2b_readiness(languages)]


def dsa_p2b_readiness(languages: Iterable[str] | None = None) -> list[engine.DsaProblem]:
    """What stops go-live on the DSA and P2B duties of part 1: the operator's contact data,
    and per language one published platform terms page and one ranking page, each carrying its
    required sections (a section tag with a heading and a text). No EN fallback: each language
    stands on its own, like the customer legal pages (Q-42). Part 1 does not check the users'
    contact languages or a section's heading. The page data comes from `apps.cms.services`:
    `compliance` sits above `cms` in spec 01 §1.3 (cms --> events --> compliance), so this
    dependency follows the graph."""
    try:
        operator = current_operator()
    except NoPlatformOperator:
        return [engine.DsaProblem("operator_missing")]
    problems = engine.contact_problems(
        country=str(operator.country),
        authority_email=operator.authority_contact_email,
        authority_languages=operator.authority_contact_languages,
        support_email=operator.support_email,
    )
    sections = legal_section_tags(engine.REQUIRED_SECTIONS)
    for language in languages or configured_languages():
        for kind in engine.REQUIRED_SECTIONS:
            if (kind, language) not in sections:
                problems.append(engine.page_problem(kind, language))
            else:
                problems.extend(engine.section_problems(kind, language, sections[kind, language]))
    return problems


# --- Notice and action (DSA art. 16, CMP.5 part 2)

NOTICE_MODEL: Final = "compliance.notice"
NOTICE_RECEIVED: Final = "compliance.notice.received"
NOTICE_REVIEW_STARTED: Final = "compliance.notice.review_started"
NOTICE_DECIDED: Final = "compliance.notice.decided"
NOTICE_RECEIPT_TEMPLATE: Final = "compliance.notice_received"
NOTICE_DECISION_TEMPLATE: Final = "compliance.notice_decision"
#: Anonymous submissions per client address in each window (the SEC.13 rule: captcha + limit).
NOTICE_RATE_LIMIT: Final = 5
NOTICE_RATE_WINDOW: Final = dt.timedelta(hours=1)
NOTICE_VIEWED: Final = "compliance.notice.viewed"
#: Receipt emails per address per day: the form must not work as a mail relay.
NOTICE_RECEIPTS_PER_ADDRESS: Final = 3
NOTICE_PERMISSION: Final = "review_notices"
AUTHORITIES_PERMISSION: Final = "notify_authorities"


class NoticeError(ValueError):
    """A notice or a decision that breaks the rules; `codes` names the fields at fault."""

    def __init__(self, *codes: str) -> None:
        super().__init__(", ".join(codes))
        self.codes = codes


class NoticeChangeSet(ChangeSet):
    """The change report of a notice mutation, with the notice it concerns."""

    notice: Notice | None = None


def anonymous_context(ip: str | None) -> AuditContext:
    """The actor of a public notice: nobody signed in, only the client address."""
    return AuditContext(actor_label="anonymous", source=AuditLog.Source.SYSTEM, ip=ip)


def public_notice_context(ip: str | None, category: str) -> AuditContext:
    """No address is kept for the anonymous category (art. 16(2)(c)); only a hashed counter."""
    return anonymous_context(None if anonymous_category(category) else ip)


def _location(url: str) -> str:
    """Scheme, host and path only: a query or fragment may carry personal data."""
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))


def notice_snapshot(notice: Notice) -> dict[str, Any]:
    """What the audit log shows of a notice: ids, the target and the status, never the
    notifier's name, email or words (personal data stays in the encrypted columns)."""
    return {
        "target_kind": notice.target_kind,
        "url": _location(notice.url),
        "category": notice.category,
        "status": notice.status,
        "has_notifier": bool(notice.notifier_email),
        "decided": notice.decided_at is not None,
    }


def anonymous_category(category: str) -> bool:
    return category == engine.NOTICE_ANONYMOUS_CATEGORY


def notice_retry_after(ip: str | None) -> dt.timedelta:
    """Count one public submission from `ip`; zero when allowed, else the time to wait."""
    return consume_rate_limit(
        f"notice:ip:{keyed_hash(ip or 'unknown', purpose='notice-ip')}",
        limit=NOTICE_RATE_LIMIT,
        window=NOTICE_RATE_WINDOW,
    )


def captcha_retry_after(ip: str | None) -> dt.timedelta:
    """Count one refused captcha from `ip` (a larger, separate budget than the reports)."""
    return consume_rate_limit(
        f"notice:captcha:{keyed_hash(ip or 'unknown', purpose='notice-ip')}",
        limit=NOTICE_RATE_LIMIT * 4,
        window=NOTICE_RATE_WINDOW,
    )


def record_notice_view(public_id: Any, *, ctx: AuditContext) -> None:
    """Audit that staff opened a notice, which shows the notifier's name and email."""
    record(
        ctx,
        NOTICE_VIEWED,
        NOTICE_MODEL,
        str(public_id),
        None,
        {"reason": "notice review shows the notifier's details"},
    )


def _has_permission(user: Any, codename: str) -> bool:
    if not (getattr(user, "is_active", False) and getattr(user, "pk", None) is not None):
        return False
    return Permission.objects.filter(
        Q(user=user) | Q(group__user=user),
        content_type__app_label=Notice._meta.app_label,
        codename=codename,
    ).exists()


def can_notify_authorities(user: Any) -> bool:
    """An active user granted `compliance.notify_authorities` (the art. 18 record)."""
    return _has_permission(user, AUTHORITIES_PERMISSION)


def can_review_notices(user: Any) -> bool:
    """An active user granted `compliance.review_notices`, directly or through a group.

    Read from the permission tables, not `has_perm`: a superuser holds no platform role by
    being a superuser (spec 02 CORE.18), as with `core.services.is_platform_owner`.
    """
    if not (getattr(user, "is_active", False) and getattr(user, "pk", None) is not None):
        return False
    return Permission.objects.filter(
        Q(user=user) | Q(group__user=user),
        content_type__app_label=Notice._meta.app_label,
        codename=NOTICE_PERMISSION,
    ).exists()


def _notice_email(notice: Notice, template_key: str, key: str, **extra: Any) -> None:
    """Queue an email to the notifier, in their language; none for an anonymous report."""
    if not notice.notifier_email:
        return
    enqueue_email(
        recipient=notice.notifier_email,
        template_key=template_key,
        language=notice.notifier_language or settings.LANGUAGE_CODE,
        context={"reference": str(notice.public_id), "url": notice.url, **extra},
        idempotency_key=f"compliance:notice:{notice.public_id}:{key}",
    )


def submit_notice(
    *,
    target_kind: str,
    url: str,
    category: str,
    explanation: str,
    notifier_name: str,
    notifier_email: str,
    good_faith: bool,
    language: str,
    ctx: AuditContext,
    dry_run: bool = False,
) -> NoticeChangeSet:
    """Record a notice and confirm its receipt to the notifier (art. 16(4)).

    Raises `NoticeError` when article 16(2) is not met, also on dry-run. The audit entry and the
    receipt email are written in one transaction with the notice.
    """
    problems = [
        p.code
        for p in engine.notice_problems(
            explanation=explanation,
            url=url,
            category=category,
            notifier_name=notifier_name,
            notifier_email=notifier_email,
            good_faith=good_faith,
        )
    ]
    if notifier_email.strip() and not anonymous_category(category):
        try:
            validate_email(notifier_email.strip())
        except ValidationError:
            problems.append("notifier_email")
    if target_kind not in Notice.TargetKind.values:
        problems.append("target_kind")
    if category not in Notice.Category.values:
        problems.append("category")
    if problems:
        raise NoticeError(*problems)
    anonymous = category == engine.NOTICE_ANONYMOUS_CATEGORY
    notice = Notice(
        target_kind=target_kind,
        url=url.strip(),
        category=category,
        explanation=explanation.strip(),
        notifier_name="" if anonymous else notifier_name.strip(),
        notifier_email="" if anonymous else notifier_email.strip(),
        notifier_language=language if language in configured_languages() else "",
        good_faith=good_faith,
    )
    changes = NoticeChangeSet()
    changes.notice = notice
    changes.create(NOTICE_MODEL, str(notice.public_id), notice_snapshot(notice))
    if dry_run:
        return changes
    with transaction.atomic():
        notice.save()
        audit_changes(changes, ctx=ctx, action=NOTICE_RECEIVED)
        mailbox = keyed_hash(normalise_email(notice.notifier_email), purpose="notice-email")
        if notice.notifier_email and not consume_rate_limit(
            f"notice:email:{mailbox}",
            limit=NOTICE_RECEIPTS_PER_ADDRESS,
            window=dt.timedelta(days=1),
        ):
            _notice_email(notice, NOTICE_RECEIPT_TEMPLATE, "received")
    return changes


def _transition(
    public_id: Any,
    new_status: str,
    *,
    action: str,
    ctx: AuditContext,
    dry_run: bool,
    reason: str = "",
) -> NoticeChangeSet:
    changes = NoticeChangeSet()
    with transaction.atomic():
        try:
            notice = Notice.objects.select_for_update().get(public_id=public_id)
        except Notice.DoesNotExist:
            raise NoticeError("notice") from None
        if not engine.notice_transition_allowed(notice.status, new_status):
            raise NoticeError("status")
        before = notice_snapshot(notice)
        notice.status = new_status
        if new_status in engine.NOTICE_OUTCOMES:
            notice.decision_reason = reason.strip()
            notice.decided_at = timezone.now()
        changes.notice = notice
        changes.update(NOTICE_MODEL, str(notice.public_id), before, notice_snapshot(notice))
        if dry_run:
            return changes
        notice.save()
        audit_changes(changes, ctx=ctx, action=action)
        if new_status in engine.NOTICE_OUTCOMES:  # art. 16(5): tell the notifier the decision
            _notice_email(
                notice,
                NOTICE_DECISION_TEMPLATE,
                "decision",
                outcome=new_status,
                reason=notice.decision_reason,
            )
    return changes


def start_review(public_id: Any, *, ctx: AuditContext, dry_run: bool = False) -> NoticeChangeSet:
    """received -> under_review. Raises `NoticeError` for an unknown notice or a wrong status."""
    return _transition(
        public_id,
        Notice.Status.UNDER_REVIEW,
        action=NOTICE_REVIEW_STARTED,
        ctx=ctx,
        dry_run=dry_run,
    )


def decide_notice(
    public_id: Any, *, outcome: str, reason: str, ctx: AuditContext, dry_run: bool = False
) -> NoticeChangeSet:
    """under_review -> action_taken or no_action, with the reason, and tell the notifier.

    Raises `NoticeError` for a missing reason or unknown outcome, an unknown notice or a wrong
    status, also on dry-run. Acting on the content itself (hiding an event, unpublishing a
    product) is a separate step through that app's service (EVT.11, part 3).
    """
    problems = engine.decision_problems(outcome, reason)
    if problems:
        raise NoticeError(*problems)
    return _transition(
        public_id, outcome, action=NOTICE_DECIDED, ctx=ctx, dry_run=dry_run, reason=reason
    )


# --- Statement of reasons (DSA art. 17), acting on content, art. 18 (CMP.5 part 3)

STATEMENT_MODEL: Final = "compliance.statementofreasons"
STATEMENT_ISSUED: Final = "compliance.statement.issued"
STATEMENT_TEMPLATE: Final = "compliance.statement_of_reasons"
NOTICE_AUTHORITIES_NOTIFIED: Final = "compliance.notice.authorities_notified"
#: The tagged sections of the platform terms that give the redress wording (DSA art. 20, 21).
REDRESS_SECTIONS: Final = ("complaint_handling", "redress")


class StatementChangeSet(ChangeSet):
    """The change report of an action on content, with the statement it produces."""

    statement: StatementOfReasons | None = None


def statement_snapshot(statement: StatementOfReasons) -> dict[str, Any]:
    """Ids and kinds only: the facts and the redress text are the vendor's record, not the log's."""
    return {
        "vendor": str(statement.vendor.public_id),
        "notice": str(statement.notice.public_id) if statement.notice else None,
        "target_kind": statement.target_kind,
        "target_ref": str(statement.target_ref),
        "restriction": statement.restriction,
        "ground_kind": statement.ground_kind,
        "automated_detection": statement.automated_detection,
        "automated_decision": statement.automated_decision,
    }


def redress_text(language: str) -> str:
    """The editor's wording on complaints and out-of-court redress, from the live terms page in
    `language` (English when that language has none). Empty when the page has no such text."""
    for code in dict.fromkeys((language, "en")):
        texts = legal_section_texts("platform_terms", code, REDRESS_SECTIONS)
        if texts:
            return "\n\n".join(texts[tag] for tag in REDRESS_SECTIONS if tag in texts)
    return ""


def _target(staff: Any, target_kind: str, target_ref: str) -> tuple[Any, Vendor]:
    """The product, event or vendor to restrict and the vendor that owns it."""
    try:
        ref = uuid.UUID(str(target_ref))
    except ValueError:
        raise NoticeError("target") from None
    found: Any = None
    if target_kind == "product":
        found = Product.objects.for_actor(staff).select_related("vendor").filter(public_id=ref)
    elif target_kind == "event":
        found = EventPage.objects.for_actor(staff).select_related("vendor").filter(public_id=ref)
    elif target_kind == "vendor":
        found = Vendor.objects.filter(public_id=ref)
    else:
        raise NoticeError("target_kind")
    target = found.first()
    if target is None:
        raise NoticeError("target")
    vendor = target if target_kind == "vendor" else target.vendor
    if vendor is None:  # a platform event has no vendor to tell
        raise NoticeError("target")
    return target, vendor


def _apply_restriction(
    staff: Any,
    target_kind: str,
    target: Any,
    facts: str,
    notice: Notice | None,
    *,
    ctx: AuditContext,
    dry_run: bool,
) -> list[Any]:
    """Act through the owning app's service: hide the event (EVT.11), unpublish the product
    (back to draft), suspend the vendor. Returns the changes those services report."""
    try:
        if target_kind == "event":
            ref = str(notice.public_id) if notice else ""
            return list(
                hide_event(
                    staff,
                    target,
                    facts,
                    dsa_notice_ref=ref,
                    statement_follows=True,
                    ctx=ctx,
                    dry_run=dry_run,
                ).changes
            )
        if target_kind == "product":
            if target.status == ProductStatus.DRAFT:
                raise NoticeError("target")
            target.status = ProductStatus.DRAFT
            return list(save_product(target, ctx=ctx, dry_run=dry_run).changes)
        return list(change_vendor_status(target, _SUSPENDED, ctx=ctx, dry_run=dry_run).changes)
    except (InvalidTransition, ValidationError):
        raise NoticeError("target") from None


def issue_statement(
    staff: Any,
    *,
    target_kind: str,
    target_ref: str,
    scope: str,
    facts: str,
    ground_kind: str,
    ground: str,
    transparency_explanation: str,
    valid_until: dt.date | None = None,
    automated_detection: bool = False,
    automated_decision: bool = False,
    notice_id: Any = None,
    ctx: AuditContext,
    dry_run: bool = False,
) -> StatementChangeSet:
    """Restrict a product, event or storefront and send the vendor its statement of reasons.

    `notice_id` links a notice decided as `action_taken`; without it the restriction is on
    platform staff's own initiative. The content is acted on through the owning app's service,
    the statement is stored (immutable from then on) with a snapshot of the CMS redress wording,
    queued by email to the vendor, and a pending transparency-database record is built (nothing
    is sent). All in one transaction. Raises `PermissionDenied` for a non-staff actor and
    `NoticeError` for a missing part, an unknown target or a notice not decided as action taken,
    also on dry-run.
    """
    if not (is_platform_staff(staff) and can_review_notices(staff)):
        raise PermissionDenied("restricting content needs platform staff with review_notices")
    restriction = (
        engine.RESTRICTION_SUSPEND if target_kind == "vendor" else engine.RESTRICTION_REMOVE
    )
    problems = engine.statement_problems(
        restriction=restriction,
        scope=scope,
        facts=facts,
        ground_kind=ground_kind,
        ground=ground,
        transparency_explanation=transparency_explanation,
    )
    if problems:
        raise NoticeError(*problems)
    changes = StatementChangeSet()
    with transaction.atomic():
        notice: Notice | None = None
        if notice_id is not None:
            try:
                notice = Notice.objects.select_for_update().get(public_id=notice_id)
            except Notice.DoesNotExist:
                raise NoticeError("notice") from None
            if notice.status != Notice.Status.ACTION_TAKEN or notice.target_kind != target_kind:
                raise NoticeError("notice")
        target, vendor = _target(staff, target_kind, target_ref)
        changes.changes.extend(
            _apply_restriction(
                staff, target_kind, target, facts.strip(), notice, ctx=ctx, dry_run=dry_run
            )
        )
        language = settings.LANGUAGE_CODE
        redress = redress_text(language)
        if not redress:  # art. 17(3)(f): no statement without the redress information
            raise NoticeError("redress_text")
        now = timezone.now()
        statement = StatementOfReasons(
            vendor=vendor,
            notice=notice,
            target_kind=target_kind,
            target_ref=target.public_id,
            restriction=restriction,
            scope=scope.strip(),
            valid_until=valid_until,
            facts=facts.strip(),
            ground_kind=ground_kind,
            ground=ground.strip(),
            transparency_explanation=engine.scrub_public_text(transparency_explanation),
            automated_detection=automated_detection,
            automated_decision=automated_decision,
            redress_text=redress,
            language=language,
            sent_at=now,
        )
        changes.statement = statement
        changes.create(STATEMENT_MODEL, str(statement.public_id), statement_snapshot(statement))
        if dry_run:
            return changes
        statement.save()
        TransparencySubmission.objects.create(
            statement=statement,
            payload=engine.transparency_payload(
                restriction=restriction,
                ground_kind=ground_kind,
                target_kind=target_kind,
                explanation=statement.transparency_explanation,
                based_on_notice=notice is not None,
                automated_detection=automated_detection,
                automated_decision=automated_decision,
                applied_on=_business_date(now),
                valid_until=valid_until,
                reference=str(statement.public_id),
            ),
        )
        if target_kind == "product":
            ProductRestriction.objects.create(product=target, statement=statement)
        record(
            ctx,
            STATEMENT_ISSUED,
            STATEMENT_MODEL,
            str(statement.public_id),
            None,
            statement_snapshot(statement),
        )
        enqueue_email(
            recipient=vendor.contact_email,
            template_key=STATEMENT_TEMPLATE,
            language=language,
            context={
                "reference": str(statement.public_id),
                "restriction": restriction,
                "notice_reference": str(notice.public_id) if notice else "",
                "scope": statement.scope,
                "valid_until": statement.valid_until.isoformat() if statement.valid_until else "",
                "facts": statement.facts,
                "ground_kind": ground_kind,
                "ground": statement.ground,
                "based_on_notice": notice is not None,
                "automated_detection": automated_detection,
                "automated_decision": automated_decision,
                "redress_text": statement.redress_text,
            },
            idempotency_key=f"compliance:statement:{statement.public_id}",
        )
    return changes


def notify_authorities(
    actor: Any,
    public_id: Any,
    *,
    authority: str,
    note: str,
    ctx: AuditContext,
    dry_run: bool = False,
) -> NoticeChangeSet:
    """Article 18: record that staff told `authority` of a suspected threat to life or safety.

    Staff make the report themselves; nothing is sent from here. The time is now, once per
    notice. The audit entry keeps the authority and the time, never the note. Raises
    `NoticeError` for an unknown notice, a missing authority or a second notification, and
    `PermissionDenied` unless `actor` holds `compliance.notify_authorities`.
    """
    if not can_notify_authorities(actor):
        raise PermissionDenied("the art. 18 record needs compliance.notify_authorities")
    if not authority.strip():
        raise NoticeError("authority")
    changes = NoticeChangeSet()
    with transaction.atomic():
        try:
            notice = Notice.objects.select_for_update().get(public_id=public_id)
        except Notice.DoesNotExist:
            raise NoticeError("notice") from None
        if notice.authorities_notified_at is not None:
            raise NoticeError("authorities_notified")
        before = notice_snapshot(notice)
        notice.authorities_notified_at = timezone.now()
        notice.authorities_notified_to = authority.strip()
        notice.authorities_note = note.strip()
        changes.notice = notice
        after = notice_snapshot(notice) | {
            "authorities_notified_to": notice.authorities_notified_to,
            "authorities_notified_at": notice.authorities_notified_at.isoformat(),
        }
        changes.update(NOTICE_MODEL, str(notice.public_id), before, after)
        if dry_run:
            return changes
        notice.save(
            update_fields=[
                "authorities_notified_at",
                "authorities_notified_to",
                "authorities_note",
                "updated_at",
            ]
        )
        audit_changes(changes, ctx=ctx, action=NOTICE_AUTHORITIES_NOTIFIED)
    return changes


RESTRICTION_LIFTED: Final = "compliance.restriction.lifted"
RESTRICTION_MODEL: Final = "compliance.productrestriction"


def restriction_blocking_messages(product: Product) -> tuple[str, ...]:
    """The publication check (CAT.10 hook): an active statement-of-reasons hold blocks it."""
    if (
        product.pk is not None
        and ProductRestriction.objects.filter(
            product_id=product.pk, lifted_at__isnull=True
        ).exists()
    ):
        return (
            str(
                _(
                    "This product is restricted by a statement of reasons; "
                    "only platform staff can lift the restriction."
                )
            ),
        )
    return ()


def lift_restriction(
    staff: Any, product_ref: Any, *, reason: str, ctx: AuditContext, dry_run: bool = False
) -> StatementChangeSet:
    """Lift the hold on a product (an appeal under art. 20 succeeded). The vendor can then
    publish it again through the normal checks. Needs `review_notices`; a reason is required.
    Raises `NoticeError` when the product has no active restriction."""
    if not (is_platform_staff(staff) and can_review_notices(staff)):
        raise PermissionDenied("lifting a restriction needs platform staff with review_notices")
    if not str(reason).strip():
        raise NoticeError("reason")
    changes = StatementChangeSet()
    with transaction.atomic():
        row = (
            ProductRestriction.objects.select_for_update(of=("self",))
            .filter(product__public_id=product_ref, lifted_at__isnull=True)
            .first()
        )
        if row is None:
            raise NoticeError("restriction")
        changes.update(
            RESTRICTION_MODEL,
            str(row.public_id),
            {"product": str(product_ref), "active": True},
            {"product": str(product_ref), "active": False},
        )
        if dry_run:
            return changes
        row.lifted_at = timezone.now()
        row.lift_reason = str(reason).strip()
        row.save(update_fields=["lifted_at", "lift_reason", "updated_at"])
        audit_changes(changes, ctx=ctx, action=RESTRICTION_LIFTED)
    return changes


# --- Termination of the whole service after 30 days' notice (P2B art. 4, CMP.5 part 4)

TERMINATION_MODEL: Final = "compliance.terminationnotice"
TERMINATION_ISSUED: Final = "compliance.termination.issued"
TERMINATION_WITHDRAWN: Final = "compliance.termination.withdrawn"
TERMINATION_APPLIED: Final = "compliance.termination.applied"
TERMINATION_FREEZE_REVIEWED: Final = "compliance.termination.freeze_reviewed"
#: The public (transparency database) text when staff write none: no vendor identity in it.
TERMINATION_PUBLIC_TEXT: Final = "The seller account was terminated under the platform terms."
TERMINATION_TEMPLATE: Final = "compliance.termination_notice"
TERMINATION_WITHDRAWN_TEMPLATE: Final = "compliance.termination_withdrawn"
VENDOR_DATA_DOWNLOADED: Final = "compliance.vendor_data.downloaded"
#: A vendor in one of these statuses has a service that can be given notice of.
TERMINABLE_STATUSES: Final = (Vendor.Status.ACTIVE, Vendor.Status.SUSPENDED)


class TerminationChangeSet(ChangeSet):
    """The change report of a termination mutation, with the notice it concerns."""

    notice: TerminationNotice | None = None


def termination_snapshot(notice: TerminationNotice) -> dict[str, Any]:
    """Ids, status and dates only: the facts and the ground stay in the model."""
    return {
        "vendor": str(notice.vendor.public_id),
        "status": notice.status,
        "exception": notice.exception,
        "notice_days": notice.notice_days,
        "issued_at": notice.issued_at.isoformat(),
        "effective_at": notice.effective_at.isoformat(),
    }


def vendor_language(vendor: Vendor) -> str:
    """The language the vendor reads: its first owner's, English when there is none or the
    language is not configured."""
    owner = (
        VendorMember.objects.filter(vendor=vendor, role=VendorMember.Role.OWNER)
        .select_related("user")
        .order_by("id")
        .first()
    )
    return email_language(owner.user.preferred_language if owner else settings.LANGUAGE_CODE)


def pending_termination(vendor: Vendor) -> TerminationNotice | None:
    """The notice the vendor is working under, or None."""
    return TerminationNotice.objects.filter(
        vendor=vendor, status=TerminationNotice.Status.PENDING
    ).first()


def can_read_terminations(user: Any) -> bool:
    """Who sees the notices of termination: staff with `review_notices` (catalog reads, CORE.18)."""
    return bool(is_platform_staff(user) and can_review_notices(user))


def can_write_terminations(user: Any) -> bool:
    """Who gives or withdraws a notice: the platform owner (matrix row `platform.terminations`: E)
    who also holds `review_notices`."""
    return bool(can_read_terminations(user) and is_platform_owner(user))


def _may_terminate(staff: Any) -> bool:
    return can_write_terminations(staff)


def issue_termination_notice(
    staff: Any,
    vendor_ref: Any,
    *,
    facts: str,
    ground: str,
    exception: str = "",
    effective_at: dt.datetime | None = None,
    transparency_explanation: str = "",
    now: dt.datetime | None = None,
    ctx: AuditContext,
    dry_run: bool = False,
) -> TerminationChangeSet:
    """Give a vendor notice that its whole service ends, and send it the notice.

    The notice is also the statement of reasons (`facts`, `ground`). The effective time is at
    least `settings.TERMINATION_NOTICE_DAYS` (never below 30) after `now`; without `effective_at`
    it is exactly that. An `exception` from `engine.TERMINATION_EXCEPTIONS` allows an earlier
    time (and, without `effective_at`, immediate effect). The vendor stays in its status: only
    `apply_due_terminations` closes it. The notice is queued by email in the vendor's language
    (English fallback). The statement of reasons (DSA art. 17) and its pending transparency record
    are stored with the notice (`transparency_explanation` is the public text, a generic one when
    empty); the notice email is the statement the vendor receives.
    Raises `PermissionDenied` unless `staff` is the platform owner with
    `review_notices`, and `NoticeError` for a rule broken (codes: `facts`, `ground`, `exception`,
    `effective_at`), an unknown or out-of-service vendor (`vendor`) or a vendor that already has
    a pending notice (`pending`), also on dry-run.
    """
    if not _may_terminate(staff):
        raise PermissionDenied("a notice of termination needs platform staff with review_notices")
    now = now or timezone.now()
    exception = exception.strip()
    days = engine.notice_days(getattr(settings, "TERMINATION_NOTICE_DAYS", None))
    if effective_at is None:
        effective_at = (
            now
            if exception in engine.TERMINATION_EXCEPTIONS
            else (engine.default_effective_at(now, days))
        )
    problems = engine.termination_problems(
        facts=facts,
        ground=ground,
        exception=exception,
        issued_at=now,
        effective_at=effective_at,
        days=days,
    )
    if problems:
        raise NoticeError(*problems)
    changes = TerminationChangeSet()
    with transaction.atomic():
        try:
            ref = uuid.UUID(str(vendor_ref))
        except ValueError:
            raise NoticeError("vendor") from None
        vendor = (
            Vendor.objects.select_for_update()
            .filter(public_id=ref, status__in=TERMINABLE_STATUSES)
            .first()
        )
        if vendor is None:
            raise NoticeError("vendor")
        if pending_termination(vendor) is not None:
            raise NoticeError("pending")
        language = vendor_language(vendor)
        notice = TerminationNotice(
            vendor=vendor,
            exception=exception,
            facts=facts.strip(),
            ground=ground.strip(),
            notice_days=max(0, (effective_at - now).days),
            issued_at=now,
            effective_at=effective_at,
            language=language,
        )
        changes.notice = notice
        public_text = engine.scrub_public_text(
            transparency_explanation.strip() or TERMINATION_PUBLIC_TEXT
        )
        ground_kind = (
            engine.GROUND_ILLEGAL if exception == "illegal_content" else engine.GROUND_TERMS
        )
        statement = StatementOfReasons(
            vendor=vendor,
            target_kind=StatementOfReasons.TargetKind.VENDOR,
            target_ref=vendor.public_id,
            restriction=engine.RESTRICTION_TERMINATE,
            scope=f"The whole service ends on {effective_at.date().isoformat()}",
            facts=notice.facts,
            ground_kind=ground_kind,
            ground=notice.ground,
            transparency_explanation=public_text,
            redress_text=redress_text(language),
            language=language,
            sent_at=now,
        )
        changes.create(TERMINATION_MODEL, str(notice.public_id), termination_snapshot(notice))
        changes.create(STATEMENT_MODEL, str(statement.public_id), statement_snapshot(statement))
        if dry_run:
            return changes
        statement.save()
        notice.statement = statement
        notice.save()
        TransparencySubmission.objects.create(
            statement=statement,
            payload=engine.transparency_payload(
                restriction=engine.RESTRICTION_TERMINATE,
                ground_kind=ground_kind,
                target_kind="vendor",
                explanation=public_text,
                based_on_notice=False,
                automated_detection=False,
                automated_decision=False,
                applied_on=_business_date(effective_at),
                valid_until=None,
                reference=str(statement.public_id),
            ),
        )
        for change in changes.changes:
            action = TERMINATION_ISSUED if change.model == TERMINATION_MODEL else STATEMENT_ISSUED
            record(ctx, action, change.model, change.key, change.before, change.after)
        enqueue_email(
            recipient=vendor.contact_email,
            template_key=TERMINATION_TEMPLATE,
            language=language,
            context={
                "reference": str(notice.public_id),
                "vendor_name": vendor.display_name,
                "facts": notice.facts,
                "ground": notice.ground,
                "exception": notice.exception,
                "issued_at": notice.issued_at.isoformat(),
                "effective_at": notice.effective_at.isoformat(),
                "notice_days": notice.notice_days,
                "redress_text": redress_text(language),
            },
            idempotency_key=f"compliance:termination:{notice.public_id}",
        )
    return changes


def withdraw_termination_notice(
    staff: Any,
    public_id: Any,
    *,
    reason: str,
    now: dt.datetime | None = None,
    ctx: AuditContext,
    dry_run: bool = False,
) -> TerminationChangeSet:
    """Withdraw a pending notice: the vendor keeps its service and is told. A reason is required.
    Raises `PermissionDenied` unless `staff` is the platform owner with `review_notices`, and
    `NoticeError` (`reason`, `notice`, `status`, `due`) for a missing reason, an unknown notice,
    one no longer pending or one whose effective time has come."""
    if not _may_terminate(staff):
        raise PermissionDenied("withdrawing a notice needs platform staff with review_notices")
    if not str(reason).strip():
        raise NoticeError("reason")
    now = now or timezone.now()
    changes = TerminationChangeSet()
    with transaction.atomic():
        try:
            notice = (
                TerminationNotice.objects.select_for_update(of=("self",))
                .select_related("vendor")
                .get(public_id=public_id)
            )
        except (TerminationNotice.DoesNotExist, ValidationError, ValueError):
            raise NoticeError("notice") from None
        if notice.status != TerminationNotice.Status.PENDING:
            raise NoticeError("status")
        if engine.termination_due(notice.effective_at, now=now):
            raise NoticeError("due")  # the notice ran out: the hourly job closes the vendor
        before = termination_snapshot(notice)
        notice.status = TerminationNotice.Status.WITHDRAWN
        notice.withdrawn_at = now
        notice.withdraw_reason = str(reason).strip()
        changes.notice = notice
        changes.update(
            TERMINATION_MODEL, str(notice.public_id), before, termination_snapshot(notice)
        )
        if dry_run:
            return changes
        notice.save(update_fields=["status", "withdrawn_at", "withdraw_reason", "updated_at"])
        audit_changes(changes, ctx=ctx, action=TERMINATION_WITHDRAWN)
        _void_transparency(notice, now=now, ctx=ctx)
        enqueue_email(
            recipient=notice.vendor.contact_email,
            template_key=TERMINATION_WITHDRAWN_TEMPLATE,
            language=vendor_language(notice.vendor),
            context={
                "reference": str(notice.public_id),
                "vendor_name": notice.vendor.display_name,
                "reason": notice.withdraw_reason,
            },
            idempotency_key=f"compliance:termination-withdrawn:{notice.public_id}",
        )
    return changes


TRANSPARENCY_VOIDED: Final = "compliance.transparency_voided"


def transparency_to_submit() -> "QuerySet[TransparencySubmission]":
    """The records a submitter may send to the transparency database: pending ones only, never
    a voided one (a withdrawn decision must not be published)."""
    return TransparencySubmission.objects.filter(
        status=TransparencySubmission.Status.PENDING
    ).select_related("statement__vendor")


def _void_transparency(notice: TerminationNotice, *, now: dt.datetime, ctx: AuditContext) -> None:
    """Void the pending record of a withdrawn notice. The statement of reasons is immutable (the
    vendor received it), so it stays; the audit entry says it was withdrawn."""
    if notice.statement_id is None:
        return
    row = (
        TransparencySubmission.objects.select_for_update()
        .filter(statement_id=notice.statement_id, status=TransparencySubmission.Status.PENDING)
        .first()
    )
    if row is None:
        return
    row.status = TransparencySubmission.Status.VOIDED
    row.voided_at = now
    row.void_reason = notice.withdraw_reason
    row.save(update_fields=["status", "voided_at", "void_reason", "updated_at"])
    record(
        ctx,
        TRANSPARENCY_VOIDED,
        "compliance.transparencysubmission",
        str(row.public_id),
        {"status": "pending"},
        {
            "status": "voided",
            "statement": str(notice.statement.public_id) if notice.statement else None,
            "statement_withdrawn": True,
        },
    )


def _apply_termination(notice_id: int, now: dt.datetime, ctx: AuditContext) -> list[Any]:
    """Close the vendor of one due notice and mark it applied; [] when it is no longer due."""
    with transaction.atomic():
        notice = (
            TerminationNotice.objects.select_for_update(of=("self",))
            .select_related("vendor")
            .get(pk=notice_id)
        )
        if notice.status != TerminationNotice.Status.PENDING or not engine.termination_due(
            notice.effective_at, now=now
        ):
            return []
        found: list[Any] = []
        if notice.vendor.status != Vendor.Status.CLOSED:
            found.extend(change_vendor_status(notice.vendor, _CLOSED, ctx=ctx).changes)
        own = ChangeSet()
        before = termination_snapshot(notice)
        notice.status = TerminationNotice.Status.APPLIED
        notice.applied_at = now
        # Owner decision Q2: the open orders and the payouts wait for staff review. Nothing
        # completes or pays by itself; `payouts_frozen` is what a payout run asks, and the order
        # service refuses to move a closed vendor's orders.
        notice.frozen_at = now
        notice.frozen_orders = VendorOrder.objects.filter(
            vendor=notice.vendor, state__in=OPEN_ORDER_STATES
        ).count()
        own.update(
            TERMINATION_MODEL,
            str(notice.public_id),
            before,
            termination_snapshot(notice) | {"frozen_orders": notice.frozen_orders},
        )
        notice.save(
            update_fields=["status", "applied_at", "frozen_at", "frozen_orders", "updated_at"]
        )
        audit_changes(own, ctx=ctx, action=TERMINATION_APPLIED)
        return [*found, *own.changes]


#: Vendor sub-order states that are still open (not completed, cancelled or refunded).
OPEN_ORDER_STATES: Final = ("pending", "accepted", "shipped", "delivered")


def payouts_frozen(vendor: Vendor) -> bool:
    """Whether the vendor's payouts wait for staff review after a termination (owner decision
    Q2). A payout run must skip a vendor for which this is true."""
    return TerminationNotice.objects.filter(
        vendor=vendor,
        status=TerminationNotice.Status.APPLIED,
        frozen_at__isnull=False,
        freeze_reviewed_at__isnull=True,
    ).exists()


def orders_frozen(vendor: Vendor) -> bool:
    """Whether the vendor's open orders must not move: it was closed by a termination notice and
    staff have not reviewed the freeze yet (`settings.ORDER_FREEZE_HOOKS`). A voluntary closure
    is not frozen."""
    return payouts_frozen(vendor)


def frozen_vendor_ids(vendors: Iterable[Vendor]) -> set[int]:
    """The ids of the given vendors for which `orders_frozen` holds, in one query (ORD.30)."""
    return set(
        TerminationNotice.objects.filter(
            vendor__in=list(vendors),
            status=TerminationNotice.Status.APPLIED,
            frozen_at__isnull=False,
            freeze_reviewed_at__isnull=True,
        ).values_list("vendor_id", flat=True)
    )


def review_termination_freeze(
    staff: Any,
    public_id: Any,
    *,
    note: str,
    now: dt.datetime | None = None,
    ctx: AuditContext,
    dry_run: bool = False,
) -> TerminationChangeSet:
    """Staff (the platform owner) record that the frozen orders and payouts of a terminated
    vendor were reviewed: `payouts_frozen` is false from then on. A note is required. Raises
    `PermissionDenied` and `NoticeError` (`note`, `notice`, `status`, `reviewed`)."""
    if not can_write_terminations(staff):
        raise PermissionDenied("reviewing the freeze needs the platform owner")
    if not str(note).strip():
        raise NoticeError("note")
    now = now or timezone.now()
    changes = TerminationChangeSet()
    with transaction.atomic():
        try:
            notice = (
                TerminationNotice.objects.select_for_update(of=("self",))
                .select_related("vendor")
                .get(public_id=public_id)
            )
        except (TerminationNotice.DoesNotExist, ValidationError, ValueError):
            raise NoticeError("notice") from None
        if notice.status != TerminationNotice.Status.APPLIED or notice.frozen_at is None:
            raise NoticeError("status")
        if notice.freeze_reviewed_at is not None:
            raise NoticeError("reviewed")
        before = termination_snapshot(notice) | {"freeze_reviewed": False}
        notice.freeze_reviewed_at = now
        notice.freeze_review_note = str(note).strip()
        changes.notice = notice
        changes.update(
            TERMINATION_MODEL,
            str(notice.public_id),
            before,
            termination_snapshot(notice) | {"freeze_reviewed": True},
        )
        if dry_run:
            return changes
        notice.save(update_fields=["freeze_reviewed_at", "freeze_review_note", "updated_at"])
        audit_changes(changes, ctx=ctx, action=TERMINATION_FREEZE_REVIEWED)
    return changes


def apply_due_terminations(
    *, now: dt.datetime | None = None, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Close every vendor whose notice has run out, through the vendor closure service.

    A notice is applied at its effective time and never before (the time is compared again under
    the row lock). A vendor that is already closed just has its notice marked applied. A notice
    whose closure the state machine refuses is logged and left pending, to be retried.
    """
    now = now or timezone.now()
    changes = ChangeSet()
    due = TerminationNotice.objects.filter(
        status=TerminationNotice.Status.PENDING, effective_at__lte=now
    ).order_by("effective_at", "id")
    for notice in due:
        if dry_run:
            changes.update(
                TERMINATION_MODEL,
                str(notice.public_id),
                {"status": notice.status},
                {"status": TerminationNotice.Status.APPLIED},
            )
            continue
        try:
            changes.changes.extend(_apply_termination(notice.pk, now, ctx))
        except InvalidTransition:
            logger.error("Termination %s could not close its vendor", notice.public_id)
    return changes


DATA_DOWNLOADS_PER_HOUR: Final = 5


def data_download_wait(vendor: Vendor) -> dt.timedelta:
    """Count one download of the vendor's data; zero when allowed, else the time to wait."""
    return consume_rate_limit(
        f"vendor-data:{vendor.public_id}",
        limit=DATA_DOWNLOADS_PER_HOUR,
        window=dt.timedelta(hours=1),
    )


def _data_chunks(vendor: Vendor, notice: TerminationNotice) -> Iterator[str]:
    """The JSON document piece by piece: sub-orders are read with a cursor, never all at once."""
    head = {
        "generated_at": timezone.now().isoformat(),
        "vendor": {
            "legal_name": vendor.legal_name,
            "display_name": vendor.display_name,
            "country": vendor.country,
            "contact_email": vendor.contact_email,
            "vat_number": vendor.vat_number,
            "status": vendor.status,
        },
        "termination_notice": {
            "reference": str(notice.public_id),
            "status": notice.status,
            "exception": notice.exception,
            "facts": notice.facts,
            "ground": notice.ground,
            "issued_at": notice.issued_at.isoformat(),
            "effective_at": notice.effective_at.isoformat(),
        },
    }
    opening = json.dumps(head, ensure_ascii=False)
    yield opening[:-1] + ', "products": ['
    products = Product.objects.filter(vendor=vendor).order_by("sku").iterator(chunk_size=500)
    for position, product in enumerate(products):
        row = {
            "sku": product.sku,
            "kind": product.kind,
            "status": product.status,
            "sales_mode": product.sales_mode,
            "price_net": None if product.price_net is None else str(product.price_net),
            "stock_qty": product.stock_qty,
        }
        yield (", " if position else "") + json.dumps(row, ensure_ascii=False)
    yield '], "orders": ['
    subs = (
        VendorOrder.objects.filter(vendor=vendor)
        .select_related("order")
        .order_by("created_at", "id")
        .iterator(chunk_size=500)
    )
    for position, sub in enumerate(subs):
        row = {
            "order": sub.order.number,
            "state": sub.state,
            "goods_net": str(sub.goods_net),
            "shipping_net": str(sub.shipping_net),
            "tax_total": str(sub.tax_total),
            "gross_total": str(sub.gross_total),
            "created_at": sub.created_at.isoformat(),
        }
        yield (", " if position else "") + json.dumps(row, ensure_ascii=False)
    yield "]}"


def vendor_data_chunks(vendor: Vendor, *, ctx: AuditContext) -> Iterator[str]:
    """The vendor's own data as a JSON document in pieces, for the vendor to keep (P2B art. 4, 9).

    Only while a notice of termination is pending (`NoticeError("pending")` otherwise). The
    profile, every product, its sub-orders (amounts and states only, never a buyer's name, email
    or address) and the notice with its reason. The download is audited when it starts (counts
    only); the rows are read lazily, while the response is sent.
    """
    notice = pending_termination(vendor)
    if notice is None:
        raise NoticeError("pending")
    record(
        ctx,
        VENDOR_DATA_DOWNLOADED,
        "vendors.vendor",
        str(vendor.public_id),
        None,
        {
            "products": Product.objects.filter(vendor=vendor).count(),
            "orders": VendorOrder.objects.filter(vendor=vendor).count(),
        },
    )
    return _data_chunks(vendor, notice)


# --- CMP.5 contract clauses (a) to (h) as versioned terms

CLAUSES_NOTE: Final = "CMP.5 clauses (a) to (h): payment discharge, Stripe, set-off, refund fee"


def _live_terms_languages(configured: Iterable[str]) -> list[str]:
    """The configured languages whose clause wording counsel approved (`REVIEWED_LANGUAGES`).
    A drafted but unreviewed language (German now) is neither published nor required."""
    site = set(configured)
    return [
        code
        for code in terms_clauses.LANGUAGES
        if code in terms_clauses.REVIEWED_LANGUAGES and code in site
    ]


def _wording(language: str) -> str:
    """The wording used for `language`: its own once reviewed, else the English one."""
    return language if language in terms_clauses.REVIEWED_LANGUAGES else "en"


def publish_vendor_terms(
    *, valid_from: dt.datetime, ctx: AuditContext, dry_run: bool = False
) -> ChangeSet:
    """Publish the next vendor contract version with clauses (d) to (h) in every drafted language.

    Only PUBLISHED texts of the previous version are carried forward, never a machine or
    reviewed draft. A published language without drafted clause wording is kept and gets the
    English clause block; `vendor_terms_problems` reports it as untranslated.
    Each drafted text keeps the previous version's text in that language (without its older clause
    block) and ends with the current block. The vendors' acceptance of the version in force then
    applies as for any version (VEN.5): an old acceptance does not cover the new one, so every
    vendor accepts it before activation. Audited through `save_contract`; the texts are draft
    wording until counsel approves them (CMP.24). Raises what `save_contract` raises.
    """
    previous = VendorContract.objects.order_by("-version").first()
    contract = VendorContract(valid_from=valid_from, note=CLAUSES_NOTE)
    with transaction.atomic():
        changes = save_contract(contract, ctx=ctx, dry_run=dry_run)
        if dry_run:
            return changes
        published = VendorContractTranslation.Status.PUBLISHED
        carried = {
            text.language: text
            for text in (previous.translations.filter(status=published) if previous else ())
        }
        # Only configured languages can hold a text (`full_clean` rejects the others).
        configured = configured_languages()
        drafted = _live_terms_languages(configured)
        kept = sorted(code for code in set(carried) - set(drafted) if code in configured)
        for language in (*drafted, *kept):
            old = carried.get(language)
            title = old.title if old else _VENDOR_TERMS_TITLES[language]
            # Every language ends with the clause block; one without drafted wording gets the
            # English block (`vendor_terms_problems` reports it as untranslated).
            body = terms_clauses.with_clauses(
                terms_clauses.VENDOR, _wording(language), old.body if old else ""
            )
            row = VendorContractTranslation(
                contract=contract, language=language, title=title, body=body, status=published
            )
            row.full_clean()
            row.save()
    return changes


_VENDOR_TERMS_TITLES: Final = {
    "en": "Vendor terms",
    "it": "Condizioni per i venditori",
    "de": "Bedingungen für Verkäufer",
}


def vendor_terms_problems(contract: VendorContract | None = None) -> list[str]:
    """What is missing in the vendor contract version in force: a message per language and
    missing clause letter, plus one when no version is in force. Languages checked are the ones
    with a reviewed wording, the site languages and the languages the version has a published
    text in. Only published texts count; a site language without one reports
    `vendor_terms_text_missing:<language>`."""
    contract = contract or current_contract()
    if contract is None:
        return ["vendor_terms_missing"]
    problems: list[str] = []
    texts = {
        text.language: text
        for text in contract.translations.filter(status=VendorContractTranslation.Status.PUBLISHED)
    }
    site = configured_languages()
    drafted = _live_terms_languages(site)
    for language in dict.fromkeys((*drafted, *site, *sorted(texts))):
        text = texts.get(language)
        if text is None and language in terms_clauses.LANGUAGES and language not in drafted:
            continue  # a draft awaiting counsel is not required
        if text is None and language not in drafted:
            problems.append(f"vendor_terms_text_missing:{language}")
            continue
        if text is not None and language not in drafted:
            problems.append(f"vendor_terms_clauses_untranslated:{language}")
        body = text.body if text else ""
        problems += [
            f"vendor_terms_clause_missing:{language}:{letter}"
            for letter in terms_clauses.missing_clauses(
                terms_clauses.VENDOR, body, _wording(language)
            )
        ]
    return problems


def customer_terms_problems(languages: Iterable[str] | None = None) -> list[str]:
    """What is missing in the live customer terms page per language: clauses (a) to (c).

    A language without a drafted wording is checked against the English one. A language
    without a live terms page reports `customer_terms_missing:<language>`.
    """
    problems: list[str] = []
    configured = configured_languages()
    for language in languages or _live_terms_languages(configured):
        text = legal_page_plain_text("terms", language)
        if text is None:
            problems.append(f"customer_terms_missing:{language}")
            continue
        problems += [
            f"customer_terms_clause_missing:{language}:{letter}"
            for letter in terms_clauses.missing_clauses(
                terms_clauses.CUSTOMER, text, _wording(language)
            )
        ]
    return problems


# --- Marketing suppression list (L-3, PRM.9, PRM.16)

ACTION_SUPPRESSION_ADDED: Final = "compliance.suppression.added"
SUPPRESSED_EMAIL_MODEL: Final = "compliance.suppressedemail"


def is_suppressed(address: str) -> bool:
    """Whether marketing mail to `address` is blocked (lookup by keyed digest; case and
    surrounding blanks do not matter)."""
    if not address.strip():
        return False
    return SuppressedEmail.objects.filter(digest=suppression_digest(address)).exists()


def suppress_email(
    address: str,
    *,
    reason: str = SuppressedEmail.Reason.UNSUBSCRIBED,
    ctx: AuditContext,
    dry_run: bool = False,
) -> ChangeSet:
    """Add `address` to the suppression list. Idempotent: an address already listed changes
    nothing and writes nothing. The audit entry carries the first 12 characters of the digest and
    the reason, never the address."""
    if not address.strip() or "@" not in address:
        raise ValidationError("not an email address")
    if reason not in SuppressedEmail.Reason.values:
        raise ValidationError(f"unknown reason {reason!r}")
    digest = suppression_digest(address)
    changeset = ChangeSet()
    if SuppressedEmail.objects.filter(digest=digest).exists():
        return changeset
    changeset.create(SUPPRESSED_EMAIL_MODEL, digest[:12], {"reason": reason})

    def apply() -> None:
        SuppressedEmail.objects.get_or_create(digest=digest, defaults={"reason": reason})

    return run_mutation(changeset, apply, ctx=ctx, action=ACTION_SUPPRESSION_ADDED, dry_run=dry_run)


# --- CMP.15: the Swiss small-consignment counter (article 20a of the Swiss VAT act, D-21)

SWISS_CONFIG_MODEL = "compliance.swisscounterconfig"
SWISS_CONFIG_CHANGED = "compliance.swiss_counter_config.changed"
SWISS_CONFIG_FIELDS = (
    "eur_chf_rate",
    "import_vat_rate",
    "tax_limit_chf",
    "threshold_chf",
    "alert_levels",
    "valid_from",
    "valid_to",
)
_SWISS_COPIED = tuple(f for f in SWISS_CONFIG_FIELDS if f not in {"valid_from", "valid_to"})
# A consignment cancelled or refunded in full was never a supply.
_SWISS_NOT_COUNTED = (VendorOrderState.CANCELLED, VendorOrderState.REFUNDED)
_SWISS_WHAT = "Swiss counter configuration"


def swiss_config_snapshot(row: SwissCounterConfig) -> dict[str, Any]:
    return {name: getattr(row, name) for name in SWISS_CONFIG_FIELDS}


def swiss_counter_config(at: dt.datetime | None = None) -> SwissCounterConfig:
    """The counter data valid at `at` (default: now); `NoValidRow` when none is."""
    moment = at or timezone.now()
    rows = SwissCounterConfig.objects.filter(valid_from__lte=moment)
    return pick_valid(
        rows.filter(Q(valid_to__isnull=True) | Q(valid_to__gt=moment)), moment, what=_SWISS_WHAT
    )


def configure_swiss_counter(
    *,
    reason: str,
    ctx: AuditContext,
    eur_chf_rate: Decimal | None = None,
    import_vat_rate: Decimal | None = None,
    tax_limit_chf: Decimal | None = None,
    threshold_chf: Decimal | None = None,
    alert_levels: Sequence[int] | None = None,
    valid_from: dt.datetime | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Add a version of the counter data from `valid_from` (default: now), closing the latest.

    A value left out is copied from the latest version (the CHF limit, the threshold and the
    levels fall back to the spec defaults on the first one). The audit entry holds the version
    before and after and the `reason`. Raises `ValidationError` for a missing reason or rate,
    bad levels, or a start not after the latest version's."""
    reason = reason.strip()
    if not reason:
        raise ValidationError({"reason": "Say why the Swiss counter data change."})
    latest = SwissCounterConfig.objects.order_by("-valid_from").first()
    values: dict[str, Any] = (
        {name: getattr(latest, name) for name in _SWISS_COPIED} if latest is not None else {}
    )
    given = {
        "eur_chf_rate": eur_chf_rate,
        "import_vat_rate": import_vat_rate,
        "tax_limit_chf": tax_limit_chf,
        "threshold_chf": threshold_chf,
        "alert_levels": None if alert_levels is None else list(alert_levels),
    }
    values.update({name: value for name, value in given.items() if value is not None})
    for name in ("eur_chf_rate", "import_vat_rate"):
        if values.get(name) is None:
            raise ValidationError({name: "Give a value for the first version."})
    new = SwissCounterConfig(**values, valid_from=valid_from or timezone.now())
    problem = engine.swiss_alert_level_problem(new.alert_levels)
    if problem:
        raise ValidationError({"alert_levels": problem})
    new.full_clean(validate_constraints=False)
    start_error = next_start_error(new.valid_from, latest)
    if start_error:
        raise ValidationError({"valid_from": start_error})
    new.alert_levels = sorted(new.alert_levels)

    changeset = ChangeSet()
    closing = latest if latest is not None and latest.valid_to is None else None
    if closing is not None:
        changeset.update(
            SWISS_CONFIG_MODEL,
            str(closing.public_id),
            {"valid_to": None},
            {"valid_to": new.valid_from},
        )
    changeset.create(
        SWISS_CONFIG_MODEL,
        str(new.public_id),
        swiss_config_snapshot(new) | {"reason": reason},
        supersedes=swiss_config_snapshot(latest) if latest is not None else None,
    )

    def apply() -> None:
        if closing is not None:
            closing.valid_to = new.valid_from
            closing.save(update_fields=["valid_to", "updated_at"])
        new.save()

    return run_mutation(changeset, apply, ctx=ctx, action=SWISS_CONFIG_CHANGED, dry_run=dry_run)


def _swiss_rates(row: SwissCounterConfig) -> engine.SwissRates:
    return engine.SwissRates(row.eur_chf_rate, row.import_vat_rate, row.tax_limit_chf)


def swiss_counter(
    year: int | None = None, *, now: dt.datetime | None = None
) -> engine.SwissCounter:
    """The counter of a calendar year in the business time zone (default: the current one).

    Counts each vendor consignment paid in the year by a consumer with a Swiss delivery address,
    unless cancelled or refunded in full, converted at the rates valid when it was paid. The
    threshold is the one valid now (or at the end of a past year). Raises `NoValidRow` when a
    consignment was paid before any counter data, so the counter never under-reports silently.
    """
    now = now or timezone.now()
    zone = business_tz(now)
    year = year or engine.swiss_counter_year(now, zone)
    start, end = engine.swiss_year_bounds(year, zone)
    configs = list(
        SwissCounterConfig.objects.filter(valid_from__lt=end).filter(
            Q(valid_to__isnull=True) | Q(valid_to__gt=start)
        )
    )
    sales = (
        VendorOrder.objects.filter(
            order__shipping_country__in=engine.SWISS_COUNTRIES,
            order__customer_tax_status=CustomerTaxStatus.B2C,
            order__paid_at__gte=start,
            order__paid_at__lt=end,
        )
        .exclude(state__in=_SWISS_NOT_COUNTED)
        .values_list("gross_total", "order__paid_at")
    )
    assessed = [
        engine.assess_swiss_consignment(
            gross, _swiss_rates(pick_valid(configs, paid_at, what=_SWISS_WHAT))
        )
        for gross, paid_at in sales
        if paid_at is not None  # always set: the query asks for a payment in the year
    ]
    threshold_at = min(now, end - dt.timedelta(microseconds=1))
    threshold = swiss_counter_config(threshold_at).threshold_chf
    return engine.swiss_tally(year, assessed, threshold_chf=threshold)


SWISS_ALERT_MODEL = "compliance.swisscounteralert"
SWISS_ALERT_SENT = "compliance.swiss_counter_alert.sent"
SWISS_ALERT_TEMPLATE: Final = "compliance.swiss_counter_alert"


def swiss_alert_recipients(at: dt.datetime | None = None) -> list[tuple[str, str]]:
    """(address, language) of each active platform owner and of the staff alert address, once
    each (case-insensitive), the owners first in their own language."""
    owners = (
        get_user_model()
        .objects.filter(is_active=True)
        .filter(
            Q(user_permissions__codename=PLATFORM_OWNER_CODENAME)
            | Q(groups__permissions__codename=PLATFORM_OWNER_CODENAME)
        )
        .distinct()
        .order_by("pk")
    )
    recipients = [(user.email, email_language(user.preferred_language)) for user in owners]
    recipients.append((staff_alert_address(at), settings.LANGUAGE_CODE))
    seen: set[str] = set()
    unique = []
    for address, language in recipients:
        if address and address.lower() not in seen:
            seen.add(address.lower())
            unique.append((address, language))
    return unique


def swiss_counter_alerts(year: int) -> list[SwissCounterAlert]:
    """The alerts already sent for the year's Swiss counter, lowest level first (read-only)."""
    return list(SwissCounterAlert.objects.filter(year=year).order_by("level"))


def send_swiss_counter_alerts(
    *, now: dt.datetime | None = None, ctx: AuditContext = SYSTEM_CTX, dry_run: bool = False
) -> ChangeSet:
    """Record each alert level the current year's counter has reached and not yet alerted, and
    email the owners and the staff alert address once per run (the highest new level). Idempotent:
    a level is recorded once per year (unique row), so a rerun sends nothing. Without counter data
    the job logs an error and changes nothing."""
    moment = now or timezone.now()
    changes = ChangeSet()
    try:
        counter = swiss_counter(now=moment)
        levels = swiss_counter_config(moment).alert_levels
    except NoValidRow as exc:
        logger.error("Swiss small-consignment counter not computed: %s", exc)
        return changes
    with transaction.atomic():
        sent = SwissCounterAlert.objects.select_for_update().filter(year=counter.year)
        due = engine.swiss_alerts_due(
            counter.total_chf, counter.threshold_chf, levels, [a.level for a in sent]
        )
        for level in due:
            alert = SwissCounterAlert(
                year=counter.year,
                level=level,
                total_chf=counter.total_chf,
                threshold_chf=counter.threshold_chf,
                sent_at=moment,
            )
            changes.create(
                SWISS_ALERT_MODEL,
                f"{counter.year}:{level}",
                {"year": counter.year, "level": level, "total_chf": counter.total_chf},
            )
            if not dry_run:
                alert.save()
        if dry_run or not due:
            return changes
        audit_changes(changes, ctx=ctx, action=SWISS_ALERT_SENT)
        _email_swiss_alert(counter, max(due), moment)
    return changes


def swiss_alert_email_context(counter: engine.SwissCounter, level: int) -> dict[str, Any]:
    return {
        "year": counter.year,
        "level": level,
        "total_chf": str(counter.total_chf),
        "threshold_chf": str(counter.threshold_chf),
        "share_percent": str(counter.share_percent),
        "small_consignments": counter.small_consignments,
    }


def _email_swiss_alert(counter: engine.SwissCounter, level: int, moment: dt.datetime) -> None:
    recipients = swiss_alert_recipients(moment)
    logger.log(
        logging.WARNING if recipients else logging.ERROR,
        "Swiss small-consignment counter %s reached %s%% of the threshold (CHF %s of %s); "
        "%d recipient(s)",
        counter.year,
        level,
        counter.total_chf,
        counter.threshold_chf,
        len(recipients),
    )
    for address, language in recipients:
        enqueue_email(
            recipient=address,
            template_key=SWISS_ALERT_TEMPLATE,
            language=language,
            context=swiss_alert_email_context(counter, level),
            idempotency_key=(
                f"compliance:swiss_counter:{counter.year}:{level}:"
                f"{keyed_hash(address.lower(), purpose='swiss-alert')}"
            ),
        )
