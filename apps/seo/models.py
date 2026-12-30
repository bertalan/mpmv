"""The SEO settings of each Wagtail Site (SEO.8 2/2, spec 10, owner decision D-35) and the
consent log (SEO.5, D-10).

The consent log is the proof that a visitor made a choice. One row per decision, never changed
afterwards: a later change of mind is a new row with the same consent id. A row holds what the
law asks of a proof (when, what was granted, which banner text) and nothing that identifies the
visitor: no IP address, no user agent, no account. The consent id is random, made for one browser
and kept in its cookie.
"""

from typing import Any

from django.contrib.postgres.fields import ArrayField
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from wagtail.contrib.settings.models import BaseSiteSetting
from wagtail.images import get_image_model_string
from wagtail.models import Site

from apps.core.models import Versioned, valid_period_check

from . import engine, feed_exclusion_engine


class SeoSettings(BaseSiteSetting):  # type: ignore[misc]  # Wagtail is untyped
    """One row per Wagtail Site. Written only through `services.set_site_indexing` (audited).

    `allow_indexing` is off until staff turn it on, so a new site is noindex. It can only add
    noindex on top of the environment floor (`MPMV_FORCE_NOINDEX`, demo mode): under the floor
    it can be stored off, never on. Do not read it with Wagtail's `for_site`, which creates the
    row on first access, outside the audit trail: use `current`.
    """

    # Editable (Wagtail's is not), so the panel can pick the site.
    site = models.OneToOneField(Site, on_delete=models.CASCADE, verbose_name=_("site"))
    allow_indexing = models.BooleanField(
        _("allow search engines to index this site"),
        default=False,
        help_text=_(
            "Off (the default): search engines are told not to index any page of this site. "
            "On: pages can appear in search results. It has no effect while the server "
            "forces noindex (STAGE or demo)."
        ),
    )

    default_image = models.ForeignKey(
        get_image_model_string(),
        verbose_name=_("default sharing image"),
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
        help_text=_(
            "Shown when a page is shared on social networks and the page has no picture of its "
            "own. If you leave it empty, the platform logo is used."
        ),
    )

    class Meta:
        verbose_name = _("SEO settings")
        verbose_name_plural = _("SEO settings")

    def __str__(self) -> str:
        return f"{self.site.hostname}: indexing {'on' if self.allow_indexing else 'off'}"

    @classmethod
    def current(cls, site: Site) -> "SeoSettings":
        """The settings of `site`, or unsaved defaults: a read never creates the row."""
        found: SeoSettings | None = cls.objects.filter(site=site).first()
        return found if found is not None else cls(site=site)


class ConsentLog(models.Model):
    ACTION_CHOICES = [(a, a) for a in engine.ACTIONS]

    consent_id = models.UUIDField(db_index=True)
    action = models.CharField(max_length=16, choices=ACTION_CHOICES)
    granted = ArrayField(models.CharField(max_length=32), default=list, blank=True)
    banner_version = models.CharField(max_length=20)
    provider = models.CharField(max_length=40)
    language = models.CharField(max_length=8, blank=True)
    decided_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-decided_at", "-id"]

    def __str__(self) -> str:
        return f"{self.consent_id} {self.action} {self.decided_at:%Y-%m-%d}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("A consent log row is never changed; add a new one.")
        super().save(*args, **kwargs)


class FeedPair(Versioned):
    """A (target country, language) pair of the Google feed, with the switch that says whether
    items are published for it (SEO.20). A change is a new row, never an edit (ARC.24 flow in
    `seo.feed_pairs`); the open-ended row is the current one."""

    country = models.CharField(max_length=2)
    language = models.CharField(max_length=16)
    enabled = models.BooleanField(default=False)

    class Meta:
        ordering = ["country", "language", "-valid_from"]
        constraints = [
            valid_period_check("seo_feedpair_valid_to_after_valid_from"),
            models.UniqueConstraint(
                fields=["country", "language"],
                condition=models.Q(valid_to__isnull=True),
                name="seo_feedpair_one_current_version",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.country}/{self.language} ({'on' if self.enabled else 'off'})"


class FeedExclusion(models.Model):
    """A staff rule that keeps a category (and its descendants) or one product out of the Google
    feed (SEO.27). Exactly one of `category` and `product` is set. Written only through
    `services.set_feed_exclusion` and `clear_feed_exclusion` (audited, dry-run)."""

    category = models.OneToOneField(
        "catalog.Category",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
        verbose_name=_("category"),
        help_text=_("The rule applies to this category and every category below it."),
    )
    product = models.OneToOneField(
        "catalog.Product",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="+",
        verbose_name=_("product"),
        help_text=_("The rule applies to this product and replaces the rule of its category."),
    )
    mode = models.CharField(
        _("rule"),
        max_length=16,
        choices=[
            (feed_exclusion_engine.NEVER, _("Never in the Google feed")),
            (feed_exclusion_engine.COUNTRIES, _("Not in these countries")),
            (feed_exclusion_engine.ALLOW, _("Allowed (replaces a rule of the category)")),
        ],
    )
    countries = ArrayField(
        models.CharField(max_length=2),
        blank=True,
        default=list,
        verbose_name=_("countries"),
        help_text=_("Used by 'Not in these countries': the ISO codes, for example DE."),
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("feed exclusion")
        verbose_name_plural = _("feed exclusions")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(category__isnull=False, product__isnull=True)
                    | models.Q(category__isnull=True, product__isnull=False)
                ),
                name="seo_feedexclusion_one_target",
            ),
            models.CheckConstraint(
                condition=models.Q(mode__in=list(feed_exclusion_engine.MODES)),
                name="seo_feedexclusion_mode_known",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.mode}: {self.category_id or self.product_id}"


class MerchantDataSource(models.Model):
    """The Merchant API primary data source of one (country, language) pair (SEO.24): its remote
    name, kept across the pair's versions (a `FeedPair` row is never edited). Written only by
    `merchant_sources` (created when the pair is enabled, deleted when it is disabled)."""

    country = models.CharField(max_length=2)
    language = models.CharField(max_length=16)
    remote_id = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = _("Merchant data source")
        verbose_name_plural = _("Merchant data sources")
        constraints = [
            models.UniqueConstraint(
                fields=["country", "language"], name="seo_merchantdatasource_one_per_pair"
            )
        ]

    def __str__(self) -> str:
        return f"{self.country}/{self.language}"
