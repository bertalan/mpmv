"""CAT.16 (slice 1): cross-vendor bundles, catalogue side (spec 03 §3.2, owner refinement of Q-32).

A bundle is a product of kind `bundle` with one `Bundle` row (list price and discount) and
`BundleComponent` rows naming the products it groups, from one or several vendors. Slice 1 stores
and validates only: no price computation, no funding split, no checkout (CAT.17).

The database enforces the shape (positive prices, a discount that is complete and below the list
price, a window that ends after it starts, positive limits, one row per component product, a
bundle that is a `bundle` product, a component that is not the bundle itself). The bundle opt-in
(`CrossVendorConsent.in_bundles`) is versioned in time, so it is checked when a component is
added: `clean`, `bundle_services.add_component` and an insert-only trigger (never on update or
delete), so a later opt-out keeps the rows that exist. The same trigger refuses a component that
is a bundle (no nesting); a trigger on products refuses turning a component into a bundle.
"""

from typing import Any, ClassVar

from django.core.exceptions import ValidationError
from django.db import models
from django.utils.translation import gettext_lazy as _

from apps.core.fields import MoneyField
from apps.core.models import BaseModel
from apps.vendors.scoping import VendorScopedManager
from apps.vendors.services import in_bundles_allowed


class DiscountType(models.TextChoices):
    PERCENT = "percent", _("Percentage of the list price")
    FIXED = "fixed", _("Fixed amount")


def component_error(bundle_vendor_id: int, component_product: Any) -> str:
    """Why `component_product` may not join a bundle of `bundle_vendor_id`; empty when it may.

    Refused: a bundle (no nesting, so no cycle), a product that is not published, a product of a
    vendor that is not active, and another vendor's product unless `in_bundles` is in force.
    What happens to a bundle when a component is later retired or its vendor suspended is
    CAT.17's to decide; slice 1 only checks at add time."""
    if component_product.kind == "bundle":
        return str(_("A bundle cannot contain another bundle."))
    if component_product.status != "published":
        return str(_("Only a published product can be added to a bundle."))
    if component_product.vendor.status != "active":
        return str(_("This product's shop is not active."))
    if component_product.vendor_id == bundle_vendor_id:
        return ""
    if in_bundles_allowed(component_product.vendor):
        return ""
    return str(_("This product's shop has not agreed to bundles."))


