"""Factories for the SEO app's models."""

import datetime as dt
import uuid
from typing import Any

import factory
from django.utils import timezone
from factory.django import DjangoModelFactory
from wagtail.models import Site

from apps.core.countries import EU_MEMBER_STATES
from apps.core.i18n import primary_language
from apps.seo import engine, feed_exclusion_engine
from apps.seo.models import ConsentLog, FeedExclusion, FeedPair, MerchantDataSource, SeoSettings


class SeoSettingsFactory(DjangoModelFactory[SeoSettings]):
    """The SEO settings of a new Wagtail site that serves the default site's page tree, indexing
    off unless asked. Pass `site=` to set a given site's."""

    class Meta:
        model = SeoSettings

    site = None
    allow_indexing = False

    @classmethod
    def _create(cls, model_class: type[SeoSettings], *args: Any, **kwargs: Any) -> Any:
        if kwargs.get("site") is None:
            root = Site.objects.get(is_default_site=True).root_page
            number = Site.objects.count()
            kwargs["site"] = Site.objects.create(
                hostname=f"seo{number}.example.test", port=80, root_page=root
            )
        return model_class._default_manager.create(*args, **kwargs)


class ConsentLogFactory(DjangoModelFactory[ConsentLog]):
    """One consent decision: a new random consent id each time, "reject all" by default."""

    class Meta:
        model = ConsentLog

    consent_id = factory.LazyFunction(uuid.uuid4)
    action = engine.REJECT_ALL
    granted: list[str] = []
    banner_version = engine.BANNER_VERSION
    provider = "self-hosted"
    language = factory.LazyFunction(primary_language)


class FeedPairFactory(DjangoModelFactory[FeedPair]):
    """A current (open-ended) feed pair, off unless asked; pass `country` and `language`."""

    class Meta:
        model = FeedPair

    country = factory.Iterator(sorted(EU_MEMBER_STATES))
    language = factory.Sequence(lambda n: f"x{n}")
    enabled = False
    valid_from = factory.LazyFunction(lambda: timezone.now() - dt.timedelta(days=1))


class MerchantDataSourceFactory(DjangoModelFactory[MerchantDataSource]):
    """The Merchant data source of a pair; pass `country` and `language`."""

    class Meta:
        model = MerchantDataSource

    country = factory.Iterator(sorted(EU_MEMBER_STATES))
    language = factory.Sequence(lambda n: f"x{n}")
    remote_id = factory.Sequence(lambda n: f"accounts/1/dataSources/{n}")


class FeedExclusionFactory(DjangoModelFactory[FeedExclusion]):
    """A rule on a new product ("never in the feed" unless asked); pass `category=` and
    `product=None` for a category rule."""

    class Meta:
        model = FeedExclusion

    category = None
    product = factory.SubFactory("apps.catalog.tests.factories.ProductFactory")
    mode = feed_exclusion_engine.NEVER
