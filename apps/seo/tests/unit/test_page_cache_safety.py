"""SEO.6: a failed purge never leaves the cache readable, and a directory another user could
write to is never read (FileBasedCache unpickles its files)."""

import os
import stat
from pathlib import Path
from typing import Any

from django.core import checks
from django.core.cache import caches
from django.http import HttpRequest
from django.test import RequestFactory, override_settings

from apps.seo import page_cache
from apps.seo.checks import check_page_cache_writable


def _caches(location: Path) -> dict[str, dict[str, object]]:
    return {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "pagecache": {
            "BACKEND": "apps.seo.page_cache.LazyFileBasedCache",
            "LOCATION": str(location),
        },
    }


def _request() -> HttpRequest:
    return RequestFactory().get("/", HTTP_HOST="testserver")


def test_failed_generation_write_still_makes_the_next_lookup_a_miss(
    tmp_path: Path, monkeypatch: Any
) -> None:
    with override_settings(CACHES=_caches(tmp_path / "c")):
        request = _request()
        page_cache.store(request, _response(), timeout=60)
        assert page_cache.lookup(request) is not None
        cache = caches["pagecache"]

        def boom(*args: Any, **kwargs: Any) -> None:
            raise OSError("no space left on device")

        monkeypatch.setattr(type(cache), "set", boom)
        page_cache.invalidate()
        monkeypatch.undo()
        assert page_cache.lookup(request) is None


def test_failed_set_and_delete_falls_back_to_clear(tmp_path: Path, monkeypatch: Any) -> None:
    with override_settings(CACHES=_caches(tmp_path / "c")):
        request = _request()
        page_cache.store(request, _response(), timeout=60)
        cache = caches["pagecache"]

        def boom(*args: Any, **kwargs: Any) -> None:
            raise OSError("boom")

        monkeypatch.setattr(type(cache), "set", boom)
        monkeypatch.setattr(type(cache), "delete", boom)
        page_cache.invalidate()
        monkeypatch.undo()
        assert page_cache.lookup(request) is None


def test_an_unreadable_generation_is_a_fresh_one_not_a_fixed_value(
    tmp_path: Path, monkeypatch: Any
) -> None:
    with override_settings(CACHES=_caches(tmp_path / "c")):
        cache = caches["pagecache"]
        monkeypatch.setattr(type(cache), "add", lambda *a, **k: False)
        monkeypatch.setattr(type(cache), "get", lambda *a, **k: None)
        first, second = page_cache._generation(), page_cache._generation()
        assert first != "0"
        assert first != second


def test_a_group_writable_directory_is_never_read_or_written(tmp_path: Path) -> None:
    target = tmp_path / "c"
    with override_settings(CACHES=_caches(target)):
        request = _request()
        page_cache.store(request, _response(), timeout=60)
        assert page_cache.lookup(request) is not None
    caches["pagecache"].close()
    target.chmod(0o777)
    with override_settings(CACHES=_caches(target)):
        assert page_cache.lookup(request) is None
        before = sorted(os.listdir(target))
        page_cache.store(request, _response(), timeout=60)
        assert sorted(os.listdir(target)) == before
        assert caches["pagecache"].get("anything") is None


def test_has_key_and_touch_never_open_files_of_an_unsafe_directory(
    tmp_path: Path, monkeypatch: Any
) -> None:
    target = tmp_path / "c"
    with override_settings(CACHES=_caches(target)):
        caches["pagecache"].set("k", "v", 60)
    caches["pagecache"].close()
    target.chmod(0o777)
    opened: list[object] = []
    real_open = open

    def spy(*args: Any, **kwargs: Any) -> Any:
        opened.append(args)
        return real_open(*args, **kwargs)

    monkeypatch.setattr("builtins.open", spy)
    with override_settings(CACHES=_caches(target)):
        cache = caches["pagecache"]
        assert cache.has_key("k") is False
        assert cache.touch("k", 60) is False
    assert opened == []


def test_a_directory_owned_by_someone_else_is_refused(tmp_path: Path, monkeypatch: Any) -> None:
    target = tmp_path / "c"
    target.mkdir(mode=0o700)
    monkeypatch.setattr(os, "geteuid", lambda: os.stat(target).st_uid + 1)
    with override_settings(CACHES=_caches(target)):
        assert caches["pagecache"].get("k") is None
        caches["pagecache"].set("k", "v", 60)
        assert os.listdir(target) == []


def test_a_new_directory_is_created_private(tmp_path: Path) -> None:
    target = tmp_path / "c"
    with override_settings(CACHES=_caches(target)):
        caches["pagecache"].set("k", "v", 60)
        assert stat.S_IMODE(target.stat().st_mode) == 0o700
        assert caches["pagecache"].get("k") == "v"


def test_w003_warns_on_an_unsafe_directory_and_on_a_file(tmp_path: Path) -> None:
    unsafe = tmp_path / "u"
    unsafe.mkdir()
    unsafe.chmod(0o777)
    with override_settings(CACHES=_caches(unsafe), PAGE_CACHE_ENABLED=True):
        messages = check_page_cache_writable(None)
        assert [m.id for m in messages] == ["seo.W003"]
        assert isinstance(messages[0], checks.Warning)
    afile = tmp_path / "f"
    afile.write_text("x")
    with override_settings(CACHES=_caches(afile), PAGE_CACHE_ENABLED=True):
        assert [m.id for m in check_page_cache_writable(None)] == ["seo.W003"]
    safe = tmp_path / "s"
    safe.mkdir(mode=0o700)
    with override_settings(CACHES=_caches(safe), PAGE_CACHE_ENABLED=True):
        assert check_page_cache_writable(None) == []


def _response() -> Any:
    from django.http import HttpResponse

    return HttpResponse(b"x")


def _spy_open(monkeypatch: Any) -> list[object]:
    opened: list[object] = []
    real_open = open

    def spy(*args: Any, **kwargs: Any) -> Any:
        opened.append(args)
        return real_open(*args, **kwargs)

    monkeypatch.setattr("builtins.open", spy)
    return opened


def test_a_missing_directory_is_a_miss_and_nothing_is_opened(
    tmp_path: Path, monkeypatch: Any
) -> None:
    target = tmp_path / "c"
    opened = _spy_open(monkeypatch)
    with override_settings(CACHES=_caches(target)):
        cache = caches["pagecache"]
        assert cache.get("k", "dflt") == "dflt"
        assert cache.has_key("k") is False
        assert cache.touch("k", 60) is False
    assert opened == []
    assert not target.exists()


def test_a_directory_replaced_by_an_open_one_is_not_trusted_again(tmp_path: Path) -> None:
    target = tmp_path / "c"
    with override_settings(CACHES=_caches(target)):
        cache = caches["pagecache"]
        cache.set("k", "v", 60)
        assert cache.get("k") == "v"
        for entry in target.iterdir():
            entry.unlink()
        target.rmdir()
        target.mkdir()
        target.chmod(0o777)
        assert cache.get("k") is None
        assert cache.has_key("k") is False
        cache.set("k2", "v", 60)
        assert os.listdir(target) == []
