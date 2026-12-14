"""Vendor side of the tax regime change workflow (VEN.11), on top of TAX.2.

TAX.2 (`apps.tax.services`) stores a vendor owner's request (`request_regime_change`) and lets
staff approve or reject it; an approval creates the new `VendorTaxProfile` version through
`configure_vendor_tax_profile`. VEN.11 adds what the vendor needs around it: withdrawing a
pending request before its review. A withdrawal has no tax effect (no profile version, no
change of the declared fiscal regime); it closes the request and frees the vendor's single
pending slot, so the owner can ask again.
"""

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.services import run_mutation
from apps.vendors.engine import VendorAction
from apps.vendors.services import has_vendor_permission

from . import engine
from .models import TaxRegimeChangeRequest
from .services import REQUEST_MODEL, request_snapshot

REGIME_CHANGE_WITHDRAWN = "tax.regime_change.withdrawn"


def withdraw_regime_change(
    request: TaxRegimeChangeRequest,
    user: User,
    *,
    ctx: AuditContext,
    dry_run: bool = False,
) -> ChangeSet:
    """Withdraw a pending request on behalf of `user`, an active owner of its vendor; audited.

    Any owner of the vendor may withdraw it, not only the requester: the request belongs to the
    vendor, as `request_regime_change` requires the same `TAX_REGIME` permission (CORE.2 role
    matrix: vendor staff and platform staff may not). The status is checked on the stored row,
    locked, so a request reviewed meanwhile cannot be withdrawn. Raises
    `engine.RegimeChangeNotAllowed` or `engine.RequestNotPending`, also on dry-run.
    """
    with transaction.atomic():
        current = (
            TaxRegimeChangeRequest.objects.select_for_update(of=("self",))
            .select_related("vendor", "requested_by", "reviewed_by", "profile")
            .get(pk=request.pk)
        )
        if not has_vendor_permission(user, current.vendor, VendorAction.TAX_REGIME):
            raise engine.RegimeChangeNotAllowed(
                f"{user} may not withdraw the tax regime requests of vendor "
                f"{current.vendor.public_id}"
            )
        engine.check_withdrawable(current.status)
        before = request_snapshot(current)
        current.status = engine.WITHDRAWN
        current.withdrawn_by = user
        current.withdrawn_at = timezone.now()
        changeset = ChangeSet()
        changeset.update(REQUEST_MODEL, str(current.public_id), before, request_snapshot(current))

        def apply() -> None:
            current.save(update_fields=["status", "withdrawn_by", "withdrawn_at", "updated_at"])

        run_mutation(changeset, apply, ctx=ctx, action=REGIME_CHANGE_WITHDRAWN, dry_run=dry_run)
    if not dry_run:
        for name in ("status", "withdrawn_by", "withdrawn_at"):
            setattr(request, name, getattr(current, name))
    return changeset
