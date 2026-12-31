"""Category tree, configurable taxonomies and their terms, brands, and their texts (spec 03 §3.2,
CAT.2).

These are platform data, shared by every vendor (no vendor scope). The platform serves any
market, so taxonomies are data, not code: staff create a taxonomy ("compatibility", "occasion",
"season"...), say whether its terms nest, whether it filters listings and whether its terms get
landing pages, and declare the extra fields of its terms (`term_attributes`, validated by
`engine.term_schema_errors`). Products link to them in `models.Product`.

Trees: categories and terms are treebeard materialized-path nodes (`MP_Node`). Treebeard is
already installed with Wagtail, whose pages use the same structure; a path gives the subtree and
the ancestors with one indexed `LIKE 'prefix%'` or `IN` query, which listings, breadcrumbs and
the derived upper term levels need, and siblings keep a manual order. Terms of every taxonomy
live in one table: each taxonomy's top-level terms are roots of the shared forest, and a child
always belongs to its parent's taxonomy. Move nodes with treebeard (`move`), never by writing
`path`: `Term.move` refuses, like the forms, a place its taxonomy does not allow.

Texts: one `*Translation` row per language (`apps.core.models.TranslationModel`), EN only at
go-live but ready for every language in settings.LANGUAGES. The slug is a URL segment per
language: it is unique among a node's siblings in a language (checked by `clean()`, so by forms
and the admin), and unique per language for taxonomies and brands (database constraints). The
pages and their URLs (`/{taxonomy}/{term}/`, decision D-07) are in `views` and `urls` (CAT.8).

Descriptions: the `description` texts of categories, terms and brands are HTML as staff (or an
import) entered it, stored raw and never sanitized here. Whatever shows them to visitors (the
category, taxonomy and brand pages of CAT.8, CMS rendering) must sanitize them with an allow-list
first; never mark a stored description safe as it is.
"""

from collections.abc import Iterable
from typing import Any, ClassVar

from django.conf import settings
from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils.translation import gettext_lazy as _
from treebeard.mp_tree import MP_Node
from wagtail.models import Collection, Page

from apps.core import translations
from apps.core.fields import CountryField
from apps.core.models import BaseModel, MediaImage, TranslationModel, resolve_translation
from apps.core.translations import Resolved
from apps.vendors.scoping import VendorScopedManager

from . import engine, slugs
from .fields import (
    language_field,
    seo_description_field,
    seo_title_field,
    translation_status_field,
)

url_slug_validator = RegexValidator(
    r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    "Use lower case letters and digits, with single hyphens between words.",
)
code_validator = RegexValidator(
    r"^[a-z][a-z0-9_]*$", "Use lower case letters, digits and _, starting with a letter."
)


def _slug_field() -> models.SlugField[Any, Any]:
    return models.SlugField(
        max_length=200,
        validators=[url_slug_validator],
        help_text=_(
            "The last part of the web address in this language, for example 'summer-bags'. "
            "Required: use lower case letters, digits and single hyphens. It must differ from "
            "the others at the same level."
        ),
    )


def _staff_label(rows: Iterable[TranslationModel], field: str) -> str:
    """The `field` text in the source language, else in the first language: staff labels only.

    Visitors read texts through `resolve_translation` (published only, explicit fallback).
    """
    source = translations.source_language()
    ordered = sorted(rows, key=lambda row: (row.language != source, row.language))
    return str(getattr(ordered[0], field)) if ordered else ""


class UnitPriceBase(models.TextChoices):
    """SEO.28: what the unit price of a category's products is quoted per."""

    ONE_LITRE = "1l", "1 l"
    HUNDRED_ML = "100ml", "100 ml"
    ONE_KG = "1kg", "1 kg"
    HUNDRED_G = "100g", "100 g"


class Category(MP_Node, BaseModel):  # type: ignore[misc,django-manager-missing]  # untyped
    """A node of the product category tree; siblings keep a manual order."""

    unit_price_base = models.CharField(
        "unit price base",
        max_length=5,
        blank=True,
        choices=UnitPriceBase.choices,
        help_text=_(
            "What the unit price of the products in this category is quoted per: 1 l or 100 ml "
            "for liquids, 1 kg or 100 g for solids. Leave it empty for 1 l (volume) or 1 kg "
            "(weight). It applies only to products of this category, not to its subcategories."
        ),
    )

    class Meta:
        ordering = ["path"]
        verbose_name_plural = "categories"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(unit_price_base__in=["", *engine.UNIT_PRICE_BASES]),
                name="catalog_category_unit_price_base_valid",
            )
        ]

    def __str__(self) -> str:
        if self.pk is None:
            return "New category"
        return _staff_label(self.translations.all(), "name") or f"Category {self.pk}"

    def translation(self, language: str) -> "Resolved[CategoryTranslation]":
        """Texts to show in `language`: published, or EN with a fallback flag."""
        return resolve_translation(self.translations.all(), language)


