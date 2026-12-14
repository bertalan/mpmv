"""ING.6: the image fetcher goes through the SSRF guard (no network, no database)."""

from collections.abc import Mapping, Sequence

import pytest

from apps.core.safe_http import RawResponse, Target
from apps.ingest.image_fetch import MAX_REDIRECTS, GuardedImageFetcher
from apps.ingest.image_job import FetchError

PUBLIC = "93.184.216.34"
URL = "https://photos.example.test/a.png"


class Script:
    """A transport that answers from a script of (status, headers, body) and records the hops."""

    def __init__(self, *answers: tuple[int, Mapping[str, str], bytes]) -> None:
        self.answers = list(answers)
        self.calls: list[tuple[str, str, str]] = []

    def get(
        self,
        target: Target,
        ip: str,
        headers: Mapping[str, str],
        timeouts: tuple[float, float],
        budget: float,
    ) -> RawResponse:
        self.calls.append((target.host, ip, target.path))
        status, answer_headers, body = self.answers.pop(0)
        return RawResponse(status, answer_headers, lambda: iter([body]))


def fixed_resolver(*answers: str):  # type: ignore[no-untyped-def]
    def resolve(host: str, port: int) -> Sequence[str]:
        return list(answers)

    return resolve


def resolver(table: Mapping[str, str]):  # type: ignore[no-untyped-def]
    def resolve(host: str, port: int) -> Sequence[str]:
        return [table.get(host, PUBLIC)]

    return resolve


def fetcher(script: Script, table: Mapping[str, str] | None = None) -> GuardedImageFetcher:
    return GuardedImageFetcher(transport=script, resolver=resolver(table or {}))


def test_a_public_photo_is_fetched_from_the_vetted_address() -> None:
    script = Script((200, {}, b"bytes"))
    assert fetcher(script).fetch(URL) == b"bytes"
    assert script.calls == [("photos.example.test", PUBLIC, "/a.png")]


@pytest.mark.parametrize("address", ["10.0.0.5", "127.0.0.1", "169.254.169.254", "::1"])
def test_a_host_that_resolves_to_a_private_address_is_refused_without_a_request(
    address: str,
) -> None:
    script = Script((200, {}, b"secret"))
    with pytest.raises(FetchError, match="BlockedAddress"):
        fetcher(script, {"photos.example.test": address}).fetch(URL)
    assert script.calls == []


@pytest.mark.parametrize(
    "ref",
    [
        "http://photos.example.test/a.png",
        "https://user:pw@photos.example.test/a.png",
        "https://127.0.0.1/a.png",
        "https://2130706433/a.png",
        "file:///etc/passwd",
    ],
)
def test_an_unsafe_reference_is_refused_without_a_request(ref: str) -> None:
    script = Script((200, {}, b"x"))
    with pytest.raises(FetchError, match=r"UnsafeUrl|BlockedAddress"):
        fetcher(script).fetch(ref)
    assert script.calls == []


def test_a_redirect_to_a_public_host_is_followed_and_checked() -> None:
    script = Script(
        (302, {"Location": "https://cdn.example.test/b.png"}, b""),
        (200, {}, b"moved"),
    )
    assert fetcher(script).fetch(URL) == b"moved"
    assert [call[0] for call in script.calls] == ["photos.example.test", "cdn.example.test"]


def test_a_redirect_to_a_private_address_is_refused() -> None:
    script = Script(
        (302, {"Location": "https://internal.example.test/b.png"}, b""),
        (200, {}, b"secret"),
    )
    with pytest.raises(FetchError, match="BlockedAddress"):
        fetcher(script, {"internal.example.test": "10.1.2.3"}).fetch(URL)
    assert [call[0] for call in script.calls] == ["photos.example.test"]


@pytest.mark.parametrize(
    "location",
    ["http://cdn.example.test/b.png", "https://127.0.0.1/b.png", "https://[::1]/b.png"],
)
def test_a_redirect_to_http_or_a_literal_private_address_is_refused(location: str) -> None:
    script = Script((301, {"Location": location}, b""), (200, {}, b"x"))
    with pytest.raises(FetchError):
        fetcher(script).fetch(URL)
    assert len(script.calls) == 1


def test_a_redirect_loop_stops_after_the_cap() -> None:
    loop = (302, {"Location": URL}, b"")
    script = Script(*[loop] * (MAX_REDIRECTS + 2))
    with pytest.raises(FetchError, match="TooManyRedirects"):
        fetcher(script).fetch(URL)
    assert len(script.calls) == MAX_REDIRECTS + 1


def test_an_error_status_is_a_fetch_error() -> None:
    with pytest.raises(FetchError, match="HTTP 404"):
        fetcher(Script((404, {}, b"nope"))).fetch(URL)


def test_a_body_over_the_upload_limit_is_refused(settings) -> None:  # type: ignore[no-untyped-def]
    settings.WAGTAILIMAGES_MAX_UPLOAD_SIZE = 10
    with pytest.raises(FetchError, match="ResponseTooLarge"):
        fetcher(Script((200, {}, b"x" * 11))).fetch(URL)


def test_the_error_message_never_carries_the_query() -> None:
    with pytest.raises(FetchError) as caught:
        fetcher(Script((500, {}, b""))).fetch(URL + "?token=abc")
    assert "abc" not in str(caught.value)


@pytest.mark.parametrize(
    "ref",
    [
        "https://169.254.169.254/latest/meta-data/",
        "https://[::ffff:127.0.0.1]/a.png",
        "https://0.0.0.0/a.png",
        "https://[::]/a.png",
    ],
)
def test_a_literal_loopback_metadata_or_unspecified_address_is_refused(ref: str) -> None:
    script = Script((200, {}, b"secret"))
    with pytest.raises(FetchError, match=r"UnsafeUrl|BlockedAddress"):
        fetcher(script).fetch(ref)
    assert script.calls == []


@pytest.mark.parametrize(
    "answers",
    [["10.0.0.5"], [PUBLIC, "10.0.0.5"], ["10.0.0.5", PUBLIC]],
    ids=["private", "public-then-private", "private-then-public"],
)
def test_an_injected_resolver_with_a_private_answer_is_refused_without_a_request(
    answers: list[str],
) -> None:
    script = Script((200, {}, b"secret"))
    guarded = GuardedImageFetcher(transport=script, resolver=fixed_resolver(*answers))
    with pytest.raises(FetchError, match="BlockedAddress"):
        guarded.fetch(URL)
    assert script.calls == []
