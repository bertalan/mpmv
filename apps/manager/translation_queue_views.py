"""Manager platform space: the translation queue for staff (I18N.4, first slice).

A read-only list of the product texts that are not in the source language and still need work:
rows left as machine drafts ("needs review") or made from an older source text ("outdated").
Staff narrow it by language, shop and status; each row links to the product page. The AI draft
part of I18N.4 waits for the enrichment providers (ING.14). Same roles as the product list
(CAT.11): Catalogue and moderation, Support and the platform owner read; Finance and a shop
member get 404 (the section is not in their row). The rows come from the vendor-scoped manager.
"""

from collections.abc import Sequence
from typing import Any, Final

from django.db.models import OuterRef, Q, QuerySet, Subquery
from django.urls import reverse
from django.utils.html import format_html
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from apps.catalog.models import ProductTranslation
from apps.core import translations
from apps.core.i18n import configured_languages
from apps.core.models import TranslationStatus
from apps.vendors.models import Vendor

from .lists import Column, ListFilter, ManagerListView

SECTION: Final = "platform.translations"  # a row of roles.MATRIX
NEEDS_WORK: Final = "needs_work"  # the default: drafts and outdated texts
STALE: Final = "stale"


def _stale() -> Q:
    """The row was made from another source text than the product's current one."""
    source = ProductTranslation.objects.filter(
        product=OuterRef("product"), language=translations.source_language()
    ).values("source_hash")[:1]
    return ~Q(source_hash=Subquery(source))


class StatusFilter(ListFilter):
    """`machine`, `reviewed`, `published` or `stale`; empty (or unknown) is the whole queue."""

    def apply[M: Any](self, rows: QuerySet[M], value: str) -> QuerySet[M]:
        if value == STALE:
            return rows.filter(_stale())
        if value in {key for key, _label in self.choices}:
            return rows.filter(status=value)
        return rows.filter(Q(status=TranslationStatus.MACHINE) | _stale())


def _product_cell(row: ProductTranslation) -> Any:
    url = reverse("manager:platform:catalog_product", args=[row.product.public_id])
    return format_html('<a href="{}">{}</a>', url, row.title or row.product.sku)


def _status_cell(row: ProductTranslation) -> str:
    return str(TranslationStatus(row.status).label)


class TranslationQueue(ManagerListView):
    section = SECTION
    template_name = "manager/platform/translation_queue.html"
    paginate_by = 25
    columns = (
        Column(gettext_lazy("Product"), _product_cell),
        Column(gettext_lazy("SKU"), lambda t: t.product.sku),
        Column(gettext_lazy("Shop"), lambda t: t.product.vendor.display_name),
        Column(gettext_lazy("Language"), lambda t: t.language),
        Column(gettext_lazy("Status"), _status_cell),
    )

    def get_filters(self) -> Sequence[ListFilter]:
        if not hasattr(self, "_filters"):
            self._filters = self._build_filters()
        return self._filters

    def _build_filters(self) -> Sequence[ListFilter]:
        vendors = tuple(
            (str(public_id), name)
            for public_id, name in Vendor.objects.for_actor(self.manager.user)
            .order_by("display_name")
            .values_list("public_id", "display_name")
        )
        languages = tuple(
            (code, code)
            for code in configured_languages()
            if code != translations.source_language()
        )
        statuses = (
            (STALE, str(_("Outdated"))),
            *((str(v), str(label)) for v, label in TranslationStatus.choices),
        )
        return (
            ListFilter("language", gettext_lazy("Language"), languages, lookup="language"),
            ListFilter(
                "vendor", gettext_lazy("Shop"), vendors, lookup="product__vendor__public_id"
            ),
            StatusFilter("status", gettext_lazy("Status"), statuses, lookup="status"),
        )

    def get_queryset(self) -> QuerySet[ProductTranslation]:
        return (
            ProductTranslation.objects.exclude(language=translations.source_language())
            .select_related("product", "product__vendor")
            .order_by("product__created_at", "product_id", "language")
        )

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        context = super().get_context_data(**kwargs)
        context["title"] = _("Translation queue")
        return context
