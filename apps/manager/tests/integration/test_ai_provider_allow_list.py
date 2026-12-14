"""ING.14 3/3 (counsel 2026-11-30): the provider form offers only listed providers."""

import pytest
from django import forms

from apps.ingest import provider_services as svc
from apps.manager.forms import AIProviderForm


def test_the_form_offers_only_listed_providers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "LISTED_PROVIDERS", ("claude", "gemini"))
    field = AIProviderForm().fields["provider"]
    assert isinstance(field, forms.ChoiceField)
    offered = [value for value, _label in list(field.choices)]  # type: ignore[arg-type]
    assert offered == ["claude", "gemini"]


def test_the_form_refuses_an_unlisted_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(svc, "LISTED_PROVIDERS", ("claude",))
    form = AIProviderForm({"provider": "openai", "model": "m-1"})
    assert not form.is_valid()
    assert "provider" in form.errors
