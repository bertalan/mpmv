"""ING.14 4/4 (counsel 2026-11-30): the two recorded acts that open the vendor-chosen provider.

Act (a) accepts the vendor-terms article with its annex, act (b) specifically approves the
limitation of liability. Each stores the text version, the language shown, the time and the user;
one request never records both; without both, a key is not saved and nothing is enriched through
the vendor's provider, and the platform provider is never a fallback.
"""

import secrets
from dataclasses import replace

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from apps.accounts.models import User
from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.ingest import provider_services as svc
from apps.ingest import provider_terms
from apps.ingest.enrichment import FakeEnricher, ProviderError
from apps.ingest.models import VendorAIProvider, VendorAIProviderAct
from apps.ingest.tests.factories import VendorAIProviderActFactory, VendorAIProviderFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory, VendorMemberFactory

pytestmark = pytest.mark.django_db
DIGEST = "sha256:" + secrets.token_hex(32)
TERMS = provider_terms.Terms(
    "2026-11-30",
    "article-key",
    "liability-key",
    ("it", "en", "de", "fr", "es"),
    ("it",),
    lambda: DIGEST,
)


@pytest.fixture(autouse=True)
def _terms(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(provider_terms, "_current", TERMS)


CTX = AuditContext(actor_label="user:test", source="vendor", ip="127.0.0.1")


def owner_of(vendor: Vendor) -> User:
    return VendorMemberFactory.create(vendor=vendor, role="owner").user


def article(vendor: Vendor, actor: User, language: str = "it", *, prevailing: bool = False) -> None:
    svc.record_act(
        vendor,
        svc.ACT_ARTICLE,
        language=language,
        actor=actor,
        ctx=replace(CTX, actor_id=actor.pk),
        passkey_confirmed=True,
        prevailing_acknowledged=prevailing,
    )


def liability(
    vendor: Vendor, actor: User, language: str = "it", *, prevailing: bool = False
) -> None:
    svc.record_act(
        vendor,
        svc.ACT_LIABILITY,
        language=language,
        actor=actor,
        ctx=replace(CTX, actor_id=actor.pk),
        passkey_confirmed=True,
        prevailing_acknowledged=prevailing,
    )


def save_with_key(vendor: Vendor, actor: User) -> None:
    svc.save_provider(
        vendor,
        provider="claude",
        model="m-1",
        api_key=secrets.token_urlsafe(24),
        actor=actor,
        ctx=CTX,
        passkey_confirmed=True,
    )


def test_an_act_stores_the_key_version_language_time_and_user() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    article(vendor, owner, "de", prevailing=True)
    row = VendorAIProviderAct.objects.get(vendor=vendor)
    assert row.act == svc.ACT_ARTICLE
    assert row.text_key == TERMS.article_key
    assert row.text_version == TERMS.version
    assert row.language == "de"
    assert row.accepted_by == owner
    assert row.accepted_at is not None


def test_the_liability_act_stores_its_own_text_key() -> None:
    vendor = VendorFactory.create()
    liability(vendor, owner_of(vendor))
    row = VendorAIProviderAct.objects.get(vendor=vendor)
    assert row.act == svc.ACT_LIABILITY
    assert row.text_key == TERMS.liability_key


def test_one_request_never_records_both_acts() -> None:
    vendor = VendorFactory.create()
    article(vendor, owner_of(vendor))
    assert VendorAIProviderAct.objects.filter(vendor=vendor).count() == 1
    assert not svc.acts_recorded(vendor)
    with pytest.raises(ValidationError):
        svc.record_act(
            vendor,
            "both",
            language="it",
            actor=owner_of(vendor),
            ctx=CTX,
            passkey_confirmed=True,
        )
    assert VendorAIProviderAct.objects.filter(vendor=vendor).count() == 1


def test_both_acts_open_the_gate_and_recording_twice_keeps_one_row() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    article(vendor, owner)
    article(vendor, owner)
    liability(vendor, owner)
    assert VendorAIProviderAct.objects.filter(vendor=vendor).count() == 2
    assert svc.acts_recorded(vendor)


def test_acts_of_an_older_text_version_do_not_count(monkeypatch: pytest.MonkeyPatch) -> None:
    vendor = VendorFactory.create()
    VendorAIProviderActFactory.create(vendor=vendor, act="article", text_version="2026-01-01")
    VendorAIProviderActFactory.create(vendor=vendor, act="liability", text_version="2026-01-01")
    monkeypatch.setattr(provider_terms, "_current", replace(TERMS, version="2026-01-01"))
    assert svc.acts_recorded(vendor)
    monkeypatch.setattr(provider_terms, "_current", replace(TERMS, version="2027-01-01"))
    assert not svc.acts_recorded(vendor)


def test_an_act_needs_the_owner_a_passkey_and_a_known_language() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    outsider = owner_of(VendorFactory.create())
    with pytest.raises(PermissionDenied):
        svc.record_act(
            vendor, svc.ACT_ARTICLE, language="it", actor=outsider, ctx=CTX, passkey_confirmed=True
        )
    with pytest.raises(PermissionDenied):
        svc.record_act(
            vendor, svc.ACT_ARTICLE, language="it", actor=owner, ctx=CTX, passkey_confirmed=False
        )
    with pytest.raises(ValidationError):
        article(vendor, owner, "xx")
    assert not VendorAIProviderAct.objects.exists()


def test_an_act_is_audited_without_the_text_and_dry_run_writes_nothing() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    svc.record_act(
        vendor,
        svc.ACT_ARTICLE,
        language="it",
        actor=owner,
        ctx=CTX,
        passkey_confirmed=True,
        dry_run=True,
    )
    assert not VendorAIProviderAct.objects.exists()
    article(vendor, owner)
    entry = AuditLog.objects.get(action=svc.ACT_RECORDED)
    after = entry.after
    assert after is not None
    assert after["act"] == svc.ACT_ARTICLE
    assert after["language"] == "it"
    assert after["text_key"] == TERMS.article_key
    assert after["text_version"] == TERMS.version
    assert after["text_digest"] == DIGEST
    assert after["prevailing_acknowledged"] is False
    assert "Annex" not in str(after)
    assert entry.actor_id == owner.pk


def test_a_key_is_refused_until_both_acts_exist() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    with pytest.raises(ValidationError) as error:
        save_with_key(vendor, owner)
    assert "api_key" in error.value.message_dict
    article(vendor, owner)
    with pytest.raises(ValidationError):
        save_with_key(vendor, owner)
    liability(vendor, owner)
    save_with_key(vendor, owner)
    assert VendorAIProvider.objects.get(vendor=vendor).has_key


def test_the_choice_without_a_key_does_not_need_the_acts() -> None:
    vendor = VendorFactory.create()
    svc.save_provider(
        vendor,
        provider="claude",
        model="m-1",
        actor=owner_of(vendor),
        ctx=CTX,
        passkey_confirmed=True,
    )
    assert VendorAIProvider.objects.filter(vendor=vendor).exists()


def test_enrichment_through_the_vendors_provider_is_refused_without_both_acts() -> None:
    vendor = VendorFactory.create()
    VendorAIProviderFactory.create(vendor=vendor, provider="claude")
    with pytest.raises(svc.ActsRequired) as error:
        svc.resolve_enricher(vendor)
    assert isinstance(error.value, ProviderError)
    owner = owner_of(vendor)
    article(vendor, owner)
    with pytest.raises(svc.ActsRequired):
        svc.resolve_enricher(vendor)
    liability(vendor, owner)
    assert not isinstance(svc.resolve_enricher(vendor), FakeEnricher)


@pytest.mark.parametrize("platform", ["fake", "gemini", "claude", "openai"])
def test_a_refusal_never_falls_back_to_the_platform_provider(
    platform: str, settings: object
) -> None:
    settings.INGEST_ENRICHER = platform  # type: ignore[attr-defined]
    vendor = VendorFactory.create()
    VendorAIProviderFactory.create(vendor=vendor, provider="claude")
    with pytest.raises(svc.ActsRequired):
        svc.resolve_enricher(vendor)


def test_the_acts_of_one_vendor_do_not_open_another() -> None:
    a, b = VendorFactory.create(), VendorFactory.create()
    owner = owner_of(a)
    article(a, owner)
    liability(a, owner)
    VendorAIProviderFactory.create(vendor=b, provider="claude")
    with pytest.raises(svc.ActsRequired):
        svc.resolve_enricher(b)


@pytest.mark.parametrize("act", [article, liability])
def test_a_staff_member_of_the_same_vendor_cannot_record_an_act(act: object) -> None:
    vendor = VendorFactory.create()
    staff = VendorMemberFactory.create(vendor=vendor, role="staff").user
    with pytest.raises(PermissionDenied):
        act(vendor, staff)  # type: ignore[operator]
    assert not VendorAIProviderAct.objects.exists()


@pytest.mark.parametrize("act", [article, liability])
@pytest.mark.parametrize("language", ["en", "de", "fr", "es"])
def test_an_unapproved_language_needs_the_prevailing_text_acknowledged(
    act: object, language: str
) -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    with pytest.raises(ValidationError) as error:
        act(vendor, owner, language)  # type: ignore[operator]
    assert "language" in error.value.message_dict
    assert not VendorAIProviderAct.objects.exists()
    act(vendor, owner, language, prevailing=True)  # type: ignore[operator]
    row = VendorAIProviderAct.objects.get()
    assert row.language == language
    assert row.prevailing_acknowledged is True
    logged = AuditLog.objects.get(action=svc.ACT_RECORDED).after
    assert logged is not None
    assert logged["prevailing_acknowledged"] is True


def test_the_approved_language_needs_no_acknowledgement_and_stores_none() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    article(vendor, owner, "it")
    liability(vendor, owner, "it", prevailing=True)
    assert not VendorAIProviderAct.objects.get(act=svc.ACT_ARTICLE).prevailing_acknowledged
    assert not VendorAIProviderAct.objects.get(act=svc.ACT_LIABILITY).prevailing_acknowledged


def test_each_act_stores_the_digest_of_the_texts_shown() -> None:
    vendor = VendorFactory.create()
    owner = owner_of(vendor)
    article(vendor, owner)
    liability(vendor, owner)
    assert set(VendorAIProviderAct.objects.values_list("text_digest", flat=True)) == {DIGEST}
