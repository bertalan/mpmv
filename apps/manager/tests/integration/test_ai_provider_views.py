"""ING.14 2/3: the Manager page where the shop owner picks an AI provider and sets its key."""

import json
import secrets

import pytest
from django.test import Client

from apps.accounts import levels
from apps.accounts.models import User
from apps.accounts.tests.mfa import verified_login
from apps.core.models import AuditLog
from apps.ingest import provider_services as svc
from apps.ingest.models import VendorAIProvider
from apps.ingest.tests.factories import VendorAIProviderFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorMemberFactory

from .conftest import PICKER, SHOP

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def _acts_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests are about the key and the provider; the two-act gate is in test_provider_acts."""
    monkeypatch.setattr(svc, "acts_recorded", lambda vendor: True)


URL = f"{SHOP}ai-provider/"


def _open(client: Client, user: User, vendor: Vendor, **kw: object) -> None:
    verified_login(client, user, **kw)  # type: ignore[arg-type]
    assert client.post(PICKER, {"vendor": str(vendor.public_id)}).status_code == 302


def test_the_owner_sets_a_key_and_it_is_never_shown_again(
    client: Client, owner: User, vendor: Vendor
) -> None:
    _open(client, owner, vendor)
    key = secrets.token_urlsafe(24)
    data = {"provider": "claude", "model": "m-1", "api_key": key}
    assert client.post(URL, data).status_code == 302
    assert VendorAIProvider.objects.get(vendor=vendor).api_key == key
    page = client.get(URL)
    assert page.status_code == 200
    assert key.encode() not in page.content
    assert key not in str(page.context["form"].initial)
    assert b'type="password"' in page.content
    audit = json.dumps(list(AuditLog.objects.values_list("before", "after")), default=str)
    assert key not in audit


def test_an_invalid_post_does_not_echo_the_key(client: Client, owner: User, vendor: Vendor) -> None:
    _open(client, owner, vendor)
    key = secrets.token_urlsafe(24)
    response = client.post(URL, {"provider": "nope", "model": "m-1", "api_key": key})
    assert response.status_code == 200
    assert key.encode() not in response.content
    assert not VendorAIProvider.objects.exists()


def test_without_a_passkey_window_the_post_is_refused(
    client: Client, owner: User, vendor: Vendor
) -> None:
    _open(client, owner, vendor, level=levels.NO_WINDOW)
    data = {"provider": "claude", "model": "m-1", "api_key": secrets.token_urlsafe(24)}
    assert client.post(URL, data).status_code == 403
    assert not VendorAIProvider.objects.exists()


def test_a_shop_staff_member_gets_404(client: Client, vendor: Vendor) -> None:
    member = VendorMemberFactory.create(vendor=vendor, role="staff").user
    _open(client, member, vendor)
    assert client.get(URL).status_code == 404
    assert client.post(URL, {"provider": "claude", "model": "m-1"}).status_code == 404


def test_the_page_of_one_shop_never_shows_another_shops_choice(
    client: Client, owner: User, vendor: Vendor, other_vendor: Vendor
) -> None:
    VendorAIProvider.objects.create(vendor=other_vendor, provider="openai", model="other-model")
    _open(client, owner, vendor)
    assert b"other-model" not in client.get(URL).content


def test_the_key_is_marked_sensitive_for_error_reports(
    client: Client, owner: User, vendor: Vendor
) -> None:
    _open(client, owner, vendor)
    data = {"provider": "claude", "model": "m-1", "api_key": secrets.token_urlsafe(24)}
    response = client.post(URL, data)
    assert response.wsgi_request.sensitive_post_parameters == ("api_key",)  # type: ignore[attr-defined]


def test_a_new_key_together_with_remove_is_a_form_error(
    client: Client, owner: User, vendor: Vendor
) -> None:
    _open(client, owner, vendor)
    data = {
        "provider": "claude",
        "model": "m-1",
        "api_key": secrets.token_urlsafe(24),
        "remove_key": "on",
    }
    assert client.post(URL, data).status_code == 200
    assert not VendorAIProvider.objects.exists()


def test_a_saved_choice_shows_its_model_and_that_a_key_is_set_but_not_the_key(
    client: Client, owner: User, vendor: Vendor
) -> None:
    row = VendorAIProviderFactory.create(vendor=vendor, model="model-shown")
    _open(client, owner, vendor)
    page = client.get(URL)
    assert page.status_code == 200
    assert page.context["has_key"] is True
    assert page.context["form"].initial == {"provider": row.provider, "model": "model-shown"}
    assert row.api_key.encode() not in page.content
