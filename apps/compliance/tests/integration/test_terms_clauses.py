"""CMP.5: the contract clauses (a) to (h) as versioned terms, and the acceptance they need."""

import datetime as dt
from io import StringIO

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from apps.cms.tests.factories import LegalPageFactory
from apps.compliance import services, terms_clauses
from apps.core.audit import AuditContext
from apps.core.i18n import configured_languages, primary_language
from apps.core.models import AuditLog
from apps.vendors import engine
from apps.vendors.models import ContractAcceptance, Vendor, VendorContract
from apps.vendors.services import (
    accept_contract,
    change_status,
    contract_offer,
    current_contract,
    onboarding_checklist,
)
from apps.vendors.tests.factories import (
    ContractAcceptanceFactory,
    VendorContractFactory,
    VendorFactory,
)
from tests.i18n import other_language

pytestmark = pytest.mark.django_db

# The refund fee and what the clause must not say, per drafted wording.
FEE = {
    "en": ("EUR 2.00", ("pass it on", "return terms")),
    "it": ("EUR 2,00", ("trasferirlo", "condizioni di reso")),
}


def drafted_languages() -> list[str]:
    """The configured languages whose clause wording counsel reviewed (the live ones)."""
    return [code for code in terms_clauses.REVIEWED_LANGUAGES if code in configured_languages()]


CTX = AuditContext(actor_id=1, actor_label="staff:legal", source="admin", ip="127.0.0.1")


def publish(**kwargs: object) -> VendorContract:
    services.publish_vendor_terms(valid_from=timezone.now(), ctx=CTX, **kwargs)  # type: ignore[arg-type]
    contract = VendorContract.objects.order_by("-version").first()
    assert contract is not None
    return contract


def contract_item(vendor: Vendor):  # type: ignore[no-untyped-def]
    return next(i for i in onboarding_checklist(vendor).items if i.key == engine.CONTRACT)


def test_the_published_version_carries_clauses_d_to_h_in_english_and_italian() -> None:
    contract = publish()
    assert contract.version == 1
    # only the site languages without published text are reported
    assert all(
        p.startswith("vendor_terms_text_missing:") for p in services.vendor_terms_problems(contract)
    )
    for language in drafted_languages():
        body = contract.translations.get(language=language).body
        assert terms_clauses.missing_clauses(terms_clauses.VENDOR, body, language) == []
        assert FEE[language][0] in body
    entry = AuditLog.objects.get(action="vendor.contract_saved")
    assert entry.actor_label == "staff:legal"


@pytest.mark.parametrize("language", drafted_languages())
def test_the_published_refund_fee_clause_has_no_pass_on_sentence(language: str) -> None:
    amount, pass_on = FEE[language]
    # Owner's legal review 2026-11-13: Codice del consumo artt. 56-57 forbid charging the consumer
    # refund handling costs, so the vendor terms never let the vendor pass the fee on.
    body = publish().translations.get(language=language).body
    assert body.count(amount) == 1
    for phrase in pass_on:
        assert phrase not in body.lower()


def test_a_version_with_the_old_wording_is_reported_and_republishing_makes_a_new_version() -> None:
    # The version in force before the owner's review carried the pass-on sentence in (f).
    if "en" not in configured_languages():
        pytest.skip("the old wording is the English one")
    old_fee = "The vendor may pass it on in its own return terms within the law. "
    first = publish()
    text = first.translations.get(language=primary_language())
    head, fee_end = text.body.split("rounded up to the whole euro. ", 1)
    type(text).objects.filter(pk=text.pk).update(
        body=f"{head}rounded up to the whole euro. {old_fee}{fee_end}"
    )
    assert "vendor_terms_clause_missing:en:f" in services.vendor_terms_problems(first)
    later = publish()
    assert later.version == first.version + 1
    assert "pass it on" in first.translations.get(language=primary_language()).body
    assert "pass it on" not in later.translations.get(language=primary_language()).body
    assert "vendor_terms_clause_missing:en:f" not in services.vendor_terms_problems(later)


def test_the_new_version_keeps_the_previous_text_before_the_clause_block() -> None:
    VendorContractFactory.create(valid_from=timezone.now() - dt.timedelta(days=30), languages=[])
    old = VendorContract.objects.get()
    old.translations.create(
        language=primary_language(), title="Old title", body="Old terms.", status="published"
    )
    contract = publish()
    text = contract.translations.get(language=primary_language())
    assert text.title == "Old title"
    assert text.body.startswith("Old terms.")
    assert text.body.count(terms_clauses.BLOCK_MARKER) == 1


def undrafted_language() -> str:
    """A configured language without reviewed clause wording (German is a draft)."""
    for code in configured_languages():
        if code not in terms_clauses.REVIEWED_LANGUAGES:
            return code
    pytest.skip("needs a configured language without drafted clause wording")


