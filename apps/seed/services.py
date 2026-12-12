"""The synthetic demo seed (ARC.10): build the data set of `apps.seed.data` through the services.

`seed` creates what is missing and changes nothing that exists, so a second run is a no-op; it
goes through the apps' services (application, contract acceptance, activation, tax profile,
product creation, shipping import...), so the seed exercises the same code paths and writes the
same audit entries as staff and vendors would. Where an app has no service yet (taxonomy terms,
translations, CMS pages, event pages), the rows are written as the admin would write them.

Languages (I18N.15): source rows are stored under the configured primary language, other rows only
under configured languages the seed data has text for; English is just the fallback text. The seed
assumes one primary language per database: re-seeding after the primary language changed is not
migrated, and the slug lookups (made in the current primary language) would create a second set.

`reset` takes the seed out again, and only the seed: rows are found by the stable keys of
`apps.seed.data`. Rows the database keeps as legal evidence cannot be deleted (VEN.5: contract
acceptances and an accepted contract; legal page versions; SEC.4: the audit log), so a
seed vendor is closed instead (its storefront disappears) and a seed legal page is unpublished;
the next `seed` reopens and republishes them.

Accounts: vendor owners and the seed operator (the staff identity that approves tax profiles and
reopens vendors) get unusable passwords and `example.org` addresses; the operator is active only
while a seed runs. No account the seed creates can log in.
"""

import dataclasses
import datetime as dt
import io
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from typing import Any

from django.conf import settings
from django.contrib.auth.models import Permission
from django.core.exceptions import ImproperlyConfigured
from django.core.files.images import ImageFile
from django.db import transaction
from django.db.models import Q
from django.urls import reverse
from django.utils import timezone
from wagtail.models import Collection, Locale

from apps.accounts.models import User
from apps.catalog import engine as catalog_engine
from apps.catalog import media
from apps.catalog import services as catalog_services
from apps.catalog.attributes import (
    Attribute,
    AttributeTranslation,
    AttributeValue,
    AttributeValueTranslation,
)
from apps.catalog.models import Product, ProductAttribute, VariantOption
from apps.catalog.taxonomy import (
    Brand,
    BrandTranslation,
    Category,
    CategoryTranslation,
    Taxonomy,
    TaxonomyTranslation,
    Term,
    TermTranslation,
)
from apps.cms.help_sync import sync_help
from apps.cms.models import HomePage, LegalPage, StandardPage
from apps.cms.seed import seed_text
from apps.cms.services import seed_site
from apps.compliance import services as compliance_services
from apps.core import translations
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.i18n import configured_languages, primary_language
from apps.core.models import ImageLicence, MediaImage, PlatformOperator, TranslationModel
from apps.core.services import (
    OPERATOR_COPIED_FIELDS,
    NoPlatformOperator,
    configure_platform_operator,
    current_operator,
    save_image,
)
from apps.core.site_root import sync_default_site
from apps.core.site_url import absolute_url
from apps.core.text import slugify
from apps.core.validity import NoValidRow
from apps.events.models import EventIndexPage, EventPage
from apps.events.services import ensure_event_indexes
from apps.payments import connect as payments_connect
from apps.shipping import config_format as shipping_format
from apps.shipping.config_io import import_config
from apps.shipping.models import (
    Carrier,
    CarrierTranslation,
    PickupOption,
    ShippingMethod,
    ShippingZone,
)
from apps.shipping.services import delete_config, save_config
from apps.tax import services as tax_services
from apps.tax.models import TaxRate, VendorTaxProfile, VendorTaxProfileTranslation
from apps.vendors import engine as vendors_engine
from apps.vendors import services as vendors_services
from apps.vendors import terms_services
from apps.vendors.models import (
    CommissionRule,
    ContractAcceptance,
    Vendor,
    VendorContract,
    VendorContractTranslation,
    VendorMember,
    VendorTranslation,
)

from . import data, demo_home, demo_pages
from .images import logo_png, placeholder_webp

PUBLISHED = translations.PUBLISHED
# The seed texts are written in English (some also in Italian, a few in more languages). English
# is only the fallback text: a row is stored under a configured language, never under "en" unless
# "en" is configured (I18N.15).
TEXT_FALLBACK = data.TEXT_FALLBACK
SOLE_PROPRIETOR = vendors_engine.SOLE_PROPRIETORSHIP
# The audit context of the `demo_seed` test fixture (root conftest); the command has its own.
TEST_CONTEXT = AuditContext(actor_label="test:demo_seed", source="system")
OWN_WORK_LICENCE = "own-work"  # seeded by core migration 0013
OPERATOR_PERMISSIONS = (
    tax_services.REVIEW_PERMISSION,
    vendors_services.REOPEN_PERMISSION,
    "vendors.view_all_vendors",  # CORE.8: platform staff is a permission, not is_staff
)


@dataclasses.dataclass
class _Run:
    """What one seed or reset run needs: who acts, and the ChangeSet it fills."""

    ctx: AuditContext
    changes: ChangeSet = dataclasses.field(default_factory=ChangeSet)
    operator: User | None = None
    files: list[str] = dataclasses.field(default_factory=list)  # image files written

    def add(self, changes: ChangeSet) -> None:
        self.changes.changes.extend(changes.changes)

    def created(self, model: str, key: str, **after: Any) -> None:
        self.changes.create(model, key, after)


# --- Where the seed may run (never on LIVE)

ALLOW_ENV = "MPMV_ALLOW_SEED"  # read into settings.ALLOW_SEED (base settings)


class SeedNotAllowed(ImproperlyConfigured):
    """The seed was asked to run where it must not: LIVE, or STAGE without the opt-in."""


def seed_allowed() -> bool:
    """`settings.ALLOW_SEED` (dev, test, STAGE with MPMV_ALLOW_SEED=1), never with `LIVE_DATA`."""
    return bool(getattr(settings, "ALLOW_SEED", False)) and not getattr(
        settings, "LIVE_DATA", False
    )


def check_seed_allowed() -> None:
    if not seed_allowed():
        raise SeedNotAllowed(
            "The demo seed is not allowed here: it runs with the development or test settings, "
            f"or on STAGE with {ALLOW_ENV}=1. It never runs on LIVE (LIVE_DATA)."
        )


class SeedConflict(ValueError):
    """A row with one of the seed's keys exists but was not made by the seed: never adopted."""


# --- Public entry points


