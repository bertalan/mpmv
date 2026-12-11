"""VEN.11: a vendor owner withdraws its pending tax regime change request (TAX.2 workflow).

A withdrawal closes the request without a review and without any tax effect: no profile
version, no change of the declared fiscal regime. It is audited, frees the vendor's single
pending slot, and a withdrawn request can no longer be reviewed.
"""

from typing import Any

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.tests.factories import UserFactory
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.tax import engine, services
from apps.tax.models import TaxRegimeChangeRequest, VendorTaxProfile
from apps.tax.regime_requests import REGIME_CHANGE_WITHDRAWN, withdraw_regime_change
from apps.tax.tests.factories import TaxRegimeChangeRequestFactory
from apps.vendors.models import Vendor, VendorMember
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_id=1, actor_label="user:owner", source="vendor", ip="127.0.0.1")
STAFF_CTX = AuditContext(actor_id=2, actor_label="staff:ops", source="admin", ip="127.0.0.1")


def owner_of(vendor: Vendor) -> User:
    member: VendorMember = VendorMemberFactory.create(vendor=vendor)
    return member.user


def reviewer() -> User:
    user: User = UserFactory.create(staff=True, permissions=[services.REVIEW_PERMISSION])
    return user


def submitted(vendor: Vendor, **values: Any) -> TaxRegimeChangeRequest:
    values.setdefault("requested_by", owner_of(vendor))
    request: TaxRegimeChangeRequest = TaxRegimeChangeRequestFactory.build(vendor=vendor, **values)
    services.request_regime_change(request, ctx=CTX)
    return TaxRegimeChangeRequest.objects.get(pk=request.pk)


def test_the_requester_withdraws_a_pending_request_and_it_is_audited() -> None:
    vendor = VendorFactory.create(fiscal_regime="RF01")
    request = submitted(vendor)

    changeset = withdraw_regime_change(request, request.requested_by, ctx=CTX)

    stored = TaxRegimeChangeRequest.objects.get()
    assert stored.status == engine.WITHDRAWN
    assert stored.withdrawn_by == request.requested_by
    assert stored.withdrawn_at is not None
    assert stored.reviewed_by is None
    assert stored.profile is None
    assert request.status == engine.WITHDRAWN  # the caller's object follows the stored row
    assert changeset.summary() == {"create": 0, "update": 1, "delete": 0}
    assert REGIME_CHANGE_WITHDRAWN == "tax.regime_change.withdrawn"
    entry = AuditLog.objects.get(action=REGIME_CHANGE_WITHDRAWN)
    assert entry.target_key == str(stored.public_id)
    assert entry.vendor_key == str(vendor.public_id)
    assert entry.before is not None
    assert entry.after is not None
    assert entry.before["status"] == "pending"
    assert entry.after["status"] == "withdrawn"
    assert entry.after["withdrawn_by"] == str(request.requested_by.public_id)


def test_a_withdrawal_has_no_tax_effect() -> None:
    vendor = VendorFactory.create(fiscal_regime="RF01")
    request = submitted(
        vendor,
        regime=engine.EXEMPT,
        exempt_reason="flat_rate_forfettario",
        oss_registered_since=None,
    )
    withdraw_regime_change(request, request.requested_by, ctx=CTX)
    vendor.refresh_from_db()
    assert vendor.fiscal_regime == "RF01"
    assert VendorTaxProfile.objects.count() == 0


def test_a_dry_run_withdrawal_writes_nothing() -> None:
    request = submitted(VendorFactory.create(fiscal_regime="RF01"))
    changeset = withdraw_regime_change(request, request.requested_by, ctx=CTX, dry_run=True)
    assert changeset.summary()["update"] == 1
    assert TaxRegimeChangeRequest.objects.get().status == engine.PENDING
    assert request.status == engine.PENDING
    assert not AuditLog.objects.filter(action=REGIME_CHANGE_WITHDRAWN).exists()


def test_another_owner_of_the_vendor_may_withdraw() -> None:
    vendor = VendorFactory.create(fiscal_regime="RF01")
    request = submitted(vendor)
    other_owner = owner_of(vendor)
    withdraw_regime_change(request, other_owner, ctx=CTX)
    stored = TaxRegimeChangeRequest.objects.get()
    assert stored.status == engine.WITHDRAWN
    assert stored.withdrawn_by == other_owner


