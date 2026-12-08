"""A fake Merchant API client for tests (SEO.24): it keeps data sources and items in memory and
records every call. `current()` is the factory `settings.MERCHANT_CLIENT_FACTORY` points at in
the test settings; `reset()` gives a test an empty one."""

from apps.seo.feed_engine import FeedItem
from apps.seo.merchant_client import MerchantError


class FakeMerchantClient:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.sources: dict[str, tuple[str, str]] = {}  # remote id -> (country, language)
        self.items: dict[str, dict[str, FeedItem]] = {}  # remote id -> offer id -> item
        self.fail_on: set[str] = set()  # method names that raise MerchantError

    def _enter(self, method: str, *detail: str) -> None:
        self.calls.append((method, *detail))
        if method in self.fail_on:
            raise MerchantError(f"fake failure on {method}")

    def create_data_source(self, *, display_name: str, country: str, language: str) -> str:
        self._enter("create_data_source", country, language)
        remote_id = f"accounts/1/dataSources/{len(self.sources) + 1}"
        self.sources[remote_id] = (country, language)
        self.items[remote_id] = {}
        return remote_id

    def delete_data_source(self, data_source_id: str) -> None:
        self._enter("delete_data_source", data_source_id)
        self.sources.pop(data_source_id, None)
        self.items.pop(data_source_id, None)

    def insert_product(self, data_source_id: str, item: FeedItem) -> None:
        self._enter("insert_product", data_source_id, item.id)
        self.items[data_source_id][item.id] = item

    def delete_product(
        self, data_source_id: str, item_id: str, *, country: str, language: str
    ) -> None:
        self._enter("delete_product", data_source_id, item_id)
        self.items.get(data_source_id, {}).pop(item_id, None)

    def list_item_ids(self, data_source_id: str) -> list[str]:
        self._enter("list_item_ids", data_source_id)
        return sorted(self.items.get(data_source_id, {}))

    def called(self, method: str) -> list[tuple[str, ...]]:
        return [call for call in self.calls if call[0] == method]


_client = FakeMerchantClient()


def current() -> FakeMerchantClient:
    return _client


def reset() -> FakeMerchantClient:
    global _client
    _client = FakeMerchantClient()
    return _client
