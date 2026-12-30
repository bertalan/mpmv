"""Feed pairs: proposals, versioning and the ARC.24 flow (SEO.20)."""

import pytest
from django.core.exceptions import ValidationError

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.seo import feed_pairs
from apps.seo.feed_pairs import PairSpec, StepUpRequired
from apps.seo.models import FeedPair
from apps.seo.tests.factories import FeedPairFactory
from apps.shipping.tests.factories import ShippingMethodFactory, ShippingZoneFactory
from apps.vendors.models import Vendor
from apps.vendors.tests.factories import VendorFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="staff:test", source=AuditLog.Source.ADMIN)


@pytest.fixture(autouse=True)
def _languages(monkeypatch: pytest.MonkeyPatch) -> None:
    """Site languages en, it, de, nl, fr; only de is gated unless a test says otherwise."""
    monkeypatch.setattr(feed_pairs, "current_language_codes", lambda: ["en", "it", "de"])
    monkeypatch.setattr(feed_pairs, "is_language_gated", lambda code: False)


def _ships_to(*countries: str, status: str = Vendor.Status.ACTIVE) -> None:
    vendor = VendorFactory.create(status=status)
    for country in countries:
        ShippingMethodFactory.create(
            vendor=vendor, zone=ShippingZoneFactory.create(countries=[country])
        )


def test_the_proposal_follows_the_destinations_and_site_languages() -> None:
    _ships_to("IT", "DE", "NL")
    assert feed_pairs.proposed_pairs() == [
        PairSpec("DE", "de", True),
        PairSpec("DE", "en", False),
        PairSpec("IT", "en", False),
        PairSpec("IT", "it", True),
        PairSpec("NL", "en", False),
    ]


def test_a_destination_of_an_inactive_vendor_is_not_proposed() -> None:
    _ships_to("IT")
    _ships_to("DE", status=Vendor.Status.SUSPENDED)
    assert {s.country for s in feed_pairs.proposed_pairs()} == {"IT"}


def test_a_destination_outside_the_eu_is_not_proposed() -> None:
    _ships_to("IT", "CH", "GB", "US")
    assert {s.country for s in feed_pairs.proposed_pairs()} == {"IT"}


def test_staff_add_a_second_language_for_a_multilingual_country(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(feed_pairs, "current_language_codes", lambda: ["en", "nl", "fr"])
    _ships_to("BE")
    assert PairSpec("BE", "nl", True) in feed_pairs.proposed_pairs()
    feed_pairs.set_feed_pairs([PairSpec("BE", "fr", True)], ctx=CTX, stepped_up=True)
    feed_pairs.set_feed_pairs([PairSpec("BE", "nl", True)], ctx=CTX, stepped_up=True)
    assert {(p.country, p.language) for p in feed_pairs.feed_pairs()} == {
        ("BE", "fr"),
        ("BE", "nl"),
    }


def test_proposals_leave_staffs_choice_alone() -> None:
    _ships_to("IT")
    FeedPairFactory.create(country="IT", language="it", enabled=False)
    assert PairSpec("IT", "it", True) not in feed_pairs.missing_proposals()
    assert PairSpec("IT", "en", False) in feed_pairs.missing_proposals()


def test_enabling_a_gated_language_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feed_pairs, "is_language_gated", lambda code: code == "de")
    with pytest.raises(ValidationError) as raised:
        feed_pairs.set_feed_pairs([PairSpec("DE", "de", True)], ctx=CTX, stepped_up=True)
    assert [e.code for e in raised.value.error_list] == ["gated_language"]
    assert not FeedPair.objects.exists()


def test_a_non_eu_country_is_refused() -> None:
    with pytest.raises(ValidationError) as raised:
        feed_pairs.set_feed_pairs([PairSpec("CH", "en", True)], ctx=CTX, stepped_up=True)
    assert [e.code for e in raised.value.error_list] == ["not_eu"]


def test_a_dry_run_shows_the_diff_and_writes_nothing() -> None:
    changes = feed_pairs.set_feed_pairs(
        [PairSpec("IT", "it", True)], ctx=CTX, stepped_up=False, dry_run=True
    )
    assert len([c for c in changes.changes if c.model == feed_pairs.MODEL]) == 1
    assert not FeedPair.objects.exists()
    assert not AuditLog.objects.filter(action=feed_pairs.FEED_PAIRS_CHANGED).exists()


def test_a_confirmation_without_step_up_is_refused() -> None:
    with pytest.raises(StepUpRequired):
        feed_pairs.set_feed_pairs([PairSpec("IT", "it", True)], ctx=CTX, stepped_up=False)
    assert not FeedPair.objects.exists()


def test_a_confirmed_change_is_a_new_version_with_before_and_after() -> None:
    old = FeedPairFactory.create(country="IT", language="it", enabled=False)
    feed_pairs.set_feed_pairs([PairSpec("IT", "it", True)], ctx=CTX, stepped_up=True)
    old.refresh_from_db()
    assert old.valid_to is not None
    current = FeedPair.objects.get(country="IT", language="it", valid_to__isnull=True)
    assert current.enabled
    assert current.valid_from == old.valid_to
    entries = AuditLog.objects.filter(action=feed_pairs.FEED_PAIRS_CHANGED, target_key="IT-it")
    created = entries.get(before__isnull=False, after__enabled=True)
    assert created.before is not None
    assert created.before["enabled"] is False
    assert entries.count() == 2  # the closing of the old version and the new version


def test_an_unchanged_pair_is_no_change() -> None:
    FeedPairFactory.create(country="IT", language="it", enabled=True)
    changes = feed_pairs.set_feed_pairs([PairSpec("IT", "it", True)], ctx=CTX, stepped_up=True)
    assert changes.is_empty
    assert FeedPair.objects.count() == 1


def test_a_world_zone_covers_every_candidate() -> None:
    vendor = VendorFactory.create(status=Vendor.Status.ACTIVE)
    ShippingMethodFactory.create(vendor=vendor, zone=ShippingZoneFactory.create(world=True))
    assert {s.country for s in feed_pairs.proposed_pairs()} >= {"IT", "DE", "FR"}
