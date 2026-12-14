"""Trust rules and the vendor trust snapshots (TRU.1, spec 16 §16.4).

`TrustRules` is versioned configuration like `CommissionRule`: a change is a new row valid from a
date, and a database trigger refuses any edit or delete (only closing `valid_to` once). A
`VendorTrustSnapshot` is the stored result of `engine.compute_vendor_trust`, append-only with a
database trigger, and keeps the `rules_version` it was computed with so staff can explain any
result later (§16.5 point 7).
"""

from typing import Any, ClassVar

from django.conf import settings
from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import RangeOperators
from django.db import models
from django.db.models.functions import Length
from django.db.models.lookups import GreaterThanOrEqual, LessThanOrEqual

from apps.catalog.models import Product
from apps.core.fields import LanguageField
from apps.core.models import BaseModel, TsTzRange, Versioned, valid_period_check
from apps.vendors.models import Vendor
from apps.vendors.scoping import VendorScopedManager

from . import engine


class TrustRules(Versioned):
    """One version of the trust thresholds, valid over `[valid_from, valid_to)`.

    `params` holds the `engine.TrustRulesData` fields other than the version (decimals as
    strings); a missing name takes the spec default. Written only by `services.add_trust_rules`.
    """

    version = models.PositiveIntegerField(
        unique=True, editable=False, help_text="Counts up from 1."
    )
    params = models.JSONField(
        default=dict, help_text="Thresholds and tiers; see the trust rules page."
    )
    note = models.CharField(max_length=200, blank=True, help_text="Why the rules changed.")

    class Meta:
        ordering = ["-version"]
        verbose_name_plural = "trust rules"
        constraints = [
            valid_period_check("trust_trustrules_valid_to_after_valid_from"),
            ExclusionConstraint(
                name="trust_trustrules_no_overlap",
                expressions=[(TsTzRange("valid_from", "valid_to"), RangeOperators.OVERLAPS)],
                violation_error_message="Trust rules periods must not overlap.",
            ),
        ]

    def __str__(self) -> str:
        return f"Trust rules v{self.version} from {self.valid_from:%Y-%m-%d}"

    def to_data(self) -> engine.TrustRulesData:
        return engine.rules_from_params(self.version, self.params)


class VendorTrustSnapshot(BaseModel):
    """The trust result of one vendor at `as_of`, computed under `rules` (never edited).

    `badges` is `BadgeResult.to_json()` per badge: the earned flag, tier, the figures and, for
    a missing badge, the reason. Public pages read only the latest snapshot of a vendor.
    """

    vendor_scope: ClassVar[str] = "vendor"
    objects = VendorScopedManager()

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="trust_snapshots")
    as_of = models.DateTimeField()
    rules = models.ForeignKey(TrustRules, on_delete=models.PROTECT, related_name="snapshots")
    rules_version = models.PositiveIntegerField(
        help_text="Kept apart from the rules row so the result stays explainable."
    )
    metrics = models.JSONField(default=dict)
    badges = models.JSONField(default=list)

    class Meta:
        ordering = ["-as_of", "-id"]
        indexes = [models.Index(fields=["vendor", "-as_of"], name="trust_snapshot_vendor_asof")]

    def __str__(self) -> str:
        return f"{self.vendor} trust at {self.as_of:%Y-%m-%d} (rules v{self.rules_version})"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise PermissionError("VendorTrustSnapshot is append-only")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise PermissionError("VendorTrustSnapshot is append-only")


class ReviewState(models.TextChoices):
    PENDING_CHECK = "pending_check"
    PUBLISHED = "published"
    HELD = "held"
    REMOVED = "removed"
    WITHDRAWN = "withdrawn"


class ReviewOrigin(models.TextChoices):
    MPMV_VERIFIED = "mpmv_verified"
    SUPPLIER_IMPORT = "supplier_import"


class ProductReview(BaseModel):
    """A buyer's review of one delivered order line's product (CMS.6, spec 16 §16.3).

    Verified purchase only: a `mpmv_verified` row always has its order line, and the line is
    never reused (one review per line). The link to the order is a lazy reference
    (`orders.OrderLine`), so this module imports no order code (import contract); the delivered
    check is `services.submit_review`. The order record outlives the account (D-29), hence
    PROTECT, and `reviewer` is SET_NULL (erasure keeps the review as "Verified customer").
    Moderation (`state`) is TRU.4; supplier-imported rows (ING.11) come in a later slice.
    """

    vendor_scope: ClassVar[str] = "vendor"
    objects = VendorScopedManager()

    vendor = models.ForeignKey(Vendor, on_delete=models.PROTECT, related_name="product_reviews")
    order_line = models.ForeignKey(
        "orders.OrderLine",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="product_reviews",
        help_text="The delivered line this review is about; required unless imported.",
    )
    product = models.ForeignKey(
        Product,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviews",
        help_text="Copied from the line at submission, for the product page.",
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="product_reviews",
        help_text="Empty for a guest buyer, or after an account erasure.",
    )
    rating = models.PositiveSmallIntegerField(help_text="1 to 5 whole stars.")
    body = models.TextField(blank=True, help_text="Optional plain text, 20 to 2,000 characters.")
    language = LanguageField(help_text="Detected, editable by the author.")
    state = models.CharField(
        max_length=16, choices=ReviewState.choices, default=ReviewState.PENDING_CHECK
    )
    origin = models.CharField(
        max_length=16, choices=ReviewOrigin.choices, default=ReviewOrigin.MPMV_VERIFIED
    )
    business_purchase = models.BooleanField(
        default=False, help_text="The order's buyer was a business: shown as 'Business purchase'."
    )
    order_refunded = models.BooleanField(default=False, help_text="Internal flag, never shown.")
    published_at = models.DateTimeField(null=True, blank=True)
    edited_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["product", "state"], name="trust_prodreview_product")]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rating__gte=1, rating__lte=5),
                name="trust_productreview_rating_1_5",
            ),
            models.UniqueConstraint(
                fields=["order_line"], name="trust_productreview_one_per_order_line"
            ),
            models.CheckConstraint(
                condition=~models.Q(origin="mpmv_verified") | models.Q(order_line__isnull=False),
                name="trust_productreview_verified_has_line",
            ),
            models.CheckConstraint(
                condition=models.Q(body="")
                | (GreaterThanOrEqual(Length("body"), 20) & LessThanOrEqual(Length("body"), 2000)),
                name="trust_productreview_body_20_2000",
            ),
            models.CheckConstraint(
                condition=~models.Q(state="published") | models.Q(published_at__isnull=False),
                name="trust_productreview_published_has_date",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.rating} stars ({self.state}) for {self.product_id}"
