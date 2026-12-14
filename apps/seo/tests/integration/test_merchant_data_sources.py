"""SEO.24 1/2: data sources per pair and the first run, with a fake Merchant client."""

import pytest

from apps.core.audit import AuditContext
from apps.core.models import AuditLog
from apps.core.tests.factories import PlatformOperatorFactory, utc
from apps.seo import feed_pairs, merchant_sources
from apps.seo.feed_pair_engine import PairSpec
from apps.seo.merchant_client import MerchantError, get_merchant_client
from apps.seo.merchant_sync import PairNotEnabled, SyncIncomplete, sync_pair
from apps.seo.models import FeedPair, MerchantDataSource
from apps.seo.tests import merchant_fake
from apps.seo.tests.factories import MerchantDataSourceFactory
from apps.seo.tests.integration.test_merchant_items import _sold
from apps.tax.tests.factories import TaxRateFactory

pytestmark = pytest.mark.django_db

CTX = AuditContext(actor_label="staff:test", source=AuditLog.Source.ADMIN)
IT, DE = PairSpec("IT", "it", True), PairSpec("DE", "de", True)


@pytest.fixture(autouse=True)
def fake() -> merchant_fake.FakeMerchantClient:
    return merchant_fake.reset()


@pytest.fixture(autouse=True)
def _platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(feed_pairs, "current_language_codes", lambda: ["en", "it", "de"])
    monkeypatch.setattr(feed_pairs, "is_language_gated", lambda code: False)
    PlatformOperatorFactory.create(open_ended=True, valid_from=utc(2020, 1, 1), country="IT")
    for country, rate in (("IT", "22"), ("DE", "19")):
        TaxRateFactory.create(
            country=country,
            category="standard",
            rate=rate,
            valid_from=utc(2020, 1, 1),
            valid_to=None,
        )


def _enable(*pairs: PairSpec) -> None:
    feed_pairs.set_feed_pairs(pairs, ctx=CTX, stepped_up=True)


def _disable(spec: PairSpec, *, confirm_removal: bool = False) -> None:
    off = PairSpec(spec.country, spec.language, False)
    feed_pairs.set_feed_pairs([off], ctx=CTX, stepped_up=True, confirm_removal=confirm_removal)


def test_the_factory_hands_out_the_fake_in_tests() -> None:
    assert get_merchant_client() is merchant_fake.current()


def test_enabling_a_pair_creates_its_data_source(fake: merchant_fake.FakeMerchantClient) -> None:
    _enable(IT, DE)
    assert sorted(fake.sources.values()) == [("DE", "de"), ("IT", "it")]
    assert MerchantDataSource.objects.count() == 2
    assert AuditLog.objects.filter(action=merchant_sources.DATA_SOURCE_CREATED).count() == 2


