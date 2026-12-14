"""SEO.6: building the page cache and its system check never write to disk (a read-only root
crashed `mpmv-migrate`: Django's cache check builds every cache, the stock backend ran mkdir)."""

import stat
from pathlib import Path

from django.core import checks
from django.core.cache import caches
from django.test import override_settings

from apps.seo.checks import check_page_cache_writable


def _caches(location: Path) -> dict[str, dict[str, object]]:
    return {
        "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
        "pagecache": {
            "BACKEND": "apps.seo.page_cache.LazyFileBasedCache",
            "LOCATION": str(location),
        },
    }


def test_building_the_cache_does_not_create_the_directory(tmp_path: Path) -> None:
    target = tmp_path / "missing" / "cache"
    with override_settings(CACHES=_caches(target)):
        caches["pagecache"].get("k")  # a read of a missing directory is a miss
        assert not target.exists()
        caches["pagecache"].set("k", "v", 60)  # the first write creates it
        assert caches["pagecache"].get("k") == "v"


def test_django_cache_check_does_not_raise_on_an_unwritable_root(tmp_path: Path) -> None:
    root = tmp_path / "ro"
    root.mkdir()
    root.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with override_settings(CACHES=_caches(root / "page-cache")):
            from django.core.checks.caches import check_file_based_cache_is_absolute

            check_file_based_cache_is_absolute(None)
            assert not (root / "page-cache").exists()
    finally:
        root.chmod(stat.S_IRWXU)


def test_writable_check_warns_without_creating(tmp_path: Path) -> None:
    root = tmp_path / "ro"
    root.mkdir()
    root.chmod(stat.S_IRUSR | stat.S_IXUSR)
    try:
        with override_settings(CACHES=_caches(root / "a" / "b"), PAGE_CACHE_ENABLED=True):
            messages = check_page_cache_writable(None)
            assert [m.id for m in messages] == ["seo.W003"]
            assert isinstance(messages[0], checks.Warning)
            assert not (root / "a").exists()
        with override_settings(CACHES=_caches(root / "a"), PAGE_CACHE_ENABLED=False):
            assert check_page_cache_writable(None) == []
    finally:
        root.chmod(stat.S_IRWXU)


def test_writable_check_is_quiet_for_a_missing_writable_path(tmp_path: Path) -> None:
    with override_settings(CACHES=_caches(tmp_path / "x" / "y"), PAGE_CACHE_ENABLED=True):
        assert check_page_cache_writable(None) == []
