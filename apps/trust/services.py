"""Trust rules and snapshots (TRU.1): staff-edited, versioned, audited rules and the append-only
snapshot of a computed result. Building the inputs from orders and the refresh task are TRU.2.
"""

import datetime as dt
from collections.abc import Iterable, Mapping
from typing import Any

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.services import run_mutation
from apps.core.validity import NoValidRow, next_start_error, pick_valid
from apps.orders.models import CustomerTaxStatus, OrderLine
from apps.vendors.models import Vendor

from . import engine
from .models import ProductReview, ReviewOrigin, ReviewState, TrustRules, VendorTrustSnapshot

TRUST_RULES_MODEL = "trust.trustrules"
SNAPSHOT_MODEL = "trust.vendortrustsnapshot"
PRODUCT_REVIEW_MODEL = "trust.productreview"
REVIEW_SUBMITTED = "trust.review_submitted"
RULES_CHANGED = "trust.rules_changed"
BACKDATE_TOLERANCE = dt.timedelta(minutes=1)  # a caller's "now" computed a moment earlier

__all__ = [
    "REVIEW_SUBMITTED",
    "RULES_CHANGED",
    "NoValidRow",
    "ReviewNotAllowed",
    "add_trust_rules",
    "ensure_default_rules",
    "latest_snapshot",
    "record_snapshot",
    "rules_data",
    "rules_in_force",
    "submit_review",
]


def rules_snapshot(rules: TrustRules) -> dict[str, Any]:
    return {
        "version": rules.version,
        "params": rules.params,
        "note": rules.note,
        "valid_from": rules.valid_from,
        "valid_to": rules.valid_to,
    }


def rules_data(rules: TrustRules) -> engine.TrustRulesData:
    """The thresholds the engine takes."""
    return rules.to_data()


def rules_in_force(*, at: dt.datetime | None = None) -> TrustRules:
    """The rules valid at `at` (now by default). Raises `NoValidRow`: never a silent default."""
    return pick_valid(TrustRules.objects.all(), at or timezone.now(), what="trust rules")


def add_trust_rules(
    params: Mapping[str, Any],
    *,
    valid_from: dt.datetime,
    ctx: AuditContext,
    note: str = "",
    dry_run: bool = False,
    impact_inputs: Iterable[engine.VendorTrustInputs] | None = None,
) -> ChangeSet:
    """Add a rules version from `valid_from`, closing the open one; the version counts up.

    Existing rows are never edited: a snapshot keeps the version it was computed with. Raises
    `ValidationError` for unknown or invalid thresholds, or a start in the past or not after the
    latest version. With `impact_inputs` (one `VendorTrustInputs` per vendor, built by TRU.2),
    the new row's change carries `vendors_checked` and `vendors_changed`: how many vendors'
    badges or tiers would differ under the new thresholds, so staff see the effect in the dry
    run before they confirm.
    """
    if valid_from < timezone.now() - BACKDATE_TOLERANCE:
        raise ValidationError({"valid_from": "Trust rules cannot start in the past."})
    note = note.strip()
    with transaction.atomic():
        latest = TrustRules.objects.select_for_update().order_by("-version").first()
        version = 1 if latest is None else latest.version + 1
        try:
            new_data = engine.rules_from_params(version, params)
        except ValueError as exc:
            raise ValidationError({"params": str(exc)}) from None
        errors = engine.rules_errors(new_data)
        if errors:
            raise ValidationError({"params": [f"{k}: {v}" for k, v in errors.items()]})
        error = next_start_error(valid_from, latest)
        if error is not None:
            raise ValidationError({"valid_from": error})
        new = TrustRules(
            version=version,
            params=engine.rules_to_params(new_data),
            note=note,
            valid_from=valid_from,
        )
        changeset = ChangeSet()
        closing = latest if latest is not None and latest.valid_to is None else None
        if closing is not None:
            before = rules_snapshot(closing)
            changeset.update(
                TRUST_RULES_MODEL,
                str(closing.public_id),
                before,
                {**before, "valid_to": valid_from},
            )
        after = rules_snapshot(new)
        if impact_inputs is not None:
            after.update(_impact(impact_inputs, latest, new_data))
        changeset.create(
            TRUST_RULES_MODEL,
            str(new.public_id),
            after,
            supersedes=rules_snapshot(latest) if latest is not None else None,
        )

        def apply() -> None:
            try:
                with transaction.atomic():
                    if closing is not None:
                        closing.valid_to = valid_from
                        closing.save(update_fields=["valid_to", "updated_at"])
                    new.save()
            except IntegrityError:
                raise ValidationError(
                    {"valid_from": "Other trust rules were added at the same time."}
                ) from None

        return run_mutation(changeset, apply, ctx=ctx, action=RULES_CHANGED, dry_run=dry_run)


def _impact(
    inputs: Iterable[engine.VendorTrustInputs],
    current: TrustRules | None,
    new: engine.TrustRulesData,
) -> dict[str, int]:
    checked = changed = 0
    old = current.to_data() if current is not None else None
    for data in inputs:
        checked += 1
        after = engine.compute_vendor_trust(data, new)
        if old is None:
            changed += any(b.earned for b in after.badges)
            continue
        before = engine.compute_vendor_trust(data, old)
        changed += _outcome(before) != _outcome(after)
    return {"vendors_checked": checked, "vendors_changed": changed}


