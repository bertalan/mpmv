"""ING.6: the production `ImageFetcher`, through the SSRF-guarded client (MIG.12).

Photo references come from a vendor's feed, so every fetch goes through `safe_get`: https only,
public addresses only (checked and pinned), at most `MAX_REDIRECTS` hops each checked again, a
size cap equal to the upload limit and one overall deadline. Any failure is a `FetchError`: the
photo is counted as an error and the batch goes on. Messages carry the error class only, never
the URL's query or the response.
"""

from apps.core.fields import image_limits
from apps.core.safe_http import Resolver, SafeHttpError, Transport, safe_get, system_resolver

from .image_job import FetchError

MAX_REDIRECTS = 3
TIMEOUT = (5.0, 15.0)
DEADLINE = 30.0


class GuardedImageFetcher:
    """Fetches one photo per call. `transport` and `resolver` exist for tests only."""

    def __init__(
        self,
        *,
        transport: Transport | None = None,
        resolver: Resolver = system_resolver,
    ) -> None:
        self.transport = transport
        self.resolver = resolver

    def fetch(self, ref: str) -> bytes:
        try:
            response = safe_get(
                ref,
                max_bytes=image_limits().max_bytes,
                max_redirects=MAX_REDIRECTS,
                timeout=TIMEOUT,
                deadline=DEADLINE,
                headers={"Accept": "image/*"},
                resolver=self.resolver,
                transport=self.transport,
            )
        except SafeHttpError as error:
            raise FetchError(type(error).__name__) from None
        if response.status != 200:
            raise FetchError(f"HTTP {response.status}")
        return response.body