class CategoryTranslation(TranslationModel):
    """A category's name, slug, description and SEO texts in one language."""

    translation_of = "category"
    translated_fields = ("name", "description", "seo_title", "seo_description")

    language = language_field()
    status = translation_status_field()
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="translations")
    name = models.CharField(
        max_length=255,
        help_text=_(
            "The name of the category in this language, for example 'Bags'. Required: without "
            "it the category has no name for buyers."
        ),
    )
    slug = _slug_field()
    description = models.TextField(
        blank=True,
        help_text=_(
            "An introduction shown on the category page, for example what you find in it. "
            "Basic formatting is allowed. Optional."
        ),
    )
    seo_title = seo_title_field()
    seo_description = seo_description_field()

    class Meta(TranslationModel.Meta):
        ordering = ["category", "language"]
        constraints = [
            *TranslationModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["category", "language"], name="catalog_categorytranslation_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} [{self.language}]"

    def clean(self) -> None:
        super().clean()
        try:
            category = self.category
        except Category.DoesNotExist:
            return
        if not category.path or not self.slug:
            return  # not in the tree yet: checked again once placed
        siblings = category.get_siblings().exclude(pk=category.pk)
        taken = CategoryTranslation.objects.filter(
            category__in=siblings, language=self.language, slug=self.slug
        )
        if taken.exists():
            raise ValidationError(
                {"slug": "Another category at this level already uses this slug in this language."}
            )


class Taxonomy(BaseModel):  # type: ignore[django-manager-missing]  # Term is untyped
    """A navigation taxonomy configured by staff, e.g. "compatibility" (maker → model)."""

    code = models.SlugField(
        max_length=64,
        unique=True,
        validators=[code_validator],
        help_text=_(
            "A short fixed name for this set of categories or tags, for example 'season'. "
            "Required: lower case letters, digits and _, starting with a letter. Imports use "
            "it, so do not change it later; buyers never see it."
        ),
    )
    hierarchical = models.BooleanField(
        default=False,
        help_text=_(
            "Tick it if categories or tags in this set can sit inside others, for example "
            "maker and then model. Leave it unticked for a flat list."
        ),
    )
    filterable = models.BooleanField(
        default=True,
        help_text=_("Tick it to let buyers narrow a product list by these categories or tags."),
    )
    has_landing = models.BooleanField(
        "has landing pages",
        default=False,
        help_text=_(
            "Tick it to give each category or tag of this set its own page that buyers can "
            "open and share."
        ),
    )
    term_attributes = models.JSONField(
        default=list,
        blank=True,
        help_text=_(
            "Extra details to record for each category or tag, written as a list, for example "
            '[{"code": "model_year", "kind": "number", "required": false, "label": "Model '
            'year"}]. Leave it empty for none. The kind is one of: text, number, boolean.'
        ),
    )

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "taxonomies"

    def __str__(self) -> str:
        return str(self.code)

    def translation(self, language: str) -> "Resolved[TaxonomyTranslation]":
        return resolve_translation(self.translations.all(), language)

    def clean(self) -> None:
        if self.term_attributes is None:
            self.term_attributes = []
        errors: dict[str, list[str]] = {}
        schema_errors = engine.term_schema_errors(self.term_attributes)
        if schema_errors:
            errors["term_attributes"] = schema_errors
        if (
            not self.hierarchical
            and self.pk is not None
            and Term.objects.filter(taxonomy=self, depth__gt=1).exists()
        ):
            errors["hierarchical"] = [
                "Some terms of this taxonomy have children: move them to the top level first."
            ]
        if errors:
            raise ValidationError(errors)


class TaxonomyTranslation(TranslationModel):
    """A taxonomy's name and URL segment in one language."""

    translation_of = "taxonomy"
    translated_fields = ("name",)

    language = language_field()
    status = translation_status_field()
    taxonomy = models.ForeignKey(Taxonomy, on_delete=models.CASCADE, related_name="translations")
    name = models.CharField(
        max_length=255,
        help_text=_(
            "The name of this set of categories or tags in this language, for example "
            "'Season'. Required: without it the set has no name for buyers."
        ),
    )
    slug = _slug_field()

    class Meta(TranslationModel.Meta):
        ordering = ["taxonomy", "language"]
        constraints = [
            *TranslationModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["taxonomy", "language"], name="catalog_taxonomytranslation_unique"
            ),
            models.UniqueConstraint(
                fields=["language", "slug"],
                name="catalog_taxonomytranslation_slug_unique",
                violation_error_message="Another taxonomy already uses this slug in this language.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} [{self.language}]"

    def clean(self) -> None:
        """The slug is the first segment of the term pages (`/{taxonomy}/{term}/`, D-07): it
        cannot be a language prefix, a catalog segment or the slug of a top-level CMS page."""
        super().clean()
        if not self.slug:
            return
        languages = [str(code) for code, _name in settings.LANGUAGES]
        error = slugs.taxonomy_slug_error(self.slug, languages=languages)
        top_level_pages = Page.objects.filter(depth=CMS_TOP_LEVEL_DEPTH, slug=self.slug)
        if error is None and top_level_pages.exists():
            error = "A CMS page already uses this slug at the top of the site."
        if error is not None:
            raise ValidationError({"slug": error})


# Wagtail's tree root is depth 1 and each language's home page depth 2: top-level pages are 3.
CMS_TOP_LEVEL_DEPTH = 3


class Term(MP_Node, BaseModel):  # type: ignore[misc,django-manager-missing]  # untyped
    """A term of a taxonomy: a tree per taxonomy, flat when the taxonomy is not hierarchical."""

    taxonomy = models.ForeignKey(
        Taxonomy,
        on_delete=models.PROTECT,
        related_name="terms",
        help_text=_(
            "The set of categories or tags this one belongs to, for example 'season'. "
            "Required. It cannot be changed afterwards."
        ),
    )
    attributes = models.JSONField(
        default=dict,
        blank=True,
        help_text=_(
            "The values of the extra details its set asks for, written as code and value, for "
            'example {"model_year": 2020}. Leave it empty if the set asks for none.'
        ),
    )

    class Meta:
        ordering = ["path"]

    def __str__(self) -> str:
        if self.pk is None:
            return "New term"
        name = _staff_label(self.translations.all(), "name") or f"Term {self.pk}"
        return f"{self.taxonomy.code}: {name}"

    def translation(self, language: str) -> "Resolved[TermTranslation]":
        """Texts to show in `language`: published, or EN with a fallback flag."""
        return resolve_translation(self.translations.all(), language)

    def placement_error(self, parent: "Term | None") -> str | None:
        """Why this term cannot be a child of `parent` (None: a top-level term)."""
        return engine.term_placement_error(
            hierarchical=self.taxonomy.hierarchical,
            taxonomy=self.taxonomy_id,
            parent_taxonomy=None if parent is None else parent.taxonomy_id,
        )

    def clean(self) -> None:
        if self.attributes is None:
            self.attributes = {}
        if self.taxonomy_id is None:
            return
        errors: dict[str, list[str]] = {}
        attribute_errors = engine.term_attribute_errors(
            self.taxonomy.term_attributes, self.attributes
        )
        if attribute_errors:
            errors["attributes"] = attribute_errors
        if self.path:
            placement = self.placement_error(self.get_parent())
            if placement:
                errors[NON_FIELD_ERRORS] = [placement]
        if errors:
            raise ValidationError(errors)

    def move(self, target: "Term", pos: str | None = None) -> None:
        """Treebeard's move, refusing (ValidationError) a place the taxonomy does not allow.

        Every move runs through here, the admin form's and a direct call alike. Treebeard's
        child positions end in "-child"; the others (and no position) make a sibling of `target`.
        """
        child = pos is not None and pos.endswith("-child")
        placement = self.placement_error(target if child else target.get_parent())
        if placement:
            raise ValidationError(placement)
        super().move(target, pos)

    def save(self, *args: Any, **kwargs: Any) -> None:
        # Treebeard sets the path before the first save: refuse a child in the wrong place.
        if self._state.adding and self.path:
            placement = self.placement_error(self.get_parent())
            if placement:
                raise ValidationError(placement)
        super().save(*args, **kwargs)


class TermTranslation(TranslationModel):
    """A term's name, slug, description (the SEO intro of its page) and SEO texts."""

    translation_of = "term"
    translated_fields = ("name", "description", "seo_title", "seo_description")

    language = language_field()
    status = translation_status_field()
    term = models.ForeignKey(Term, on_delete=models.CASCADE, related_name="translations")
    name = models.CharField(
        max_length=255,
        help_text=_(
            "The name of the category or tag in this language, for example 'Summer'. "
            "Required: without it it has no name for buyers."
        ),
    )
    slug = _slug_field()
    description = models.TextField(
        blank=True,
        help_text=_(
            "An introduction shown on the page of this category or tag. Basic formatting is "
            "allowed. Optional."
        ),
    )
    seo_title = seo_title_field()
    seo_description = seo_description_field()

    class Meta(TranslationModel.Meta):
        ordering = ["term", "language"]
        constraints = [
            *TranslationModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["term", "language"], name="catalog_termtranslation_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} [{self.language}]"

    def clean(self) -> None:
        super().clean()
        try:
            term = self.term
        except Term.DoesNotExist:
            return
        if not term.path or not self.slug:
            return  # not in the tree yet: checked again once placed
        siblings = term.get_siblings().filter(taxonomy_id=term.taxonomy_id).exclude(pk=term.pk)
        taken = TermTranslation.objects.filter(
            term__in=siblings, language=self.language, slug=self.slug
        )
        if taken.exists():
            raise ValidationError(
                {
                    "slug": "Another term at this level of the taxonomy already uses this slug "
                    "in this language."
                }
            )


class Manufacturer(BaseModel):
    """The company behind one or more brands (CAT.20): legal name, official URL, `sameAs` links
    and country. Shared by all vendors; edited by Catalog staff only."""

    legal_name = models.CharField(
        _("legal name"),
        max_length=255,
        help_text=_(
            "The registered name of the company that makes the products. It is shown on the "
            "brand page and in its structured data. Example: 'Acme Holdings Ltd'."
        ),
    )
    url = models.URLField(
        _("official URL"),
        blank=True,
        max_length=500,
        help_text=_(
            "The company's own website, an https address. It tells search engines which "
            "company this is. Example: https://holdings.example/."
        ),
    )
    same_as = models.JSONField(
        _("sameAs links"),
        default=list,
        blank=True,
        help_text=_(
            "A list of https links to the same company elsewhere: Wikidata, Wikipedia, "
            "official profiles. Search engines use them to recognise the company. "
            'Example: ["https://www.wikidata.org/wiki/Q7"].'
        ),
    )
    country = CountryField(
        _("country"),
        blank=True,
        help_text=_(
            "The country of the registered office. It is part of the structured data. "
            "Example: Italy."
        ),
    )

    class Meta:
        ordering = ["legal_name"]

    def __str__(self) -> str:
        return str(self.legal_name)

    def clean(self) -> None:
        super().clean()
        errors = engine.link_field_errors(self.url, self.same_as)
        if errors:
            raise ValidationError(errors)


class BrandBatch(BaseModel):
    """The new brands one feed or import run brought (CAT.20), proposed and reviewed together.

    One row per run, however many brands: they do not count against the vendor's limit on
    manual proposals. Staff approve or reject the whole run in one step."""

    class Status(models.TextChoices):
        PENDING = "pending", _("Pending review")
        APPROVED = "approved", _("Approved")
        REJECTED = "rejected", _("Rejected")

    vendor_scope: ClassVar[str] = "vendor"
    objects = VendorScopedManager()

    vendor = models.ForeignKey(
        "vendors.Vendor",
        on_delete=models.CASCADE,
        related_name="brand_batches",
        verbose_name=_("vendor"),
        help_text=_(
            "The vendor whose feed or import brought these brands. It lets the review team "
            "ask the right person. Example: the vendor that uploaded the product file."
        ),
    )
    source = models.CharField(
        _("source"),
        max_length=200,
        help_text=_(
            "A short label of the import run. It tells reviewers where the brands come "
            "from. Example: 'spring price list, import of 2026-11-02'."
        ),
    )
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        help_text=_(
            "Where the review stands. Set by the approve and reject actions, never by hand. "
            "Example: Pending review."
        ),
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = _("brand batch")
        verbose_name_plural = _("brand batches")

    def __str__(self) -> str:
        return f"{self.source} ({self.vendor_id})"


class Brand(BaseModel):
    """A brand (`g:brand` in feeds) as a linked entity (CAT.20); its name is the same in every
    language. One shared list for all vendors: a vendor picks any `approved` brand and proposes a
    missing one, which stays `pending` (not public) until Catalog staff approve, reject or merge
    it. Staff edit the shared data; vendors never do."""

    class Status(models.TextChoices):
        APPROVED = "approved", "Approved"
        PENDING = "pending", "Pending review"
        REJECTED = "rejected", "Rejected"

    name = models.CharField(
        _("name"),
        max_length=200,
        help_text=_(
            "The brand as customers know it; it is the same in every language. Names that "
            "differ only in case, accents or punctuation count as duplicates. Example: 'Acme'."
        ),
    )
    # What duplicate detection compares: `engine.brand_name_key(name)`, set by `save()`.
    name_key = models.CharField(max_length=200, blank=True, editable=False, db_index=True)
    status = models.CharField(
        _("status"),
        max_length=16,
        choices=Status.choices,
        default=Status.APPROVED,
        db_index=True,
        help_text=_(
            "Only approved brands have a public page and can be picked by every vendor. "
            "Use the approve, reject and merge actions to review a proposal. "
            "Example: Approved."
        ),
    )
    wikidata_id = models.CharField(
        _("Wikidata item ID"),
        max_length=12,
        blank=True,
        help_text=_(
            "The brand's item on Wikidata. It links the brand to one world-wide identity and "
            "is how duplicates are found. Only the format is checked, nothing is fetched. "
            "Example: Q42."
        ),
    )
    url = models.URLField(
        _("official URL"),
        blank=True,
        max_length=500,
        help_text=_(
            "The brand's own website, an https address. It is linked from the brand page and "
            "given to search engines. Example: https://acme.example/."
        ),
    )
    same_as = models.JSONField(
        _("sameAs links"),
        default=list,
        blank=True,
        help_text=_(
            "A list of https links to the same brand elsewhere: Wikipedia in each language, "
            "official profiles. The Wikidata link is added from the ID above. "
            'Example: ["https://en.wikipedia.org/wiki/Acme"].'
        ),
    )
    logo = models.ForeignKey(
        "core.MediaImage",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        verbose_name=_("logo"),
        help_text=_(
            "The brand logo shown on its page. Upload a new one with the file fields below, "
            "or pick an image from the library that already has its licence and author. "
            "Example: the official logo as PNG or SVG."
        ),
    )
    logo_alt = models.CharField(
        _("logo description"),
        max_length=125,
        blank=True,
        help_text=_(
            "Plain text describing the logo for people who cannot see it. Required with a "
            "logo. Example: 'Acme, an anvil in a red circle'."
        ),
    )
    manufacturer = models.ForeignKey(
        Manufacturer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="brands",
        verbose_name=_("manufacturer"),
        help_text=_(
            "The company that makes the brand's products, when it is not the brand itself. "
            "It is shown on the brand page and in the structured data. "
            "Example: 'Acme Holdings Ltd'."
        ),
    )
    proposed_by = models.ForeignKey(
        "vendors.Vendor",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="proposed_brands",
        verbose_name=_("proposed by"),
        help_text=_(
            "The vendor that suggested this brand. While the brand is pending only this "
            "vendor can use it, and the review team knows whom to ask. Empty for brands "
            "staff created. Example: the vendor that sells it."
        ),
    )
    batch = models.ForeignKey(
        BrandBatch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="brands",
        verbose_name=_("import batch"),
        help_text=_(
            "The import run that brought this brand, when it was not proposed by hand. "
            "Brands of a batch are reviewed together and do not count against the vendor's "
            "limit on manual proposals. Example: 'spring price list'."
        ),
    )

    class Meta:
        ordering = ["name"]
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                Lower("name"),
                name="catalog_brand_name_unique",
                violation_error_message="A brand with this name already exists.",
            ),
            models.UniqueConstraint(
                fields=["wikidata_id"],
                condition=~models.Q(wikidata_id=""),
                name="catalog_brand_wikidata_unique",
                violation_error_message="Another brand has this Wikidata ID.",
            ),
            # Race-safe duplicate detection for proposals (CAT.20). Partial: brands that were
            # approved before the key existed may share one (legacy data is not rewritten), and
            # the services refuse a new duplicate of any brand. A rejected brand keeps its name
            # reserved; proposing it again reopens that row as pending (`brands._candidate`).
            models.UniqueConstraint(
                fields=["name_key"],
                condition=~models.Q(name_key="") & ~models.Q(status="approved"),
                name="catalog_brand_name_key_open_unique",
                violation_error_message="A brand with a very similar name exists.",
            ),
        ]

    def __str__(self) -> str:
        return str(self.name)

    def save(self, *args: Any, **kwargs: Any) -> None:
        self.name_key = engine.brand_name_key(self.name)
        fields = kwargs.get("update_fields")
        if fields is not None and "name" in fields:
            kwargs["update_fields"] = {*fields, "name_key"}
        super().save(*args, **kwargs)

    def clean(self) -> None:
        super().clean()
        errors = engine.link_field_errors(self.url, self.same_as)
        problem = engine.wikidata_id_error(self.wikidata_id)
        if problem:
            errors.setdefault("wikidata_id", []).append(problem)
        others = Brand.objects.exclude(pk=self.pk)
        key = engine.brand_name_key(self.name)
        # Only a new brand or a rename is checked: a legacy brand whose near-duplicate already
        # exists stays editable. No unique constraint on `name_key`, so existing data migrates;
        # imports and proposals (CAT.20 2/3) must call `full_clean()`.
        renamed = (
            self._state.adding or not Brand.objects.filter(pk=self.pk, name=self.name).exists()
        )
        if key and renamed and others.filter(name_key=key).exists():
            errors.setdefault("name", []).append("A brand with a very similar name exists.")
        logo = self.logo if self.logo_id else None
        if logo is not None and not brand_logo_images().filter(pk=logo.pk).exists():
            errors.setdefault("logo", []).append(
                "A brand logo comes from the platform's logos collection: upload it there."
            )
        if logo is not None and (logo.licence_id is None or not logo.author.strip()):
            # CMS.8: an image migrated without its licence or author is not chosen for new content.
            errors.setdefault("logo", []).append(
                "This image has no licence or author yet: classify it in the image library first."
            )
        if self.logo_id and not self.logo_alt.strip():
            errors.setdefault("logo_alt", []).append("Describe the logo for screen readers.")
        if self.wikidata_id and others.filter(wikidata_id=self.wikidata_id).exists():
            errors.setdefault("wikidata_id", []).append("Another brand has this Wikidata ID.")
        if errors:
            raise ValidationError(errors)

    def translation(self, language: str) -> "Resolved[BrandTranslation]":
        """Texts to show in `language`: published, or EN with a fallback flag."""
        return resolve_translation(self.translations.all(), language)


class BrandTranslation(TranslationModel):
    """A brand's slug, description and SEO texts in one language."""

    translation_of = "brand"
    translated_fields = ("description", "seo_title", "seo_description")

    language = language_field()
    status = translation_status_field()
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="translations")
    slug = _slug_field()
    description = models.TextField(
        _("description"),
        blank=True,
        help_text=_(
            "The text on the brand page, in this language only: a language without one shows "
            "no description, never another language's. Basic formatting is kept. "
            "Example: 'Anvils and forging tools made in Bergamo since 1949.'"
        ),
    )
    seo_title = models.CharField(
        _("SEO title"),
        max_length=255,
        blank=True,
        help_text=_(
            "The title search engines show for the brand page. Optional. "
            "Example: 'Acme anvils and forging tools'."
        ),
    )
    seo_description = models.TextField(
        _("SEO description"),
        blank=True,
        help_text=_(
            "The short text search engines show under the title. Example: 'Buy Acme anvils "
            "from independent shops.'"
        ),
    )

    class Meta(TranslationModel.Meta):
        ordering = ["brand", "language"]
        constraints = [
            *TranslationModel.Meta.constraints,
            models.UniqueConstraint(
                fields=["brand", "language"], name="catalog_brandtranslation_unique"
            ),
            models.UniqueConstraint(
                fields=["language", "slug"],
                name="catalog_brandtranslation_slug_unique",
                violation_error_message="Another brand already uses this slug in this language.",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.brand} [{self.language}]"


def brand_logo_images() -> models.QuerySet[MediaImage]:
    """The images a brand logo may be: those in a collection that accepts SVG (the platform
    logos collection, THM.12) or below one, never a vendor's or a page's image."""
    paths = Collection.objects.filter(svg_policy__isnull=False).values_list("path", flat=True)
    condition = models.Q(pk__in=[])
    for path in paths:
        condition |= models.Q(collection__path__startswith=path)
    images: models.QuerySet[MediaImage] = MediaImage.objects.filter(condition)
    return images
