"""ING.14 3/3 (counsel 2026-11-30): the provider choice offers only listed providers."""

import secrets

import pytest
from django.core.exceptions import ValidationError

from apps.core.audit import AuditContext
from apps.ingest import provider_services as svc
from apps.manager.forms import AIProviderForm
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db
CTX = AuditContext(actor_label="user:test", source="vendor", ip="127.0.0.1")


def test_the_listed_providers_are_the_ones_with_a_client() -> None:
    assert set(svc.LISTED_PROVIDERS) == {"claude", "gemini", "openai"}
    assert svc.__doc__ is not None
    assert "data processing agreement" in svc.__doc__


def test_the_form_offers_only_listed_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "LISTED_PROVIDERS", ("claude", "gemini"))
    offered = [value for value, _label in AIProviderForm().fields["provider"].choices]
    assert offered == ["claude", "gemini"]


def test_the_form_refuses_an_unlisted_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "LISTED_PROVIDERS", ("claude",))
    form = AIProviderForm({"provider": "openai", "model": "m-1"})
    assert not form.is_valid()
    assert "provider" in form.errors


def test_the_service_refuses_an_unlisted_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "LISTED_PROVIDERS", ("claude",))
    vendor: Vendor = VendorFactory.create()
    owner = VendorMemberFactory.create(vendor=vendor, role="owner").user
    with pytest.raises(ValidationError) as error:
        svc.save_provider(
            vendor,
            provider="openai",
            model="m-1",
            api_key=secrets.token_urlsafe(24),
            actor=owner,
            ctx=CTX,
            passkey_confirmed=True,
        )
    assert "provider" in error.value.message_dict