def test_a_pair_saved_disabled_creates_no_data_source(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _enable(PairSpec("IT", "it", False))
    assert fake.calls == []


def test_a_failed_creation_keeps_the_pair_and_the_first_run_makes_it(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    fake.fail_on = {"create_data_source"}
    _enable(IT)
    assert FeedPair.objects.get().enabled
    assert not MerchantDataSource.objects.exists()
    fake.fail_on = set()
    sync_pair(IT, ctx=CTX)
    assert MerchantDataSource.objects.count() == 1


def test_a_first_run_inserts_every_item_under_its_feed_label_and_language(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _sold("oss")
    _sold("domestic")
    _enable(IT, DE)
    for spec, label in ((IT, ("IT", "it")), (DE, ("DE", "de"))):
        result = sync_pair(spec, ctx=CTX)
        assert (result.inserted, result.failed, result.planned) == (2, 0, 2)
        (remote_id,) = [r for r, pair in fake.sources.items() if pair == label]
        stored = fake.items[remote_id].values()
        assert len(stored) == 2
        assert {(i.feed_label, i.content_language) for i in stored} == {label}


def test_a_second_run_changes_nothing(fake: merchant_fake.FakeMerchantClient) -> None:
    _sold("oss")
    _enable(IT)
    sync_pair(IT, ctx=CTX)
    before = {k: dict(v) for k, v in fake.items.items()}
    sync_pair(IT, ctx=CTX)
    assert fake.items == before
    assert len(fake.called("create_data_source")) == 1


def test_a_failed_item_is_counted_and_the_others_go_in(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _sold("oss")
    _enable(IT)
    fake.fail_on = {"insert_product"}
    with pytest.raises(SyncIncomplete) as raised:
        sync_pair(IT, ctx=CTX)
    assert (raised.value.result.inserted, raised.value.result.failed) == (0, 1)


def test_a_dry_run_run_sends_nothing(fake: merchant_fake.FakeMerchantClient) -> None:
    _sold("oss")
    _enable(IT)
    fake.calls.clear()
    result = sync_pair(IT, ctx=CTX, dry_run=True)
    assert (result.planned, result.inserted) == (1, 0)
    assert fake.calls == []


def test_disabling_without_confirmation_is_refused_and_shows_the_count(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _sold("oss")
    _enable(IT)
    sync_pair(IT, ctx=CTX)
    with pytest.raises(feed_pairs.RemovalNotConfirmed) as raised:
        _disable(IT)
    assert raised.value.counts == {"IT-it": 1}
    assert FeedPair.objects.get(valid_to__isnull=True).enabled
    assert fake.called("delete_data_source") == []


def test_a_confirmed_disable_deletes_the_items_and_the_data_source(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _sold("oss")
    _enable(IT, DE)
    sync_pair(IT, ctx=CTX)
    _disable(IT, confirm_removal=True)
    assert len(fake.called("delete_product")) == 1
    assert list(fake.sources.values()) == [("DE", "de")]
    assert not FeedPair.objects.get(country="IT", valid_to__isnull=True).enabled
    assert list(MerchantDataSource.objects.values_list("country", flat=True)) == ["DE"]
    deleted = AuditLog.objects.get(action=merchant_sources.DATA_SOURCE_DELETED)
    assert deleted.before is not None
    assert deleted.before["items"] == 1


def test_a_dry_run_disable_reports_the_count_and_deletes_nothing(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _sold("oss")
    _enable(IT)
    sync_pair(IT, ctx=CTX)
    calls = len(fake.calls)
    changes = feed_pairs.set_feed_pairs(
        [PairSpec("IT", "it", False)], ctx=CTX, stepped_up=True, dry_run=True
    )
    (gone,) = [c for c in changes.changes if c.model == merchant_sources.MODEL]
    assert (gone.op, gone.before) == ("delete", {"items": 1})
    assert fake.called("delete_data_source") == []
    assert len(MerchantDataSource.objects.all()) == 1
    assert [c for c in fake.calls[calls:] if c[0] != "list_item_ids"] == []


def test_disabling_a_pair_with_no_items_needs_no_confirmation(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _enable(IT)
    _disable(IT)
    assert not fake.sources
    assert not MerchantDataSource.objects.exists()


def test_a_failed_delete_keeps_the_row_for_a_retry(fake: merchant_fake.FakeMerchantClient) -> None:
    _enable(IT)
    fake.fail_on = {"delete_data_source"}
    _disable(IT)
    assert not FeedPair.objects.get(valid_to__isnull=True).enabled
    assert MerchantDataSource.objects.count() == 1
    fake.fail_on = set()
    assert merchant_sources.purge_disabled(fake, ctx=CTX) == 1
    assert not MerchantDataSource.objects.exists()


def test_the_item_count_is_unknown_when_google_cannot_be_asked(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _enable(IT)
    fake.fail_on = {"list_item_ids"}
    assert merchant_sources.item_count("IT", "it", fake) is None
    assert merchant_sources.item_count("DE", "de", fake) == 0


def test_a_data_source_google_no_longer_has_is_still_cleared_locally(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    MerchantDataSourceFactory.create(country="IT", language="it")
    assert merchant_sources.delete_data_source("IT", "it", fake, ctx=CTX) == 0
    assert not MerchantDataSource.objects.exists()


def test_a_failed_local_write_never_reaches_google(
    fake: merchant_fake.FakeMerchantClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _enable(IT)

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("write failed")

    monkeypatch.setattr(FeedPair.objects, "bulk_create", boom)
    with pytest.raises(RuntimeError):
        _disable(IT)
    assert fake.called("delete_data_source") == []
    assert MerchantDataSource.objects.count() == 1
    assert len(fake.sources) == 1


class FailsOnSecondDelete(merchant_fake.FakeMerchantClient):
    def delete_data_source(self, data_source_id: str) -> None:
        if len(self.called("delete_data_source")) == 1:
            self.calls.append(("delete_data_source", data_source_id))
            raise MerchantError("second delete fails")
        super().delete_data_source(data_source_id)


def test_a_failed_remote_delete_leaves_the_pair_disabled_and_is_retried() -> None:
    client = FailsOnSecondDelete()
    feed_pairs.set_feed_pairs([IT, DE], ctx=CTX, stepped_up=True, client=client)
    off = [PairSpec("IT", "it", False), PairSpec("DE", "de", False)]
    feed_pairs.set_feed_pairs(off, ctx=CTX, stepped_up=True, client=client)
    assert FeedPair.objects.filter(enabled=True, valid_to__isnull=True).count() == 0
    # DE went; IT (the second one tried) failed and keeps its row for a retry.
    assert list(MerchantDataSource.objects.values_list("country", flat=True)) == ["IT"]
    assert list(client.sources.values()) == [("IT", "it")]
    feed_pairs.set_feed_pairs([], ctx=CTX, stepped_up=True, client=client)
    assert not MerchantDataSource.objects.exists()
    assert not client.sources


class RacingClient(merchant_fake.FakeMerchantClient):
    """Another call stores its own data source for the pair while ours is being created."""

    def create_data_source(self, *, display_name: str, country: str, language: str) -> str:
        remote_id = super().create_data_source(
            display_name=display_name, country=country, language=language
        )
        MerchantDataSourceFactory.create(country=country, language=language, remote_id="winner")
        return remote_id


def test_a_concurrent_create_keeps_the_existing_row_and_drops_the_orphan() -> None:
    racing = RacingClient()
    source = merchant_sources.ensure_data_source("IT", "it", racing, ctx=CTX)
    assert source.remote_id == "winner"
    assert MerchantDataSource.objects.count() == 1
    assert racing.sources == {}  # the orphan created at Google was deleted


def test_a_sync_of_a_pair_that_is_not_enabled_is_refused(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _enable(PairSpec("IT", "it", False))
    with pytest.raises(PairNotEnabled):
        sync_pair(IT, ctx=CTX)
    assert fake.calls == []


OFF_BOTH = [PairSpec("IT", "it", False), PairSpec("DE", "de", False)]


def _two_synced_pairs() -> None:
    _sold("oss")
    _enable(IT, DE)
    sync_pair(IT, ctx=CTX)
    sync_pair(DE, ctx=CTX)


def test_disabling_several_pairs_without_confirmation_shows_every_count_and_touches_nothing(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _two_synced_pairs()
    with pytest.raises(feed_pairs.RemovalNotConfirmed) as raised:
        feed_pairs.set_feed_pairs(OFF_BOTH, ctx=CTX, stepped_up=True)
    assert raised.value.counts == {"DE-de": 1, "IT-it": 1}
    assert FeedPair.objects.filter(enabled=True, valid_to__isnull=True).count() == 2
    assert fake.called("delete_data_source") == []
    assert MerchantDataSource.objects.count() == 2


def test_disabling_several_pairs_confirmed_deletes_every_pair(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _two_synced_pairs()
    feed_pairs.set_feed_pairs(OFF_BOTH, ctx=CTX, stepped_up=True, confirm_removal=True)
    assert len(fake.called("delete_product")) == 2
    assert not fake.sources
    assert not MerchantDataSource.objects.exists()
    assert FeedPair.objects.filter(enabled=True, valid_to__isnull=True).count() == 0


def test_a_dry_run_of_disabling_several_pairs_reports_each_count_and_deletes_nothing(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    _two_synced_pairs()
    changes = feed_pairs.set_feed_pairs(OFF_BOTH, ctx=CTX, stepped_up=True, dry_run=True)
    gone = {c.key: c.before for c in changes.changes if c.model == merchant_sources.MODEL}
    assert gone == {"DE-de": {"items": 1}, "IT-it": {"items": 1}}
    assert fake.called("delete_data_source") == []
    assert MerchantDataSource.objects.count() == 2


def test_a_failed_local_write_with_several_pairs_never_reaches_google(
    fake: merchant_fake.FakeMerchantClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    _two_synced_pairs()

    def boom(*args: object, **kwargs: object) -> None:
        raise RuntimeError("write failed")

    monkeypatch.setattr(FeedPair.objects, "bulk_create", boom)
    with pytest.raises(RuntimeError):
        feed_pairs.set_feed_pairs(OFF_BOTH, ctx=CTX, stepped_up=True, confirm_removal=True)
    assert fake.called("delete_data_source") == []
    assert fake.called("delete_product") == []
    assert MerchantDataSource.objects.count() == 2
    assert FeedPair.objects.filter(enabled=True, valid_to__isnull=True).count() == 2


def test_a_dry_run_makes_no_call_and_writes_nothing(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    created = merchant_sources.ensure_data_source("IT", "it", fake, ctx=CTX, dry_run=True)
    assert [(c.op, c.model, c.key) for c in created.changes] == [
        ("create", merchant_sources.MODEL, "IT/it")
    ]
    assert fake.calls == []
    assert not MerchantDataSource.objects.exists()
    MerchantDataSourceFactory.create(country="DE", language="de")
    assert merchant_sources.ensure_data_source("DE", "de", fake, ctx=CTX, dry_run=True).is_empty
    deleted = merchant_sources.delete_data_source("DE", "de", fake, ctx=CTX, dry_run=True)
    assert [(c.op, c.key) for c in deleted.changes] == [("delete", "DE/de")]
    assert merchant_sources.delete_data_source("IT", "it", fake, ctx=CTX, dry_run=True).is_empty
    purged = merchant_sources.purge_disabled(fake, ctx=CTX, dry_run=True)
    assert [(c.op, c.key) for c in purged.changes] == [("delete", "DE/de")]
    assert fake.calls == []
    assert MerchantDataSource.objects.count() == 1
    assert not AuditLog.objects.exists()


def test_a_malformed_name_from_google_is_refused_and_nothing_is_stored(
    fake: merchant_fake.FakeMerchantClient,
) -> None:
    class Malformed(merchant_fake.FakeMerchantClient):
        def create_data_source(self, *, display_name: str, country: str, language: str) -> str:
            return "accounts/1/dataSources/1/../../x"

    with pytest.raises(MerchantError, match="name"):
        merchant_sources.ensure_data_source("IT", "it", Malformed(), ctx=CTX)
    assert not MerchantDataSource.objects.exists()
    assert not AuditLog.objects.exists()