def test_a_published_foreign_text_is_kept_and_a_draft_is_never_published() -> None:
    foreign = undrafted_language()
    VendorContractFactory.create(valid_from=timezone.now() - dt.timedelta(days=30), languages=[])
    old = VendorContract.objects.get()
    old.translations.create(language=foreign, title="Alt", body="Alte Texte.", status="published")
    # A machine draft in a second language (needs a configured language besides the foreign one).
    draft = next((c for c in configured_languages() if c not in (primary_language(), foreign)), "")
    if draft:
        old.translations.create(
            language=draft, title="Bozza", body="Bozza segreta.", status="machine"
        )
    contract = publish()
    de = contract.translations.get(language=foreign)
    assert (de.status, de.title) == ("published", "Alt")
    assert de.body.startswith("Alte Texte.")
    assert terms_clauses.missing_clauses(terms_clauses.VENDOR, de.body, "en") == []
    assert "EUR 2.00" in de.body  # the English block
    italian = contract.translations.filter(language="it").first()
    if italian is not None and primary_language() != "it":
        assert "Bozza segreta" not in italian.body
        assert italian.title == "Condizioni per i venditori"
    if draft:
        draft_text = contract.translations.filter(language=draft).first()
        assert draft_text is None or "Bozza segreta" not in draft_text.body
    assert not contract.translations.exclude(status="published").exists()
    problems = services.vendor_terms_problems(contract)
    assert f"vendor_terms_clauses_untranslated:{foreign}" in problems
    published = set(contract.translations.values_list("language", flat=True))
    for code in configured_languages():
        if code not in published:  # a draft language has no live text, so it is missing
            assert f"vendor_terms_text_missing:{code}" in problems


def test_only_configured_languages_with_a_drafted_wording_are_published() -> None:
    # `terms_clauses` drafts en and it; a language that is not configured cannot hold a text.
    contract = publish()
    configured = set(configured_languages())
    published = set(contract.translations.values_list("language", flat=True))
    assert published == configured & set(terms_clauses.REVIEWED_LANGUAGES)
    assert services.vendor_terms_problems(contract) == [
        f"vendor_terms_text_missing:{code}"
        for code in configured_languages()
        if code not in published  # a draft language has no live text either
    ]


def test_a_previous_text_in_a_language_no_longer_configured_is_not_carried_forward() -> None:
    old = VendorContractFactory.create(valid_from=timezone.now() - dt.timedelta(days=30))
    old.translations.create(language="fr", title="Ancien", body="Ancien.", status="published")
    contract = publish()
    stored = set(contract.translations.values_list("language", flat=True))
    assert ("fr" in stored) == ("fr" in configured_languages())
    assert stored <= set(configured_languages())


def test_a_reader_asking_for_an_unpublished_language_gets_the_source_language_text() -> None:
    contract = publish()
    resolved = contract.translation("fr" if "fr" not in configured_languages() else "es")
    assert resolved.translation is not None
    assert resolved.translation.language == primary_language()
    assert resolved.is_fallback


def test_a_dry_run_publishes_nothing() -> None:
    changes = services.publish_vendor_terms(valid_from=timezone.now(), ctx=CTX, dry_run=True)
    assert changes
    assert not VendorContract.objects.exists()


def test_a_version_without_the_clauses_is_reported() -> None:
    VendorContractFactory.create()
    problems = services.vendor_terms_problems()
    assert f"vendor_terms_clause_missing:{primary_language()}:f" in problems
    for code in drafted_languages():  # no text at all in the languages the factory leaves out
        assert f"vendor_terms_clause_missing:{code}:d" in problems
    VendorContract.objects.all().delete()
    assert services.vendor_terms_problems() == ["vendor_terms_missing"]


def test_an_old_acceptance_does_not_satisfy_the_new_version() -> None:
    old = VendorContractFactory.create(valid_from=timezone.now() - dt.timedelta(days=30))
    acceptance = ContractAcceptanceFactory.create(
        contract=old, vendor=VendorFactory.create(status=Vendor.Status.ONBOARDING)
    )
    vendor = acceptance.vendor
    assert contract_item(vendor).done
    new = publish()
    assert current_contract() == new
    assert not contract_item(vendor).done
    assert ContractAcceptance.objects.filter(vendor=vendor, contract=old).exists()


def test_a_vendor_cannot_be_activated_before_accepting_the_version_with_the_clauses() -> None:
    old = VendorContractFactory.create(valid_from=timezone.now() - dt.timedelta(days=30))
    acceptance = ContractAcceptanceFactory.create(
        contract=old, vendor=VendorFactory.create(status=Vendor.Status.ONBOARDING)
    )
    vendor = acceptance.vendor
    publish()
    with pytest.raises(engine.ActivationNotAllowed, match="contract"):
        change_status(vendor, Vendor.Status.ACTIVE, ctx=CTX)
    vendor.refresh_from_db()
    assert vendor.status == Vendor.Status.ONBOARDING


