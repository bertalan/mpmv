"""factory_boy factories for ingest (ING.1). Vendors are pseudonyms, URLs use example.* domains."""

import datetime as dt
import secrets
from typing import Any

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory

from apps.accounts.tests.factories import UserFactory
from apps.catalog import engine as catalog_engine
from apps.ingest import engine
from apps.ingest.models import (
    EnrichmentVersion,
    ImportRun,
    ItemChange,
    MappingTable,
    ProductDraft,
    ReviewItem,
    SourceItem,
    SourceMissing,
    SourceObservation,
    SourceState,
    SourceStateVersion,
    SourceVariation,
    SupplierSource,
    VendorAIProvider,
    VendorAIProviderAct,
)
from apps.vendors.tests.factories import VendorFactory


class SupplierSourceFactory(DjangoModelFactory[SupplierSource]):
    class Meta:
        model = SupplierSource

    vendor = factory.SubFactory(VendorFactory)
    code = factory.Sequence(lambda n: f"source-{n}")
    adapter_code = "csv_generic"
    config = factory.LazyFunction(dict)


class SourceItemFactory(DjangoModelFactory[SourceItem]):
    class Meta:
        model = SourceItem

    source = factory.SubFactory(SupplierSourceFactory)
    vendor = factory.SelfAttribute("source.vendor")
    source_url = factory.Sequence(lambda n: f"https://supplier.example/p/{n}")
    sku = factory.Sequence(lambda n: f"SUP-{n:05d}")
    sku_key = factory.LazyAttribute(lambda o: catalog_engine.sku_match_key(o.sku))
    last_seen_at = factory.LazyFunction(timezone.now)


class SourceObservationFactory(DjangoModelFactory[SourceObservation]):
    class Meta:
        model = SourceObservation

    item = factory.SubFactory(SourceItemFactory)
    observed_at = factory.LazyFunction(timezone.now)
    payload = factory.Sequence(lambda n: {"title": f"Item {n}", "price": "9.90"})
    payload_hash = factory.LazyAttribute(lambda o: engine.payload_hash(o.payload))


class ProductDraftFactory(DjangoModelFactory[ProductDraft]):
    class Meta:
        model = ProductDraft

    item = factory.SubFactory(SourceItemFactory)
    extracted = factory.LazyFunction(lambda: {"title": "Sample"})


class ImportRunFactory(DjangoModelFactory[ImportRun]):
    class Meta:
        model = ImportRun

    source = factory.SubFactory(SupplierSourceFactory)
    kind = ImportRun.Kind.SCRAPE


class ReviewItemFactory(DjangoModelFactory[ReviewItem]):
    class Meta:
        model = ReviewItem

    run = factory.SubFactory(ImportRunFactory)
    kind = ReviewItem.Kind.PRICE_JUMP
    blocking = False
    payload = factory.LazyFunction(lambda: {"old": "10.00", "new": "20.00"})


class MappingTableFactory(DjangoModelFactory[MappingTable]):
    class Meta:
        model = MappingTable

    vendor = factory.SubFactory(VendorFactory)
    kind = MappingTable.Kind.COLOR
    key = factory.Sequence(lambda n: f"colour-{n}")
    target_value = "blue"

    @classmethod
    def _adjust_kwargs(cls, **kwargs: Any) -> dict[str, Any]:
        kwargs.setdefault("aliases", [])
        return kwargs


class SourceStateFactory(DjangoModelFactory[SourceState]):
    class Meta:
        model = SourceState

    item = factory.SubFactory(SourceItemFactory)
    source = factory.SelfAttribute("item.source")
    kind = SourceState.Kind.SIMPLE
    native_id = factory.Sequence(lambda n: n + 1)
    state = factory.LazyAttribute(lambda o: {"kind": o.kind})
    version = 1
    observed_at = factory.LazyFunction(timezone.now)


class SourceStateVersionFactory(DjangoModelFactory[SourceStateVersion]):
    class Meta:
        model = SourceStateVersion

    item = factory.SubFactory(SourceItemFactory)
    version = 1
    state = factory.LazyAttribute(lambda o: {"version": o.version})
    observed_at = factory.LazyFunction(timezone.now)


class SourceVariationFactory(DjangoModelFactory[SourceVariation]):
    class Meta:
        model = SourceVariation

    item = factory.SubFactory(SourceItemFactory)
    source = factory.SelfAttribute("item.source")
    native_id = factory.Sequence(lambda n: n + 1)
    state = factory.LazyAttribute(lambda o: {"native_id": o.native_id})
    present = True
    observed_at = factory.LazyFunction(timezone.now)
    last_seen_at = factory.LazyFunction(timezone.now)


class SourceMissingFactory(DjangoModelFactory[SourceMissing]):
    class Meta:
        model = SourceMissing

    item = factory.SubFactory(SourceItemFactory)
    url = factory.Sequence(lambda n: f"https://supplier.example/gone/{n}")
    http_status = 404
    first_seen_at = factory.LazyFunction(timezone.now)
    last_seen_at = factory.LazyFunction(timezone.now)


class ItemChangeFactory(DjangoModelFactory[ItemChange]):
    class Meta:
        model = ItemChange

    item = factory.SubFactory(SourceItemFactory)
    version = 1
    changed_fields = factory.LazyFunction(lambda: {"price": True})
    new_values = factory.LazyFunction(lambda: {"price": "9.90"})
    recorded_at = factory.LazyFunction(timezone.now)


def make_stale(item: SourceItem, days: int = 3) -> SourceItem:
    """An item last seen `days` ago."""
    item.last_seen_at = timezone.now() - dt.timedelta(days=days)
    item.save(update_fields=["last_seen_at"])
    return item


class EnrichmentVersionFactory(DjangoModelFactory[EnrichmentVersion]):
    class Meta:
        model = EnrichmentVersion

    draft = factory.SubFactory(ProductDraftFactory)
    lang = "en"
    provider = "fake"
    model = "fake-1"
    prompt_version = "v1"
    outcome = EnrichmentVersion.Outcome.ACCEPTED


class VendorAIProviderFactory(DjangoModelFactory[VendorAIProvider]):
    class Meta:
        model = VendorAIProvider

    vendor = factory.SubFactory(VendorFactory)
    provider = "claude"
    model = "model-1"
    api_key = factory.LazyFunction(lambda: secrets.token_urlsafe(24))
    key_version = 1


class VendorAIProviderActFactory(DjangoModelFactory[VendorAIProviderAct]):
    class Meta:
        model = VendorAIProviderAct

    vendor = factory.SubFactory(VendorFactory)
    act = "article"
    text_key = "article-key"
    text_version = "2026-11-30"
    language = "it"
    text_digest = "sha256:" + "0" * 64
    accepted_at = factory.LazyFunction(timezone.now)
    accepted_by = factory.SubFactory(UserFactory)