def _outcome(result: engine.VendorTrustResult) -> list[tuple[int, bool, int | None]]:
    return [(b.number, b.earned, b.tier) for b in result.badges]


def ensure_default_rules(*, ctx: AuditContext, dry_run: bool = False) -> ChangeSet:
    """Create version 1 with the spec defaults when no version exists yet (setup, seed)."""
    if TrustRules.objects.exists():
        return ChangeSet()
    return add_trust_rules(
        engine.rules_to_params(engine.TrustRulesData(version=1)),
        valid_from=timezone.now(),
        note="Default thresholds (spec 16 §16.4)",
        ctx=ctx,
        dry_run=dry_run,
    )


def record_snapshot(
    vendor: Vendor,
    result: engine.VendorTrustResult,
    *,
    dry_run: bool = False,
) -> ChangeSet:
    """Append the snapshot of `result` for `vendor`, with the rules row of its version.

    Always appends; deciding whether anything changed is the refresh task's job (TRU.2).
    """
    rules = TrustRules.objects.get(version=result.rules_version)
    snapshot = VendorTrustSnapshot(
        vendor=vendor,
        as_of=result.as_of,
        rules=rules,
        rules_version=result.rules_version,
        metrics=result.metrics,
        badges=[b.to_json() for b in result.badges],
    )
    changeset = ChangeSet()
    changeset.create(
        SNAPSHOT_MODEL,
        str(snapshot.public_id),
        {
            "vendor": str(vendor.public_id),
            "as_of": snapshot.as_of,
            "rules_version": snapshot.rules_version,
            "earned": [b.number for b in result.badges if b.earned],
        },
    )
    if not dry_run:
        snapshot.save()
    return changeset


def latest_snapshot(vendor: Vendor) -> VendorTrustSnapshot | None:
    """The newest snapshot of `vendor`: the only one the public pages read."""
    return VendorTrustSnapshot.objects.filter(vendor=vendor).order_by("-as_of", "-id").first()


class ReviewNotAllowed(ValidationError):
    """The author may not review this line (`reason` is an `engine` code, never free text)."""

    def __init__(self, reason: str) -> None:
        super().__init__({"order_line": reason}, code=reason)
        self.reason = reason


def submit_review(
    order_line: OrderLine,
    *,
    reviewer: Any | None,
    rating: int,
    body: str = "",
    language: str,
    ctx: AuditContext,
    guest_link_verified: bool = False,
    now: dt.datetime | None = None,
    dry_run: bool = False,
) -> ChangeSet:
    """Store a verified-purchase review of `order_line`, waiting for the automatic checks.

    The only way to create a `mpmv_verified` review (spec 16 §16.3): the line's vendor order
    must be delivered, `reviewer` must be the buyer of the order, the line must have no review
    and the 90 day window must be open. A guest order has no account, so it takes
    `reviewer=None` only with `guest_link_verified=True`, which the caller (TRU.3, the signed
    single-use link) sets after checking the token: never from a form field. The review starts
    `pending_check`: publishing is TRU.4, and there is no way to publish selectively here.

    The audit entry holds ids, rating and text length, never the text or the account: the log
    is append-only while the author may erase the text and the account (§16.3, CMP.4).
    Raises `ReviewNotAllowed` or `ValidationError` for bad rating, text or language.
    """
    when = now or timezone.now()
    vendor_order = order_line.vendor_order
    order = vendor_order.order
    if reviewer is None:
        buyer_is_author = order.customer_id is None and guest_link_verified
    else:
        buyer_is_author = order.customer_id is not None and order.customer_id == reviewer.pk
    with transaction.atomic():
        OrderLine.objects.select_for_update().get(pk=order_line.pk)  # serialises two submissions
        eligibility = engine.may_review(
            vendor_order_state=vendor_order.state,
            delivered_at=vendor_order.delivered_at,
            now=when,
            buyer_is_author=buyer_is_author,
            already_reviewed=ProductReview.objects.filter(order_line=order_line).exists(),
        )
        if not eligibility.allowed:
            raise ReviewNotAllowed(eligibility.reason)
        review = ProductReview(
            vendor=vendor_order.vendor,
            order_line=order_line,
            product=order_line.product,
            reviewer=reviewer,
            rating=rating,
            body=body.strip(),
            language=language,
            state=ReviewState.PENDING_CHECK,
            origin=ReviewOrigin.MPMV_VERIFIED,
            business_purchase=order.customer_tax_status == CustomerTaxStatus.B2B,
        )
        review.full_clean(exclude=["order_line", "vendor", "product", "reviewer"])
        changeset = ChangeSet()
        changeset.create(
            PRODUCT_REVIEW_MODEL,
            str(review.public_id),
            {
                "vendor": str(review.vendor.public_id),
                "order_line": str(order_line.public_id),
                "rating": review.rating,
                "body_length": len(review.body),
                "language": review.language,
                "state": review.state,
                "origin": review.origin,
                "business_purchase": review.business_purchase,
            },
        )

        def apply() -> None:
            try:
                with transaction.atomic():
                    review.save()
            except IntegrityError:
                raise ReviewNotAllowed(engine.ALREADY_REVIEWED) from None

        return run_mutation(changeset, apply, ctx=ctx, action=REVIEW_SUBMITTED, dry_run=dry_run)
