"""Analytics providers (SEO.5, owner decision 2026-11-16).

`AnalyticsProvider` is our own interface, the same pattern as `ConsentProvider`: the providers
(Matomo, Google Analytics 4) are external and are written against it in later slices. This
slice has the interface only; nothing selects, renders or sends yet.

A provider receives only the provider-neutral payloads of `analytics_engine`, and only after
`analytics_engine.may_fire` let the visitor through.
"""

import abc
from typing import Any, ClassVar

from apps.seo import analytics_engine


class AnalyticsProvider(abc.ABC):
    name: ClassVar[str]
    # The consent category its tags belong to.
    consent_category: ClassVar[str] = analytics_engine.ANALYTICS_CATEGORY
    # True only for a provider that can run without consent under counsel's conditions.
    consent_free_capable: ClassVar[bool] = False

    @abc.abstractmethod
    def client_config(self) -> dict[str, Any]:
        """The configuration for the page script. Never a secret."""

    @abc.abstractmethod
    def csp_sources(self) -> dict[str, tuple[str, ...]]:
        """The CSP sources this provider needs, by directive. Empty when proxied."""

    @abc.abstractmethod
    def map_event(self, payload: dict[str, Any]) -> dict[str, Any]:
        """A neutral payload in this provider's own event shape."""

    def send_purchase(self, payload: dict[str, Any]) -> None:
        """Optional server-side purchase. The default sends nothing."""
        return None