def seed(*, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Create what is missing of the demo data set; return everything created or changed.

    Idempotent: a second run returns an empty ChangeSet and writes nothing. A dry run does the
    whole seed in a transaction and rolls it back (placeholder image files are removed too).
    """
    check_seed_allowed()
    run = _Run(ctx=ctx)
    with _rolled_back_if(dry_run, run), _operator_session(run):
        _platform(run)
        _commission_rule(run)
        contract = _contract(run)
        _tax_rates(run)
        catalog = _catalog_structure(run)
        vendors = [_vendor(run, index, spec, contract) for index, spec in enumerate(data.VENDORS)]
        _carriers(run)
        for vendor, spec in zip(vendors, data.VENDORS, strict=True):
            _sales_terms(run, vendor, spec)
            _products(run, vendor, spec, catalog)
            _product_images(run, vendor, spec)
            _shipping(run, vendor, spec)
        images = _images(run)
        _cms(run, images, vendors)
        _events(run, images, vendors)
    return run.changes


def reset(*, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Take the seed out again, never touching a row the seed does not own (module docstring)."""
    check_seed_allowed()
    run = _Run(ctx=ctx)
    with _rolled_back_if(dry_run, run), _operator_session(run):
        vendors = seed_vendors()
        _reset_events(run, vendors)
        _reset_cms(run)
        for vendor in vendors:
            _reset_vendor(run, vendor)
        _reset_product_images(run)
        _reset_catalog_structure(run)
        _reset_carriers(run)
    return run.changes


def seed_vendors() -> "list[Vendor]":
    """The seed's vendors that exist, in the order of `apps.seed.data.VENDORS`: the slug and the
    seed owner's membership together, so a real vendor with a similar slug is never one."""
    by_slug = {v.slug: v for v in Vendor.objects.filter(slug__in=[s.slug for s in data.VENDORS])}
    return [
        by_slug[spec.slug]
        for spec in data.VENDORS
        if spec.slug in by_slug and _owned_by_seed(by_slug[spec.slug], spec)
    ]


def _owned_by_seed(vendor: Vendor, spec: data.VendorSeed) -> bool:
    return VendorMember.objects.filter(vendor=vendor, user__email__iexact=spec.owner_email).exists()


# --- Run helpers


@contextmanager
def _rolled_back_if(dry_run: bool, run: _Run) -> Iterator[None]:
    """One transaction for the whole run; a dry run rolls it back and deletes its image files."""
    with transaction.atomic():
        yield
        if dry_run:
            transaction.set_rollback(True)
    if dry_run:
        storage = MediaImage._meta.get_field("file").storage
        for name in run.files:
            storage.delete(name)


@contextmanager
def _operator_session(run: _Run) -> Iterator[None]:
    """The seed operator, active and holding its permissions for the duration of the run only."""
    user = User.objects.filter(email__iexact=data.OPERATOR_EMAIL).first()
    if user is None:
        user = User.objects.create_user(
            data.OPERATOR_EMAIL, password=None, full_name="Seed operator (demo)", is_staff=True
        )
        run.created("accounts.user", data.OPERATOR_EMAIL, is_staff=True)
    for perm in OPERATOR_PERMISSIONS:
        app_label, codename = perm.split(".")
        permission = Permission.objects.get(content_type__app_label=app_label, codename=codename)
        user.user_permissions.add(permission)
    User.objects.filter(pk=user.pk).update(is_active=True, is_staff=True)
    run.operator = User.objects.get(pk=user.pk)  # fresh permission cache
    try:
        yield
    finally:
        User.objects.filter(pk=user.pk).update(is_active=False)


def _source() -> str:
    """The language the seed's source rows are stored in: the configured primary language."""
    return primary_language()


def _stored_languages(wanted: Iterable[str]) -> list[str]:
    """The configured languages among `wanted`, plus the primary one, the primary first."""
    configured = configured_languages()
    keep = {code for code in wanted if code in configured} | {_source()}
    return [code for code in configured if code in keep]


def _operator(run: _Run) -> User:
    if run.operator is None:  # pragma: no cover - set by _operator_session
        raise RuntimeError("the seed operator is set for the whole run")
    return run.operator


def _publish_texts[T: TranslationModel](
    rows: Iterable[T], make: Callable[[str], T | None], languages: Iterable[str]
) -> list[T]:
    """Create the missing published texts of an entity, the source language first."""
    existing = {row.language: row for row in rows}
    created: list[T] = []
    for language in _stored_languages(languages):
        if language in existing:
            continue
        row = make(language)
        if row is None:
            continue
        row.status = PUBLISHED
        row.full_clean()
        row.save()
        created.append(row)
    return created


def _publish_fields(
    rows: Iterable[TranslationModel],
    model: type[TranslationModel],
    parent: dict[str, Any],
    texts: dict[str, data.Texts],
    languages: Iterable[str],
) -> list[TranslationModel]:
    """`_publish_texts` for rows whose fields are `texts` (field name -> text by language)."""

    def make(language: str) -> TranslationModel:
        values = {
            # a slug is a key, never marked
            name: (_slug_text if name == "slug" else _text)(by_language, language)
            for name, by_language in texts.items()
        }
        return model(**parent, language=language, **values)

    return _publish_texts(rows, make, languages)


def _pick[V](texts: dict[str, V], language: str) -> V:
    """The value for `language`, else the source language's, else the English fallback."""
    if language in texts:
        return texts[language]
    return texts[_source()] if _source() in texts else texts[TEXT_FALLBACK]


def _slug_text(texts: data.Texts, language: str) -> str:
    """The unmarked text for `language`: a slug is a key and never carries the marker."""
    return _pick(texts, language) or texts[TEXT_FALLBACK]


def placeholder_marker(language: str) -> str:
    """The visible prefix of a demo text copied from another language (ARC.38)."""
    return f"[{language.upper()}] "


def _text(texts: data.Texts, language: str) -> str:
    """The text for `language`; a copy of the source or English text carries a visible marker.

    A configured language with no demo text of its own is a marked placeholder (ARC.38), so it is
    never mistaken for a translation. The seed never runs on LIVE.
    """
    if texts.get(language):
        return texts[language]
    return placeholder_marker(language) + _slug_text(texts, language)


def _others(texts: data.Texts) -> list[str]:
    """The configured languages other than the source one that `texts` has a text for."""
    return [code for code in configured_languages() if code != _source() and code in texts]


def _slug_key(node: data.Node) -> str:
    """The slug the seed stores `node` under in the source language."""
    return _slug_text(node.slugs, _source())


# --- Platform: operator, contract, VAT rates


def _platform(run: _Run) -> None:
    try:
        latest = current_operator()
    except NoPlatformOperator:
        operator = PlatformOperator(
            legal_name=data.OPERATOR_NAME,
            country=data.ITALY,
            vat_number=f"{data.ITALY}{_italian_vat(900)}",
            tax_regime=PlatformOperator.TaxRegime.STANDARD,
            commission_vat_mode=PlatformOperator.CommissionVatMode.STANDARD,
            dac7_authority_country=data.ITALY,
            support_email=demo_pages.SUPPORT_EMAIL,
            authority_contact_email=demo_pages.AUTHORITY_EMAIL,
            authority_contact_languages=demo_pages.contact_languages(),
            user_contact_url=demo_pages.USER_CONTACT_URL,
            user_contact_languages=demo_pages.contact_languages(),
            valid_from=data.SEED_EPOCH,
            logo=_operator_logo_image(run),
        )
        run.add(configure_platform_operator(operator, ctx=run.ctx))
        return
    if latest.logo_id is None:  # SEO.18: an operator seeded before the logo, as on STAGE
        new = PlatformOperator(
            **{name: getattr(latest, name) for name in OPERATOR_COPIED_FIELDS},
            valid_from=timezone.now(),
        )
        new.logo = _operator_logo_image(run)
        run.add(configure_platform_operator(new, ctx=run.ctx))


def _operator_logo_image(run: _Run) -> MediaImage:
    """SEO.18: the generated operator logo (the THM.38 mark), in the logos collection."""
    image: MediaImage | None = MediaImage.objects.filter(title=data.OPERATOR_LOGO_TITLE).first()
    if image is None:
        image = MediaImage(
            title=data.OPERATOR_LOGO_TITLE,
            licence=ImageLicence.objects.get(code=OWN_WORK_LICENCE),
            author=data.IMAGE_AUTHOR,
            collection=Collection.objects.filter(svg_policy__isnull=False).order_by("path").first(),
            file=ImageFile(
                _named_bytes(logo_png(data.OPERATOR_LOGO_COLOUR, data.OPERATOR_LOGO_SIZE)),
                name="demo-operator-logo.png",
            ),
        )
        run.add(save_image(image))
        run.files.append(image.file.name)
    return image


def _commission_rule(run: _Run) -> None:
    """The platform default commission rule (spec 04's example) when no default rule is open.

    It starts now, or where a closed default rule ends if that is later: rules never start in the
    past (VEN.2). A default rule that closed in the past can only be followed by a backdated
    import, so the seed leaves that to staff. Rules are never deleted: `reset` keeps it.
    """
    latest = (
        CommissionRule.objects.filter(vendor__isnull=True, plan__isnull=True)
        .order_by("-version")
        .first()
    )
    if latest is not None and latest.valid_to is None:
        return
    now = timezone.now()
    start = now if latest is None or latest.valid_to is None else latest.valid_to
    if start < now:
        return
    rule = CommissionRule(
        percent=data.DEFAULT_COMMISSION_PERCENT,
        base=data.DEFAULT_COMMISSION_BASE,
        fee_percent=data.DEFAULT_FEE_PERCENT,
        fee_fixed=data.DEFAULT_FEE_FIXED,
        fee_base=data.DEFAULT_FEE_BASE,
        valid_from=start,
    )
    run.add(vendors_services.add_commission_rule(rule, ctx=run.ctx))


def _sales_terms(run: _Run, vendor: Vendor, spec: data.VendorSeed) -> None:
    """Publish the vendor's sales terms (VEN.35) unless a version is in force.

    Goes through the publish service as the vendor's owner. Versions are immutable records, so
    `reset` keeps them (like commission rules) and a re-seed finds one in force.
    """
    if terms_services.version_in_force(vendor) is not None:
        return
    owner = User.objects.get(email__iexact=spec.owner_email)
    run.add(
        terms_services.publish_sales_terms(
            vendor, data.SALES_TERMS[spec.letter].values(_source()), actor=owner, ctx=run.ctx
        )
    )


def _contract(run: _Run) -> VendorContract:
    contract = vendors_services.current_contract()
    if contract is None:
        latest = VendorContract.objects.order_by("-version").first()
        contract = VendorContract(
            valid_from=data.SEED_EPOCH if latest is None else timezone.now(),
            note=data.CONTRACT_NOTE,
        )
        run.add(vendors_services.save_contract(contract, ctx=run.ctx))
    if contract.note == data.CONTRACT_NOTE and not contract.is_accepted:

        def text(language: str) -> VendorContractTranslation:
            title, body = data.CONTRACT_TEXTS.get(language) or data.CONTRACT_TEXTS[TEXT_FALLBACK]
            return VendorContractTranslation(
                contract=contract, language=language, title=title, body=body
            )

        for row in _publish_texts(contract.translations.all(), text, data.CONTRACT_TEXTS):
            run.created("vendors.vendorcontracttranslation", f"v{contract.version}:{row.language}")
    return contract


def _tax_rates(run: _Run) -> None:
    for country, rates in data.TAX_RATES.items():
        for category, rate in rates.items():
            if TaxRate.objects.filter(country=country, category=category).exists():
                continue
            new = TaxRate(
                country=country,
                category=category,
                rate=rate,
                source=TaxRate.Source.MANUAL,
                valid_from=data.SEED_EPOCH,
            )
            run.add(tax_services.configure_tax_rate(new, ctx=run.ctx))


def _tax_legal_notes(run: _Run, vendor: Vendor, spec: data.VendorSeed) -> None:
    """The legal note of the vendor's current tax profile, in each language that misses one.

    An `other` exemption without a note decides no VAT (TAX.13), so the shop would show its
    products without a consumer price (TAX.12, ORD.19). Only the seed's own regime gets a note,
    and an existing note is never changed: staff may have reworded it.
    """
    if not spec.legal_note:
        return
    try:
        profile = tax_services.current_tax_profile(vendor)
    except NoValidRow:
        return
    seeded = (spec.vat_regime, spec.exempt_reason, spec.exempt_country)
    if (profile.regime, profile.exempt_reason, profile.exempt_country) != seeded:
        return
    present = set(profile.translations.values_list("language", flat=True))
    for language in _stored_languages(spec.legal_note):
        if language in present:
            continue
        note = VendorTaxProfileTranslation(
            profile=profile,
            language=language,
            status=PUBLISHED,
            legal_note=_text(spec.legal_note, language),
        )
        run.add(tax_services.save_legal_note(note, ctx=run.ctx))


# --- Catalog structure: attributes, categories, a landing taxonomy, brands


@dataclasses.dataclass
class _Catalog:
    categories: dict[str, Category]
    terms: dict[str, Term]
    brands: dict[str, Brand]


def _catalog_structure(run: _Run) -> _Catalog:
    languages = configured_languages()
    for code, (names, values) in data.ATTRIBUTES.items():
        attribute, made = Attribute.objects.get_or_create(
            code=code, defaults={"kind": Attribute.Kind.CHOICE}
        )
        if made:
            run.created("catalog.attribute", code)
        _publish_fields(
            attribute.translations.all(),
            AttributeTranslation,
            {"attribute": attribute},
            {"name": names},
            names,
        )
        for position, (value_code, labels) in enumerate(values):
            value, made = AttributeValue.objects.get_or_create(
                attribute=attribute, value=value_code, defaults={"position": position}
            )
            if made:
                run.created("catalog.attributevalue", f"{code}:{value_code}")
            _publish_fields(
                value.translations.all(),
                AttributeValueTranslation,
                {"value": value},
                {"label": labels},
                labels,
            )

    categories: dict[str, Category] = {}
    for node in data.CATEGORIES:
        root = _tree_node(run, Category, CategoryTranslation, "category", node, None, languages)
        categories[node.key] = root
        for child in node.children:
            categories[child.key] = _tree_node(
                run, Category, CategoryTranslation, "category", child, root, languages
            )

    taxonomy, made = Taxonomy.objects.get_or_create(
        code=data.TAXONOMY_CODE, defaults={"has_landing": True, "filterable": True}
    )
    if made:
        run.created("catalog.taxonomy", data.TAXONOMY_CODE)
    _publish_fields(
        taxonomy.translations.all(),
        TaxonomyTranslation,
        {"taxonomy": taxonomy},
        {"name": data.TAXONOMY_NAMES, "slug": data.TAXONOMY_SLUGS},
        languages,
    )
    terms = {
        node.key: _tree_node(run, Term, TermTranslation, "term", node, None, languages, taxonomy)
        for node in data.TERMS
    }

    brands: dict[str, Brand] = {}
    for name, description in data.BRANDS.items():
        brand = Brand.objects.filter(name__iexact=name).first()
        if brand is None:
            brand = Brand(name=name)
            brand.full_clean()
            brand.save()
            run.created("catalog.brand", name)
        brands[name] = brand
        _publish_fields(
            brand.translations.all(),
            BrandTranslation,
            {"brand": brand},
            {
                "slug": {_source(): slugify(name)},
                "description": {lang: f"<p>{text}</p>" for lang, text in description.items()},
            },
            description,
        )
    return _Catalog(categories=categories, terms=terms, brands=brands)


def _tree_node(
    run: _Run,
    model: Any,
    text_model: Any,
    owner: str,
    node: data.Node,
    parent: Any,
    languages: list[str],
    taxonomy: Taxonomy | None = None,
) -> Any:
    """The category or term `node` under `parent`, found by its EN slug or created."""
    siblings = model.get_root_nodes() if parent is None else parent.get_children()
    if taxonomy is not None:
        siblings = siblings.filter(taxonomy=taxonomy)
    found = siblings.filter(
        translations__language=_source(), translations__slug=_slug_key(node)
    ).first()
    if found is None:
        fields = {"taxonomy": taxonomy} if taxonomy is not None else {}
        found = model.add_root(**fields) if parent is None else parent.add_child(**fields)
        run.created(f"catalog.{owner}", node.key)
    _publish_fields(
        found.translations.all(),
        text_model,
        {owner: found},
        {"name": node.names, "slug": node.slugs},
        languages,
    )
    return found


def _seed_categories() -> list[Category]:
    """The seed's categories that exist, children before their parents: its prefixed top-level
    categories, and the subcategories with a seed key under them (never a real category)."""
    found: list[Category] = []
    for node in data.CATEGORIES:
        root = _child_with_key(Category.get_root_nodes(), node)
        if root is None:
            continue
        for child in node.children:
            sub = _child_with_key(root.get_children(), child)
            if sub is not None:
                found.append(sub)
        found.append(root)
    return found


def _child_with_key(nodes: Any, node: data.Node) -> Any:
    return nodes.filter(
        translations__language=_source(), translations__slug=_slug_key(node)
    ).first()


def _reset_catalog_structure(run: _Run) -> None:
    """Delete the seed's classification rows that no remaining product uses."""
    for category in _seed_categories():
        in_use = Product.objects.filter(
            Q(category__path__startswith=category.path)
            | Q(secondary_categories__path__startswith=category.path)
        ).exists()
        if in_use or category.get_children().exists():
            continue
        run.changes.delete("catalog.category", category.path, {})
        category.delete()
    taxonomy = Taxonomy.objects.filter(code=data.TAXONOMY_CODE).first()
    if taxonomy is not None:
        terms = Term.objects.filter(taxonomy=taxonomy)
        if not Product.objects.filter(terms__in=terms).exists():
            for term in terms.order_by("-depth"):
                term.delete()
            run.changes.delete("catalog.taxonomy", data.TAXONOMY_CODE, {})
            taxonomy.delete()
    for brand in Brand.objects.filter(name__in=list(data.BRANDS)):
        if not Product.objects.filter(brand=brand).exists():
            run.changes.delete("catalog.brand", brand.name, {})
            brand.delete()
    for attribute in Attribute.objects.filter(code__in=list(data.ATTRIBUTES)):
        if not _attribute_in_use(attribute):
            run.changes.delete("catalog.attribute", attribute.code, {})
            AttributeValue.objects.filter(attribute=attribute).delete()
            attribute.delete()


def _attribute_in_use(attribute: Attribute) -> bool:
    return (
        ProductAttribute.objects.filter(attribute=attribute).exists()
        or VariantOption.objects.filter(attribute=attribute).exists()
    )


# --- Vendors: application, contract, activation, tax profile, storefront texts


def _italian_vat(n: int) -> str:
    """A checksum-valid, synthetic Italian VAT number (11 digits)."""
    first_ten = f"{8_000_000 + n:07d}" + f"{n % 100 + 1:03d}"
    return first_ten + vendors_engine.italian_vat_check_digit(first_ten)


def _codice_fiscale(n: int) -> str:
    """A checksum-valid, synthetic personal codice fiscale."""
    first_fifteen = f"SMPBNC80A{41 + n:02d}Z{100 + n:03d}"
    return first_fifteen + vendors_engine.codice_fiscale_check_char(first_fifteen)


def _iban(country: str, bban: str) -> str:
    return country + vendors_engine.iban_check_digits(country, bban) + bban


def _identity(index: int, spec: data.VendorSeed) -> dict[str, Any]:
    """The legal identity fields of the vendor, with synthetic identifiers."""
    values: dict[str, Any] = {
        "legal_form": spec.legal_form,
        "fiscal_regime": spec.fiscal_regime,
        **spec.identity,
    }
    if spec.share_capital is not None:
        values["share_capital"] = spec.share_capital
    values["phone"] = f"+39 06 5550{index + 1:04d}"  # DSA article 30 (CMP.25), a fictional number
    # DAC7 (VEN.23): the TIN's issuing country, and a registration number or a date of birth.
    values["tin_country"] = spec.country
    if spec.legal_form == SOLE_PROPRIETOR:
        # The date the synthetic codice fiscale encodes (`_codice_fiscale(index + 1)`).
        values["date_of_birth"] = dt.date(1980, 1, index + 2)
    else:
        values["business_registration_number"] = f"DEMO-{spec.letter}-{100_001 + index}"
    if spec.country == data.ITALY:
        vat = _italian_vat(index + 1)
        values.update(
            vat_number=vat,
            tax_code=_codice_fiscale(index + 1) if spec.legal_form == SOLE_PROPRIETOR else vat,
            tax_residence_country=data.ITALY,
            registered_country=data.ITALY,
            iban=_iban(data.ITALY, f"X0300003200{index + 1:012d}"),
            pec=f"{spec.slug}@pec.{data.EMAIL_DOMAIN}",
        )
        if spec.legal_form == SOLE_PROPRIETOR:
            values.update(
                legal_name=f"{spec.identity['first_name']} {spec.identity['last_name']}",
                sdi_recipient_code=vendors_engine.SDI_PEC_CODE,
            )
        else:
            values.update(
                sdi_recipient_code=f"SDI{index + 1:04d}",
                sole_shareholder=vendors_engine.SEVERAL_SHAREHOLDERS,
                liquidation_status=vendors_engine.NOT_IN_LIQUIDATION,
            )
    elif spec.country == "DE":
        values.update(
            vat_number=f"DE{300_000_000 + index:09d}",
            tax_code=f"{86_000_000_000 + index:011d}",  # an 11-digit Steuer-IdNr shape
            eori=f"DE{index + 1:013d}",
            iban=_iban("DE", f"10000000{index + 1:010d}"),
        )
    elif spec.country == "FR":
        siren = f"{700_000_000 + index:09d}"
        values.update(
            vat_number=f"FR12{siren}",
            tax_code=siren,
            cross_border_franchise_number=f"FR12{siren}EX",
            iban=_iban("FR", f"30004000031234567890{index + 1:03d}"),
        )
    return values


def _user(email: str, full_name: str, run: _Run) -> User:
    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        user = User.objects.create_user(email, password=None, full_name=full_name)
        run.created("accounts.user", email)
    return user


def _vendor(run: _Run, index: int, spec: data.VendorSeed, contract: VendorContract) -> Vendor:
    vendor = Vendor.objects.filter(slug=spec.slug).first()
    if vendor is not None and not _owned_by_seed(vendor, spec):
        raise SeedConflict(f"vendor {spec.slug!r} exists and is not the seed's: rename it first")
    owner = _user(spec.owner_email, f"{spec.display_name} owner (demo)", run)
    if vendor is None:
        identity = _identity(index, spec)
        vendor = Vendor(
            display_name=spec.display_name,
            legal_name=identity.pop("legal_name", spec.legal_name),
            slug=spec.slug,
            country=spec.country,
            contact_email=spec.contact_email,
            enquiries_enabled=spec.enquiries,
            **identity,
        )
        run.add(vendors_services.submit_application(vendor, owner, ctx=run.ctx))
    if vendor.status == vendors_engine.CLOSED:
        run.add(
            vendors_services.reopen_vendor(
                vendor, actor=_operator(run), reason=data.REOPEN_REASON, ctx=run.ctx
            )
        )
        vendor.refresh_from_db()
    if vendor.status == vendors_engine.APPLICANT:
        run.add(vendors_services.change_status(vendor, vendors_engine.ONBOARDING, ctx=run.ctx))
    if vendor.status == vendors_engine.ONBOARDING:
        accepted = ContractAcceptance.objects.filter(
            vendor=vendor, contract=contract, onboarding_round=vendor.onboarding_round
        ).exists()
        if not accepted:
            offer = vendors_services.contract_offer(_source())
            run.add(
                vendors_services.accept_contract(
                    vendor,
                    owner,
                    contract=offer.contract,
                    language=offer.text.language,
                    text_hash=offer.text_hash,
                    ctx=run.ctx,
                )
            )
        run.add(
            vendors_services.certify_platform_duties(vendor, owner, language=_source(), ctx=run.ctx)
        )
        run.add(vendors_services.change_status(vendor, vendors_engine.ACTIVE, ctx=run.ctx))
    if not tax_services.has_tax_profile(vendor):
        profile = VendorTaxProfile(
            vendor=vendor,
            regime=spec.vat_regime,
            exempt_reason=spec.exempt_reason,
            exempt_country=spec.exempt_country,
            oss_registered_since=spec.oss_since,
            valid_from=data.SEED_EPOCH,
        )
        run.add(
            tax_services.configure_vendor_tax_profile(profile, approver=_operator(run), ctx=run.ctx)
        )
    _tax_legal_notes(run, vendor, spec)

    if spec.payout_account:
        run.add(payments_connect.record_demo_account(vendor, number=index + 1, ctx=run.ctx))

    def text(language: str) -> VendorTranslation:
        # Rich text (D-34): the seed writes paragraphs, as the editor does.
        policies = {
            name: vendors_engine.plain_to_html(_text(texts, language))
            for name, texts in data.POLICIES.items()
        }
        return VendorTranslation(
            vendor=vendor,
            language=language,
            tagline=_text(spec.tagline, language),
            description=vendors_engine.plain_to_html(_text(spec.description, language)),
            **policies,
        )

    texts_before = vendors_services.vendor_text_snapshot(vendor)
    published = _publish_texts(vendor.translations.all(), text, spec.tagline)
    vendors_services.audit_vendor_text_changes(vendor, texts_before, ctx=run.ctx)  # VEN.39
    for row in published:
        run.created("vendors.vendortranslation", f"{spec.slug}:{row.language}")
    return vendor


def _reset_vendor(run: _Run, vendor: Vendor) -> None:
    """Delete the vendor's products and shipping, then close it (acceptances are append-only)."""
    for product in Product.objects.filter(vendor=vendor).order_by("-id"):
        run.add(catalog_services.delete_product(product, ctx=run.ctx))
    shipping: list[Any] = [
        *ShippingMethod.objects.filter(vendor=vendor),
        *PickupOption.objects.filter(vendor=vendor),
    ]
    if shipping:
        run.add(delete_config(shipping, ctx=run.ctx))
    zones = list(ShippingZone.objects.filter(vendor=vendor))
    if zones:
        run.add(delete_config(zones, ctx=run.ctx))
    vendor.refresh_from_db()
    if vendor.status != vendors_engine.CLOSED:  # every other status may close
        run.add(vendors_services.change_status(vendor, vendors_engine.CLOSED, ctx=run.ctx))


# --- Products


def _variant_sku(sku: str, options: tuple[str, ...]) -> str:
    return "-".join([sku, *(option.upper() for option in options)])


def _gpsr_defaults(run: _Run, vendor: Vendor) -> None:
    """The seed vendors make what they sell: their GPSR defaults name themselves (CMP.3)."""
    street = f"{vendor.registered_street} {vendor.registered_street_number}".strip()
    city = f"{vendor.registered_postal_code} {vendor.registered_city}".strip()
    run.add(
        compliance_services.set_vendor_gpsr_defaults(
            vendor,
            {
                "manufacturer_name": vendor.legal_name,
                "manufacturer_address": ", ".join(part for part in (street, city) if part)
                or vendor.country,
                "manufacturer_contact": vendor.contact_email,
                "manufacturer_country": vendor.country,
            },
            ctx=run.ctx,
        )
    )


def _products(run: _Run, vendor: Vendor, spec: data.VendorSeed, catalog: _Catalog) -> None:
    existing = set(Product.objects.filter(vendor=vendor).values_list("sku", flat=True))
    if not existing:
        _gpsr_defaults(run, vendor)
    for number, item in enumerate(data.PRODUCTS[spec.letter]):
        sku = f"{spec.sku_prefix}-{item.code}"
        if sku in existing:
            continue
        short, long = data.product_description(item.title, vendor=spec)
        texts = tuple(
            catalog_engine.TranslationIn(
                language=language,
                title=_text(item.title, language),
                short_description=_text(short, language),
                description=_text(long, language),
            )
            for language in _stored_languages(item.title)
        )
        attributes: tuple[catalog_engine.AttributeIn, ...] = ()
        variants: tuple[catalog_engine.VariantIn, ...] = ()
        if item.axes:
            attributes = tuple(
                catalog_engine.AttributeIn(
                    code=axis,
                    values=tuple(dict.fromkeys(option[i] for option in item.options)),
                    axis=True,
                )
                for i, axis in enumerate(item.axes)
            )
            variants = tuple(
                catalog_engine.VariantIn(
                    sku=_variant_sku(sku, option),
                    options=dict(zip(item.axes, option, strict=True)),
                    stock_qty=3 + (number + i) % 9,
                    is_default=i == 0,
                )
                for i, option in enumerate(item.options)
            )
        run.add(
            catalog_services.create_product(
                vendor,
                catalog_engine.ProductIn(
                    sku=sku,
                    price_net=item.price,
                    kind="variable" if item.axes else "simple",
                    sales_mode=item.sales_mode,
                    fiscal_category=item.fiscal_category,
                    weight_kg=item.weight,
                    translations=texts,
                    attributes=attributes,
                    variants=variants,
                ),
                ctx=run.ctx,
            )
        )
        product = Product.objects.get(vendor=vendor, sku=sku)
        for row in product.translations.all():
            row.status = PUBLISHED
            row.save()
        product.category = catalog.categories[item.category]
        product.brand = catalog.brands[spec.brand]
        product.stock_qty = 0 if item.axes else 4 + (number * 7) % 30
        run.add(compliance_services.set_product_gpsr(product, {"model_number": sku}, ctx=run.ctx))
        product.status = Product.Status.PUBLISHED  # GPSR complete: the publication check passes
        run.add(catalog_services.save_product(product, ctx=run.ctx))
        before = catalog_services.relations_snapshot(product)
        product.terms.set([catalog.terms[item.term]])
        run.add(catalog_services.record_relations_change(product, before, ctx=run.ctx))
        if item.sale_price is not None:
            run.add(
                catalog_services.set_product_price(
                    product, price_net=item.price, sale_price_net=item.sale_price, ctx=run.ctx
                )
            )


def _product_images(run: _Run, vendor: Vendor, spec: data.VendorSeed) -> None:
    """THM.23: a generated image for every seeded product that has none (placeholder shapes, no
    download), through the CAT.4 upload service; the first one is the cover."""
    licence = ImageLicence.objects.get(code=OWN_WORK_LICENCE)
    for item in data.PRODUCTS[spec.letter]:
        sku = f"{spec.sku_prefix}-{item.code}"
        product = Product.objects.filter(vendor=vendor, sku=sku).first()
        title = f"{data.PRODUCT_IMAGE_PREFIX}{sku}"
        # A product with an image, or whose generated image an editor removed (the library entry
        # stays), is left alone.
        if (
            product is None
            or product.images.exists()
            or MediaImage.objects.filter(title=title, author=data.IMAGE_AUTHOR).exists()
        ):
            continue
        content = placeholder_webp(sku, data.product_image_colour(sku), scale=0.5)
        run.add(
            media.upload_image(
                product,
                file=ImageFile(_named_bytes(content), name=f"demo-{sku.lower()}.webp"),
                title=title,
                licence=licence,
                author=data.IMAGE_AUTHOR,
                alt_text=_text(item.title, _source()),
                ctx=run.ctx,
            )
        )
        row = product.images.get()
        run.files.append(row.image.file.name)
        run.add(media.set_cover(row, automatic=True, ctx=run.ctx))


def _reset_product_images(run: _Run) -> None:
    """Delete the library entries of the generated product images (their products are gone)."""
    images = MediaImage.objects.filter(
        title__startswith=data.PRODUCT_IMAGE_PREFIX, author=data.IMAGE_AUTHOR
    )
    for image in images:
        if not image.product_images.exists():
            run.changes.delete("core.mediaimage", image.title, {})
            image.delete()


# --- Shipping: carriers, then each vendor's zones and methods as a configuration file


def _carriers(run: _Run) -> None:
    for code, labels in data.CARRIERS.items():
        carrier = Carrier.objects.filter(code=code).first()
        if carrier is None:
            carrier = Carrier(code=code)
            run.add(save_config(carrier, ctx=run.ctx))
        _publish_fields(
            carrier.translations.all(),
            CarrierTranslation,
            {"carrier": carrier},
            {"label": labels},
            labels,
        )


def _reset_carriers(run: _Run) -> None:
    for carrier in Carrier.objects.filter(code__in=list(data.CARRIERS)):
        if not ShippingMethod.objects.filter(carrier=carrier).exists():
            run.add(delete_config([carrier], ctx=run.ctx))


def _bands(rows: Iterable[tuple[str, str | None, str]]) -> list[dict[str, Any]]:
    return [
        {"from_kg": low, "to_kg": high, "cost_net": cost, "surcharge_net": "0.00"}
        for low, high, cost in rows
    ]


def shipping_document(spec: data.VendorSeed) -> dict[str, Any]:
    """The vendor's shipping configuration as a file of the SHP.13 format (pure)."""
    treatments = [
        {
            "area": area,
            "mode": "surcharge",
            "surcharge_type": "fixed",
            "surcharge": data.ISLAND_SURCHARGE,
            "extra_days": 2,
        }
        for area in spec.island_areas
    ]
    treatments += [
        {
            "area": area,
            "mode": "quote_only",
            "surcharge_type": "",
            "surcharge": "0.00",
            "extra_days": 0,
        }
        for area in spec.quote_areas
    ]
    treatments += [
        {
            "area": area,
            "mode": "unavailable",
            "surcharge_type": "",
            "surcharge": "0.00",
            "extra_days": 0,
        }
        for area in spec.closed_areas
    ]

    def method(
        zone: str,
        key: str,
        carrier: str,
        level: str,
        days: tuple[int, int],
        bands: list[dict[str, Any]],
        default: bool,
    ) -> dict[str, Any]:
        return {
            "zone_scope": shipping_format.OWN,
            "zone": zone,
            "key": key,
            "carrier": carrier,
            "service_level": level,
            "min_delivery_days": days[0],
            "max_delivery_days": days[1],
            "is_default": default,
            "free_shipping_threshold": data.FREE_SHIPPING_THRESHOLD if key == "standard" else None,
            "tax_treatment": "follows_goods",
            "over_max_weight": "last_band",
            "bands": bands,
            "area_treatments": treatments if zone == "home" else [],
        }

    return {
        "format": shipping_format.FORMAT,
        "version": shipping_format.VERSION,
        "zones": [
            {
                "code": "home",
                "name": f"Domestic ({spec.shipping_country})",
                "priority": 10,
                "countries": [spec.shipping_country],
                "country_groups": [],
                "postcode_patterns": [],
                "states": [],
            },
            {
                "code": "eu",
                "name": "European Union",
                "priority": 1,
                "countries": [],
                "country_groups": ["eu"],
                "postcode_patterns": [],
                "states": [],
            },
        ],
        "methods": [
            method(
                "home",
                "standard",
                "demo-post",
                "standard",
                (2, 4),
                _bands(data.STANDARD_BANDS),
                True,
            ),
            method(
                "home",
                "express",
                "demo-express",
                "express",
                (1, 2),
                _bands(data.EXPRESS_BANDS),
                False,
            ),
            method("eu", "standard", "demo-post", "standard", (4, 8), _bands(data.EU_BANDS), True),
        ],
    }


def _shipping(run: _Run, vendor: Vendor, spec: data.VendorSeed) -> None:
    if ShippingZone.objects.filter(vendor=vendor).exists():
        return
    parsed = shipping_format.parse_json(shipping_document(spec))
    result = import_config(parsed, vendor=vendor, ctx=run.ctx, source="seed")
    if not result.ok:
        problems = [(row.ref, row.errors) for row in result.rows if row.errors]
        raise ValueError(f"the seed shipping file of {spec.slug} is invalid: {problems}")
    run.add(result.changeset)


# --- Images, CMS pages and events


def _images(run: _Run) -> dict[str, MediaImage]:
    licence = ImageLicence.objects.get(code=OWN_WORK_LICENCE)
    found: dict[str, MediaImage] = {}
    for key, (title, colour) in data.IMAGES.items():
        image = MediaImage.objects.filter(title=title).first()
        if image is None:
            content = placeholder_webp(key, colour)
            image = MediaImage(
                title=title,
                licence=licence,
                author=data.IMAGE_AUTHOR,
                file=ImageFile(_named_bytes(content), name=f"demo-{key}.webp"),
            )
            run.add(save_image(image))
            run.files.append(image.file.name)
        found[key] = image
    return found


def _named_bytes(content: bytes) -> io.BytesIO:
    return io.BytesIO(content)


def _publish(page: Any) -> Any:
    page.save_revision().publish()
    page.refresh_from_db()
    return page


def _stripped(value: Any) -> Any:
    """A StreamField's stored value without the block ids, which change on every assignment."""
    if isinstance(value, list):
        return [_stripped(item) for item in value]
    if isinstance(value, dict):
        return {k: _stripped(v) for k, v in value.items() if k != "id"}
    return value


def _set_body(page: Any, body: list[Any]) -> bool:
    """Give `page` the `body` unless it already has it; True when it changed."""
    before = _stripped(page.body.get_prep_value())
    page.body = body
    return bool(_stripped(page.body.get_prep_value()) != before)


def _landing_body(images: dict[str, MediaImage], shop: StandardPage) -> list[Any]:
    """The vendor-recruitment home (CMS.19): English example copy, existing blocks only."""
    apply_url = absolute_url(None, reverse("vendors:apply"))  # a full URL, as the link block asks

    def cta(heading: str, text: str, link: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return ("cta", {"heading": heading, "text": text, "link": link})

    apply = {"page": None, "url": apply_url, "label": data.APPLY_LABEL}
    to_shop = {"page": shop, "url": "", "label": data.SHOP_LABEL}
    heading, text = data.LANDING_HERO
    return [
        (
            "hero",
            {
                "heading": heading,
                "text": text,
                "image": images["home-hero"],
                "alt_text": _text(data.HOME_HERO_ALT, _source()),
                "links": [apply, to_shop],
            },
        ),
        ("paragraph", _text(data.DEMO_NOTICE, _source())),
        ("paragraph", data.LANDING_BENEFITS),
        ("paragraph", data.LANDING_STEPS),
        ("commission_terms", {"heading": data.LANDING_FEES_HEADING}),
        (
            "strip",
            {
                "heading": data.LANDING_QUOTES_HEADING,
                "cards": [
                    ("testimonial", {"quote": quote, "author": author, "role": role})
                    for quote, author, role in data.LANDING_QUOTES
                ],
                "per_view": "2",
            },
        ),
        (
            "faq",
            {
                "heading": data.LANDING_FAQ_HEADING,
                "items": [{"question": q, "answer": a} for q, a in data.LANDING_FAQ],
            },
        ),
        cta(*data.LANDING_CTA, apply),
        cta(*data.LANDING_SHOP_CTA, to_shop),
    ]


def _is_seed_home(page: HomePage, written: list[Any]) -> bool:
    """Whether the whole body of the home is still what the seed wrote: the CMS.1 sample text, an
    empty body, or one of the `written` bodies (the landing, the shop content before CMS.19).
    A hero with the seed's picture is not enough: an editor's translation keeps it."""
    raw = _stripped(page.body.get_prep_value())
    sample = seed_text(page.locale.language_code).home.body
    return raw == [] or raw == [{"type": "paragraph", "value": sample}] or raw in written


def _written_bodies(page: HomePage, shop: StandardPage, landing: list[Any]) -> list[Any]:
    """The bodies the seed itself wrote on the home of `page`'s language."""
    own_shop = shop.get_translation_or_none(page.locale) or shop
    return [
        _stripped(HomePage(body=landing).body.get_prep_value()),
        _stripped(own_shop.body.get_prep_value()),
    ]


def _translation(source: Any, locale: Locale) -> Any:
    existing = source.get_translation_or_none(locale)
    if existing is not None:
        return existing.specific
    return source.copy_for_translation(locale).specific


def _locales() -> dict[str, Locale]:
    return {locale.language_code: locale for locale in Locale.objects.all()}


def _cms(run: _Run, images: dict[str, MediaImage], vendors: list[Vendor]) -> None:
    for line in seed_site().created:
        run.created("cms.page", line)
    for line in sync_default_site():
        run.created("cms.site", line)
    for change in sync_help().changes:  # ARC.36: the help files; rolled back with a dry run
        run.created("cms.helpentry", change.key)
    locales = _locales()
    home = HomePage.objects.get(locale=Locale.get_default(), depth=2)

    how = _standard_page(run, home, locales, images["how-it-works"])
    _standard_page(
        run,
        home,
        locales,
        images["home-hero"],
        data.SHOWCASE,
        lambda language: _showcase_body(language, images),
    )
    for kind, spec in data.LEGAL_PAGES.items():
        _legal_page(run, home, locales, kind, spec)

    terms = [
        Term.objects.get(
            taxonomy__code=data.TAXONOMY_CODE,
            translations__language=_source(),
            translations__slug=_slug_key(node),
        )
        for node in data.TERMS
    ]

    blog, posts = demo_home.seed_blog(run, home, locales, images)

    def shop_body(language: str) -> list[Any]:
        locale = locales[language]
        return demo_home.shop_home_body(
            language,
            images,
            how=how.get_translation_or_none(locale) or how,
            blog=blog.get_translation_or_none(locale) or blog,
            posts=[post.get_translation_or_none(locale) or post for post in posts],
            vendors=vendors,
            term=terms[0],
            notice=_text(data.DEMO_NOTICE, language),
        )

    shop = _standard_page(run, home, locales, images["home-hero"], data.SHOP, shop_body)
    demo_pages.seed_about(run, locales, images)
    contact = _standard_page(
        run, home, locales, images["how-it-works"], demo_pages.CONTACT, demo_pages.contact_body
    )
    demo_home.seed_navigation(run, locales, [("shop", shop), ("blog", blog)], contact)
    _recruitment_home(run, home, images, shop)
    _home_search_description(run, home)


def _home_search_description(run: _Run, home: HomePage) -> None:
    """SEO.18: the source home's meta description when an editor has set none; the aliases take
    it with the publish."""
    home.refresh_from_db()
    if home.search_description.strip():
        return
    home.search_description = data.HOME_SEARCH_DESCRIPTION
    _publish(home)
    run.changes.update(
        "cms.homepage", home.locale.language_code, {}, {"search_description": "seed"}
    )


def _recruitment_home(
    run: _Run, home: HomePage, images: dict[str, MediaImage], shop: StandardPage
) -> None:
    """The source home gets the landing (CMS.19); every other seed home becomes its alias, an
    untranslated copy that shows the English text and is in no `hreflang` (spec 09 fallback)."""
    landing = _landing_body(images, shop)
    changed = _is_seed_home(home, _written_bodies(home, shop, landing)) and _set_body(home, landing)
    if changed:
        _publish(home)  # Wagtail updates the aliases with it
        run.changes.update("cms.homepage", home.locale.language_code, {}, {"body": "landing"})
    aliased = False
    for page in HomePage.objects.filter(depth=2).exclude(pk=home.pk).select_related("locale"):
        if page.alias_of_id == home.pk or not _is_seed_home(
            page, _written_bodies(page, shop, landing)
        ):
            continue
        page.alias_of = home
        page.save(update_fields=["alias_of"])
        aliased = True
        run.changes.update("cms.homepage", page.locale.language_code, {}, {"alias_of": "source"})
    if aliased:
        home.update_aliases()  # Wagtail's own sync, as when an editor publishes the source


def _standard_page(
    run: _Run,
    home: HomePage,
    locales: dict[str, Locale],
    image: MediaImage,
    spec: data.PageSeed = data.HOW_IT_WORKS,
    body: Callable[[str], list[Any]] | None = None,
) -> StandardPage:
    source = _source()
    page = StandardPage.objects.child_of(home).filter(slug=_slug_text(spec.slug, source)).first()

    def default_body(language: str) -> list[Any]:
        faq = _pick(data.HOW_IT_WORKS_FAQ, language)
        return [
            ("paragraph", _text(spec.body, language) + _text(data.DEMO_NOTICE, language)),
            ("faq", {"heading": "", "items": [{"question": q, "answer": a} for q, a in faq]}),
        ]

    make_body = body or default_body
    if page is None:
        page = StandardPage(
            locale=home.locale,
            title=_text(spec.title, source),
            slug=_slug_text(spec.slug, source),
            image=image,
            image_alt_text=_text(data.HOME_HERO_ALT, source),
            noindex=spec.noindex,
            body=make_body(source),
        )
        home.add_child(instance=page)
        page = _publish(page)
        run.created("cms.standardpage", page.url_path)
    for language in _others(spec.title):
        locale = locales.get(language)
        if locale is None or page.get_translation_or_none(locale) is not None:
            continue
        copy = page.copy_for_translation(locale).specific
        copy.title = copy.draft_title = spec.title[language]
        copy.slug = _slug_text(spec.slug, language)
        copy.image_alt_text = _text(data.HOME_HERO_ALT, language)
        copy.noindex = spec.noindex
        copy.body = make_body(language)
        copy = _publish(copy)
        run.created("cms.standardpage", copy.url_path)
    found: StandardPage = page
    return found


def _showcase_body(language: str, images: dict[str, MediaImage]) -> list[Any]:
    """One of every motion block the editor can place (THM.14), with invented content."""
    text = data.SHOWCASE_TEXT
    t = {key: _text(value, language) for key, value in text.items()}
    pictures = [images["home-hero"], images["how-it-works"], images["event-fair"]]
    slide: dict[str, Any] = {"links": [], "image": None, "alt_text": "", "text": ""}
    return [
        ("paragraph", t["intro"] + _text(data.DEMO_NOTICE, language)),
        (
            "hero",
            {
                "heading": t["hero"],
                "text": t["hero_text"],
                "image": images["home-hero"],
                "alt_text": _text(data.HOME_HERO_ALT, language),
                "layout": "slider",
                "slides": [
                    {
                        **slide,
                        "image": images["how-it-works"],
                        "alt_text": t["alt_two"],
                        "heading": t["slide_two"],
                    },
                    {
                        **slide,
                        "image": images["event-fair"],
                        "alt_text": t["alt_three"],
                        "heading": t["slide_three"],
                    },
                ],
                "links": [],
            },
        ),
        ("section_title", {"eyebrow": t["eyebrow"], "title": t["title"], "lead": t["lead"]}),
        (
            "strip",
            {
                "heading": t["strip"],
                "cards": [
                    ("testimonial", {"quote": quote, "author": author, "role": ""})
                    for quote, author in data.SHOWCASE_QUOTES
                ],
                "per_view": "2",
            },
        ),
        (
            "gallery",
            {
                "images": [
                    {
                        "image": picture,
                        "alt_text": t[f"alt_{n}"],
                        "caption": t[f"caption_{n}"],
                        "language": "",
                    }
                    for n, picture in zip(("one", "two", "three"), pictures, strict=True)
                ]
            },
        ),
        ("counter", {"label": t["counter"], "value": 1250, "suffix": "+"}),
        ("progress", {"label": t["progress"], "value": 60, "max": 100}),
        (
            "video_modal",
            {
                "title": t["video"],
                "poster": images["event-workshop"],
                "alt_text": t["alt_video"],
                "url": data.SHOWCASE_VIDEO_URL,
            },
        ),
    ]


def _legal_page(
    run: _Run, home: HomePage, locales: dict[str, Locale], kind: str, spec: data.PageSeed
) -> None:
    source = _source()
    page = LegalPage.objects.child_of(home).filter(slug=_slug_text(spec.slug, source)).first()
    if page is None:
        page = LegalPage(
            locale=home.locale,
            title=_text(spec.title, source),
            slug=_slug_text(spec.slug, source),
            kind=kind,
            effective_date=data.LEGAL_EFFECTIVE,
            body=[("paragraph", _text(spec.body, source))],
        )
        _set_clauses(page, kind, source)
        home.add_child(instance=page)
        page = _publish(page)
        run.created("cms.legalpage", page.url_path)
    elif _set_clauses(page, kind, source) or not page.live:
        was_live = page.live
        _publish(page)
        run.changes.update(
            "cms.legalpage", page.url_path, {"live": was_live}, {"live": True, "version": "new"}
        )
    for language in _others(spec.title):
        locale = locales.get(language)
        if locale is None:
            continue
        existing = page.get_translation_or_none(locale)
        if existing is not None:
            existing = existing.specific
            if _set_clauses(existing, kind, language):
                _publish(existing)
                run.changes.update(
                    "cms.legalpage", existing.url_path, {"onerous_clauses": []}, {"version": "new"}
                )
            elif not existing.live:
                _publish(existing)
                run.changes.update(
                    "cms.legalpage", existing.url_path, {"live": False}, {"live": True}
                )
            continue
        copy = page.copy_for_translation(locale).specific
        copy.title = copy.draft_title = spec.title[language]
        copy.slug = _slug_text(spec.slug, language)
        copy.body = [("paragraph", _text(spec.body, language))]
        _set_clauses(copy, kind, language)
        copy = _publish(copy)
        run.created("cms.legalpage", copy.url_path)


def _set_clauses(page: LegalPage, kind: str, language: str) -> bool:
    """Give the customer Terms of sale page its onerous clauses when it has none (ORD.17).

    True when the page changed: the caller publishes it, which records a new LegalPageVersion.
    A page whose clauses a person already wrote is left alone.
    """
    if kind != "terms":
        return False
    clauses = _pick(data.PLATFORM_TERMS_CLAUSES, language)
    # A translation starts as a copy of the source page, so it holds the source language's list.
    source_clauses = _pick(data.PLATFORM_TERMS_CLAUSES, _source())
    untouched = [[], source_clauses] if language != _source() else [[]]
    if (page.onerous_clauses or []) not in untouched:
        return False
    if page.onerous_clauses == clauses:
        return False
    page.onerous_clauses = list(clauses)
    return True


def _seed_pages(model: Any, slugs: Iterable[str]) -> list[Any]:
    """The seed's pages of `model` (sources and their translations), by the source slugs."""
    sources = model.objects.filter(locale=Locale.get_default(), slug__in=list(slugs))
    keys = list(sources.values_list("translation_key", flat=True))
    return list(model.objects.filter(translation_key__in=keys).order_by("-depth", "-path"))


def _reset_cms(run: _Run) -> None:
    for page in _seed_pages(
        StandardPage,
        [_slug_text(s.slug, _source()) for s in (data.HOW_IT_WORKS, data.SHOWCASE, data.SHOP)],
    ):
        run.changes.delete("cms.standardpage", page.url_path, {})
        page.delete()
    # The Contact page is removed only while it still has the seed's text: an editor's page that
    # happens to use the slug stays.
    for page in _seed_pages(StandardPage, [_slug_text(demo_pages.CONTACT.slug, _source())]):
        if demo_pages.is_seed_contact(page):
            demo_home.remove_contact_entries({page.pk})
            run.changes.delete("cms.standardpage", page.url_path, {})
            page.delete()
    for page in _seed_pages(
        LegalPage, [_slug_text(spec.slug, _source()) for spec in data.LEGAL_PAGES.values()]
    ):
        # Every publish recorded an append-only LegalPageVersion: the page is unpublished.
        if page.live:
            page.unpublish()
            run.changes.update("cms.legalpage", page.url_path, {"live": True}, {"live": False})
    hero_title = data.IMAGES["home-hero"][0]
    heroes = set(MediaImage.objects.filter(title=hero_title).values_list("pk", flat=True))
    for page in HomePage.objects.filter(depth=2).select_related("locale"):
        language = page.locale.language_code
        raw = _stripped(page.body.get_prep_value())
        seeded = (
            bool(raw) and raw[0].get("type") == "hero" and raw[0]["value"].get("image") in heroes
        )
        if page.alias_of_id is not None or seeded:  # back to the CMS.1 sample text
            page.alias_of = None
            page.title = page.draft_title = seed_text(language).home.title
            page.body = [("paragraph", seed_text(language).home.body)]
            _publish(page)
            run.changes.update("cms.homepage", language, {"body": "demo"}, {"body": "sample"})
    for title, _colour in data.IMAGES.values():
        for image in MediaImage.objects.filter(title=title, author=data.IMAGE_AUTHOR):
            run.changes.delete("core.mediaimage", title, {})
            image.delete()


def _events(run: _Run, images: dict[str, MediaImage], vendors: list[Vendor]) -> None:
    run.add(ensure_event_indexes())
    locales = _locales()
    source = _source()
    index = EventIndexPage.objects.filter(locale=Locale.get_default()).first()
    if index is None:  # pragma: no cover - the home's index comes with seed_site
        return
    by_letter = {spec.letter: vendor for spec, vendor in zip(data.VENDORS, vendors, strict=True)}
    image_keys = ("event-fair", "event-sale", "event-workshop")
    for spec, image_key in zip(data.EVENTS, image_keys, strict=True):
        page = EventPage.objects.child_of(index).filter(slug=_slug_text(spec.slug, source)).first()
        if page is None:
            page = EventPage(
                locale=index.locale,
                original_locale=index.locale,
                title=_text(spec.title, source),
                slug=_slug_text(spec.slug, source),
                summary=_text(spec.summary, source),
                vendor=by_letter.get(spec.vendor) if spec.vendor else None,
                event_type=spec.event_type,
                listing_image=images[image_key],
                body=[("paragraph", f"<p>{_text(spec.summary, source)}</p>")],
                **_event_when_where(spec),
            )
            index.add_child(instance=page)
            page = _publish(page)
            run.created("events.eventpage", page.url_path)
        for language in _others(spec.title):
            locale = locales.get(language)
            if locale is None or page.get_translation_or_none(locale) is not None:
                continue
            copy = page.copy_for_translation(locale).specific
            copy.title = copy.draft_title = spec.title[language]
            copy.slug = _slug_text(spec.slug, language)
            copy.summary = _text(spec.summary, language)
            copy.body = [("paragraph", f"<p>{copy.summary}</p>")]
            copy = _publish(copy)
            run.created("events.eventpage", copy.url_path)


def _event_when_where(spec: data.EventSeed) -> dict[str, Any]:
    values: dict[str, Any] = {}
    if spec.days is not None:
        values.update(all_day=True, start_date=spec.days[0], end_date=spec.days[1])
    else:
        values.update(all_day=False, starts_at=spec.start, ends_at=spec.end)
    if spec.online_url:
        values.update(attendance=EventPage.Attendance.ONLINE, online_url=spec.online_url)
    elif spec.venue:
        values.update(attendance=EventPage.Attendance.IN_PERSON, **spec.venue)
    else:
        values.update(attendance="")
    return values


def _reset_events(run: _Run, vendors: list[Vendor]) -> None:
    slugs = [_slug_text(spec.slug, _source()) for spec in data.EVENTS]
    for page in _seed_pages(EventPage, slugs):
        run.changes.delete("events.eventpage", page.url_path, {})
        page.delete()
    for page in EventPage.objects.filter(vendor__in=vendors).order_by("-depth"):
        run.changes.delete("events.eventpage", page.url_path, {})
        page.delete()