class Bundle(BaseModel):
    """List price and discount of a `bundle` product."""

    Discount = DiscountType
    vendor_scope: ClassVar[str] = "product__vendor"
    objects = VendorScopedManager()

    product = models.OneToOneField(
        "catalog.Product",
        on_delete=models.CASCADE,
        related_name="bundle",
        help_text=_("The bundle product these terms belong to. It must be of kind bundle."),
    )
    list_price = MoneyField(
        help_text=_("The price of the whole bundle before any discount, above 0.00. Required.")
    )
    discount_type = models.CharField(
        max_length=8,
        blank=True,
        choices=DiscountType.choices,
        help_text=_("Percentage of the list price or a fixed amount. Leave empty for no discount."),
    )
    discount_value = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
        help_text=_(
            "The percentage (above 0 up to 100) or the amount in EUR (above 0.00, below the "
            "list price). Set together with the discount type."
        ),
    )
    valid_from = models.DateTimeField(
        null=True, blank=True, help_text=_("The discount starts at this time. Empty: no start.")
    )
    valid_to = models.DateTimeField(
        null=True, blank=True, help_text=_("The discount ends at this time. Empty: no end.")
    )
    max_uses = models.PositiveIntegerField(
        null=True, blank=True, help_text=_("Most times the discount can be used in total.")
    )
    max_uses_per_customer = models.PositiveIntegerField(
        null=True, blank=True, help_text=_("Most times one customer can use the discount.")
    )

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.CheckConstraint(
                condition=models.Q(list_price__gt=0),
                name="catalog_bundle_list_price_positive",
                violation_error_message=_("The list price must be above 0.00."),
            ),
            models.CheckConstraint(
                condition=models.Q(discount_type__in=["", *DiscountType.values]),
                name="catalog_bundle_discount_type_valid",
            ),
            models.CheckConstraint(
                condition=(models.Q(discount_type="") & models.Q(discount_value__isnull=True))
                | (
                    ~models.Q(discount_type="")
                    & models.Q(discount_value__isnull=False)
                    & models.Q(discount_value__gt=0)
                ),
                name="catalog_bundle_discount_complete",
                violation_error_message=_(
                    "A discount needs a type and a value above 0; no type means no value."
                ),
            ),
            models.CheckConstraint(
                condition=~models.Q(discount_type="percent") | models.Q(discount_value__lte=100),
                name="catalog_bundle_percent_at_most_100",
                violation_error_message=_("A percentage discount cannot exceed 100."),
            ),
            models.CheckConstraint(
                condition=~models.Q(discount_type="fixed")
                | models.Q(discount_value__lt=models.F("list_price")),
                name="catalog_bundle_fixed_below_list_price",
                violation_error_message=_("A fixed discount must be below the list price."),
            ),
            models.CheckConstraint(
                condition=models.Q(discount_type__gt="")
                | (
                    models.Q(valid_from__isnull=True)
                    & models.Q(valid_to__isnull=True)
                    & models.Q(max_uses__isnull=True)
                    & models.Q(max_uses_per_customer__isnull=True)
                ),
                name="catalog_bundle_window_and_limits_need_discount",
                violation_error_message=_("A window or a usage limit needs a discount."),
            ),
            models.CheckConstraint(
                condition=models.Q(valid_from__isnull=True)
                | models.Q(valid_to__isnull=True)
                | models.Q(valid_to__gt=models.F("valid_from")),
                name="catalog_bundle_window_ends_after_start",
                violation_error_message=_("The discount must end after it starts."),
            ),
            models.CheckConstraint(
                condition=models.Q(max_uses__isnull=True) | models.Q(max_uses__gt=0),
                name="catalog_bundle_max_uses_positive",
                violation_error_message=_("The usage limit must be above 0."),
            ),
            models.CheckConstraint(
                condition=models.Q(max_uses_per_customer__isnull=True)
                | models.Q(max_uses_per_customer__gt=0),
                name="catalog_bundle_max_uses_per_customer_positive",
                violation_error_message=_("The usage limit per customer must be above 0."),
            ),
        ]

    def __str__(self) -> str:
        return f"bundle {self.product_id}"

    def clean(self) -> None:
        if self.product_id is not None and self.product.kind != "bundle":
            raise ValidationError({"product": _("Only a bundle product has bundle terms.")})


class BundleComponent(BaseModel):
    """One product of a bundle with its quantity; the product may belong to another vendor."""

    bundle = models.ForeignKey(
        Bundle,
        on_delete=models.CASCADE,
        related_name="components",
        help_text=_("The bundle this product is part of."),
    )
    product = models.ForeignKey(
        "catalog.Product",
        on_delete=models.PROTECT,
        related_name="in_bundles",
        help_text=_(
            "A product of this shop or of another shop that agreed to bundles. Not the bundle "
            "itself."
        ),
    )
    vendor_scope: ClassVar[str] = "bundle__product__vendor"
    objects = VendorScopedManager()

    quantity = models.PositiveIntegerField(
        default=1, help_text=_("How many units of the product the bundle holds, at least 1.")
    )

    class Meta:
        constraints: ClassVar[list[models.BaseConstraint]] = [
            models.UniqueConstraint(
                fields=["bundle", "product"], name="catalog_bundlecomponent_unique_product"
            ),
            models.CheckConstraint(
                condition=models.Q(quantity__gt=0),
                name="catalog_bundlecomponent_quantity_positive",
                violation_error_message=_("The quantity must be at least 1."),
            ),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product_id}"

    def clean(self) -> None:
        if self.bundle_id is None or self.product_id is None:
            return
        errors: dict[str, str] = {}
        if self.product_id == self.bundle.product_id:
            errors["product"] = str(_("A bundle cannot contain itself."))
        else:
            message = component_error(self.bundle.product.vendor_id, self.product)
            if message and self._state.adding:
                errors["product"] = message
        if errors:
            raise ValidationError(errors)