@pytest.mark.parametrize("language", [primary_language(), other_language()])
def test_accepting_the_new_version_records_the_hash_of_the_clause_text(language: str) -> None:
    old = VendorContractFactory.create(valid_from=timezone.now() - dt.timedelta(days=30))
    acceptance = ContractAcceptanceFactory.create(
        contract=old, vendor=VendorFactory.create(status=Vendor.Status.ONBOARDING)
    )
    vendor, owner = acceptance.vendor, acceptance.user
    publish()
    offer = contract_offer(language)
    assert "art. 1252" in offer.text.body
    accept_contract(
        vendor,
        owner,
        contract=offer.contract,
        language=offer.text.language,
        text_hash=offer.text_hash,
        ctx=AuditContext(actor_id=owner.pk, actor_label="user:owner", source="vendor"),
    )
    assert contract_item(vendor).done
    newest = ContractAcceptance.objects.filter(contract=offer.contract).get()
    assert newest.text_hash == offer.text_hash
    # a language without a published text is offered the source-language text
    assert newest.language == (language if language in drafted_languages() else primary_language())


def test_an_accepted_clause_version_is_locked_and_the_next_one_is_a_new_version() -> None:
    first = publish()
    ContractAcceptanceFactory.create(
        contract=first,
        vendor=VendorFactory.create(status=Vendor.Status.ONBOARDING),
        language=primary_language(),
    )
    with pytest.raises(engine.ContractLocked):
        first.translations.get(language=primary_language()).delete()
    later = services.publish_vendor_terms(valid_from=timezone.now() + dt.timedelta(days=1), ctx=CTX)
    assert later
    assert VendorContract.objects.count() == 2


# --- Customer terms: clauses (a) to (c) on the live terms page


def publish_terms(language_body: str) -> None:
    page = LegalPageFactory.create(
        title="Terms", slug="terms", body=[("paragraph", f"<p>{language_body}</p>")]
    )
    page.save_revision().publish()


def test_customer_terms_without_the_clauses_are_reported() -> None:
    publish_terms("Sample terms.")
    problems = services.customer_terms_problems([primary_language()])
    assert problems == [f"customer_terms_clause_missing:{primary_language()}:{c}" for c in "abc"]
    assert services.customer_terms_problems(["fr"]) == ["customer_terms_missing:fr"]


def test_customer_terms_with_the_clauses_pass() -> None:
    block = terms_clauses.clause_block(terms_clauses.CUSTOMER, primary_language()).replace(
        "\n\n", "</p><p>"
    )
    publish_terms(block)
    assert services.customer_terms_problems([primary_language()]) == []


# --- The command


def test_the_command_publishes_the_vendor_version_and_check_reports_the_customer_gap() -> None:
    out = StringIO()
    call_command("publish_terms_clauses", stdout=out)
    assert VendorContract.objects.count() == 1
    with pytest.raises(CommandError, match=f"customer_terms_missing:{primary_language()}"):
        call_command("publish_terms_clauses", "--check")
    problems = services.vendor_terms_problems()
    assert all(p.startswith("vendor_terms_text_missing:") for p in problems)


def test_german_is_drafted_but_not_published_until_counsel_approves_it() -> None:
    assert "de" in terms_clauses.LANGUAGES
    assert "de" not in terms_clauses.REVIEWED_LANGUAGES
    contract = publish()
    assert not contract.translations.filter(language="de").exists()
    assert "de" not in {code for code in services._live_terms_languages(configured_languages())}


def test_a_configured_draft_language_still_reports_its_missing_vendor_text() -> None:
    if "de" not in configured_languages():
        pytest.skip("needs German configured (MPMV_LANGUAGES=it,de)")
    contract = publish()
    assert "vendor_terms_text_missing:de" in services.vendor_terms_problems(contract)
    assert not any(":de:" in problem for problem in services.vendor_terms_problems(contract))


def test_adding_german_to_the_reviewed_languages_publishes_and_requires_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if "de" not in configured_languages():
        pytest.skip("needs German configured (MPMV_LANGUAGES=it,de)")
    monkeypatch.setattr(terms_clauses, "REVIEWED_LANGUAGES", ("en", "it", "de"))
    contract = publish()
    body = contract.translations.get(language="de").body
    assert terms_clauses.missing_clauses(terms_clauses.VENDOR, body, "de") == []
    assert "de" in services._live_terms_languages(configured_languages())
    assert "customer_terms_missing:de" in services.customer_terms_problems()