def test_vendor_staff_outsiders_and_platform_staff_cannot_withdraw() -> None:
    vendor = VendorFactory.create(fiscal_regime="RF01")
    request = submitted(vendor)
    staff_member = VendorMemberFactory.create(vendor=vendor, role=VendorMember.Role.STAFF).user
    outsider = owner_of(VendorFactory.create())
    inactive = owner_of(vendor)
    User.objects.filter(pk=inactive.pk).update(is_active=False)
    inactive.refresh_from_db()
    for user in (staff_member, outsider, inactive, reviewer()):
        with pytest.raises(engine.RegimeChangeNotAllowed):
            withdraw_regime_change(request, user, ctx=CTX)
    assert TaxRegimeChangeRequest.objects.get().status == engine.PENDING


@pytest.mark.parametrize("trait", ["approved", "rejected"])
def test_a_reviewed_request_cannot_be_withdrawn(trait: str) -> None:
    request = TaxRegimeChangeRequestFactory.create(**{trait: True})
    with pytest.raises(engine.RequestNotPending):
        withdraw_regime_change(request, request.requested_by, ctx=CTX)
    assert TaxRegimeChangeRequest.objects.get().status == trait


def test_a_withdrawn_request_cannot_be_withdrawn_again_or_reviewed() -> None:
    request = submitted(VendorFactory.create(fiscal_regime="RF01"))
    withdraw_regime_change(request, request.requested_by, ctx=CTX)
    with pytest.raises(engine.RequestNotPending):
        withdraw_regime_change(request, request.requested_by, ctx=CTX)
    with pytest.raises(engine.RequestNotPending):
        services.approve_regime_change(request, reviewer(), ctx=STAFF_CTX)
    with pytest.raises(engine.RequestNotPending):
        services.reject_regime_change(request, reviewer(), reason="Too late.", ctx=STAFF_CTX)
    assert VendorTaxProfile.objects.count() == 0


def test_the_withdrawal_checks_the_stored_status_not_the_callers_copy() -> None:
    request = submitted(VendorFactory.create(fiscal_regime="RF01"))
    stale = TaxRegimeChangeRequest.objects.get(pk=request.pk)
    services.reject_regime_change(request, reviewer(), reason="Missing proof.", ctx=STAFF_CTX)
    with pytest.raises(engine.RequestNotPending):
        withdraw_regime_change(stale, stale.requested_by, ctx=CTX)
    assert TaxRegimeChangeRequest.objects.get().status == engine.REJECTED


def test_after_a_withdrawal_the_vendor_can_request_again() -> None:
    vendor = VendorFactory.create(fiscal_regime="RF01")
    request = submitted(vendor)
    withdraw_regime_change(request, request.requested_by, ctx=CTX)
    again = submitted(vendor, regime="domestic_only", oss_registered_since=None)
    assert again.status == engine.PENDING
    assert again.withdrawn_by is None
    assert again.withdrawn_at is None


def test_a_new_request_carries_no_withdrawal_set_by_the_caller() -> None:
    vendor = VendorFactory.create(fiscal_regime="RF01")
    owner = owner_of(vendor)
    request = submitted(vendor, requested_by=owner, withdrawn_by=owner, withdrawn_at=timezone.now())
    assert request.status == engine.PENDING
    assert request.withdrawn_by is None
    assert request.withdrawn_at is None


def test_the_database_ties_the_withdrawal_fields_to_the_status() -> None:
    request = TaxRegimeChangeRequestFactory.create()
    owner = request.requested_by
    now = timezone.now()
    staff = UserFactory.create(staff=True)
    broken: list[dict[str, Any]] = [
        {"status": engine.WITHDRAWN},  # no withdrawer
        {"status": engine.WITHDRAWN, "withdrawn_by": owner},  # no time
        {"withdrawn_by": owner, "withdrawn_at": now},  # pending yet withdrawn
        {  # withdrawn and reviewed
            "status": engine.WITHDRAWN,
            "withdrawn_by": owner,
            "withdrawn_at": now,
            "reviewed_by": staff,
            "reviewed_at": now,
        },
    ]
    for values in broken:
        with pytest.raises(IntegrityError), transaction.atomic():
            TaxRegimeChangeRequest.objects.filter(pk=request.pk).update(**values)
    TaxRegimeChangeRequest.objects.filter(pk=request.pk).update(
        status=engine.WITHDRAWN, withdrawn_by=owner, withdrawn_at=now
    )
