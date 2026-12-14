"""VEN.11 slice 2: the Manager shop page for tax regime change requests (owner only)."""

import datetime as dt
from typing import Any

import pytest
from django.test import Client

from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.core.models import AuditLog
from apps.tax import engine
from apps.tax.models import TaxRegimeChangeRequest
from apps.tax.tests.factories import TaxRegimeChangeRequestFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory
from tests.i18n import translated

from .conftest import PICKER, SHOP

pytestmark = pytest.mark.django_db

URL = f"{SHOP}settings/tax-regime/"
FUTURE = dt.date.today() + dt.timedelta(days=90)


def _data(**changes: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "regime": engine.OSS,
        "oss_registered_since": str(FUTURE),
        "effective_from": str(FUTURE),
        "note": "We registered for the One-Stop Shop.",
        "document_reference": "OSS-REG-1",
    }
    data.update(changes)
    return data


def _login(client: Client, user: User, vendor: Vendor) -> None:
    verified_login(client, user)
    assert client.post(PICKER, {"vendor": str(vendor.public_id)}).status_code == 302


def _withdraw(request: TaxRegimeChangeRequest) -> str:
    return f"{URL}{request.public_id}/withdraw/"


@pytest.fixture
def declared(vendor: Vendor) -> Vendor:
    vendor.fiscal_regime = "RF01"
    vendor.save()
    return vendor


def test_the_owner_submits_a_request_which_waits_for_review(
    client: Client, owner: User, declared: Vendor
) -> None:
    _login(client, owner, declared)
    assert client.get(URL).status_code == 200
    response = client.post(URL, _data())
    assert response.status_code == 302
    request = TaxRegimeChangeRequest.objects.get(vendor=declared)
    assert (request.status, request.regime, request.requested_by) == (
        engine.PENDING,
        engine.OSS,
        owner,
    )
    assert request.effective_from.date() >= FUTURE - dt.timedelta(days=1)
    entry = AuditLog.objects.get(action="tax.regime_change.requested")
    assert entry.source == AuditLog.Source.VENDOR
    assert request.document_reference in client.get(URL).content.decode()


def test_a_second_request_while_one_is_pending_is_refused(
    client: Client, owner: User, declared: Vendor
) -> None:
    TaxRegimeChangeRequestFactory.create(
        vendor=declared, requested_by=owner, requester_is_owner=False
    )
    _login(client, owner, declared)
    response = client.post(URL, _data(), follow=True)
    assert TaxRegimeChangeRequest.objects.filter(vendor=declared).count() == 1
    assert [m.level_tag for m in response.context["messages"]] == ["error"]


def test_an_inconsistent_request_shows_the_error_and_stores_nothing(
    client: Client, owner: User, declared: Vendor
) -> None:
    _login(client, owner, declared)
    response = client.post(URL, _data(regime=engine.EXEMPT, oss_registered_since=""))
    assert response.status_code == 200
    assert not TaxRegimeChangeRequest.objects.exists()


def test_the_list_shows_the_history_with_its_status_and_the_review_reason(
    client: Client, owner: User, declared: Vendor
) -> None:
    TaxRegimeChangeRequestFactory.create(
        vendor=declared,
        requested_by=owner,
        requester_is_owner=False,
        rejected=True,
        review_reason="Missing document.",
    )
    _login(client, owner, declared)
    page = client.get(URL).content.decode()
    assert "Missing document." in page
    assert translated("Rejected") in page


def test_the_owner_withdraws_a_pending_request(
    client: Client, owner: User, declared: Vendor
) -> None:
    request = TaxRegimeChangeRequestFactory.create(
        vendor=declared, requested_by=owner, requester_is_owner=False
    )
    _login(client, owner, declared)
    assert client.get(_withdraw(request)).status_code == 200
    assert client.post(_withdraw(request)).status_code == 302
    request.refresh_from_db()
    assert (request.status, request.withdrawn_by) == (engine.WITHDRAWN, owner)
    assert AuditLog.objects.filter(action="tax.regime_change.withdrawn").exists()


def test_a_reviewed_request_cannot_be_withdrawn(
    client: Client, owner: User, declared: Vendor
) -> None:
    request = TaxRegimeChangeRequestFactory.create(
        vendor=declared, requested_by=owner, requester_is_owner=False, rejected=True
    )
    _login(client, owner, declared)
    response = client.post(_withdraw(request), follow=True)
    request.refresh_from_db()
    assert request.status == engine.REJECTED
    assert [m.level_tag for m in response.context["messages"]] == ["error"]


def test_another_shops_request_is_a_404(client: Client, owner: User, declared: Vendor) -> None:
    other = TaxRegimeChangeRequestFactory.create(vendor=VendorFactory.create())
    _login(client, owner, declared)
    assert client.post(_withdraw(other)).status_code == 404
    other.refresh_from_db()
    assert other.status == engine.PENDING
    assert str(other.document_reference) not in client.get(URL).content.decode()


def test_vendor_staff_have_no_page_and_cannot_post(client: Client, declared: Vendor) -> None:
    staff = VendorMemberFactory.create(vendor=declared, role="staff").user
    request = TaxRegimeChangeRequestFactory.create(vendor=declared)
    _login(client, staff, declared)
    assert client.get(URL).status_code in (403, 404)
    assert client.post(URL, _data()).status_code in (403, 404)
    assert client.post(_withdraw(request)).status_code in (403, 404)
    request.refresh_from_db()
    assert request.status == engine.PENDING
