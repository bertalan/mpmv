"""ARC.39: fingerprint, name guard and the template-or-fallback choice (no database)."""

from pathlib import Path

import pytest

from tests import db_template as t

pytestmark = pytest.mark.unit


class FakeAdmin:
    def __init__(self, databases: dict[str, str | None]) -> None:
        self.databases = dict(databases)
        self.cloned: list[tuple[str, str]] = []
        self.dropped: list[str] = []

    def database_exists(self, name: str) -> bool:
        return name in self.databases

    def read_comment(self, name: str) -> str | None:
        return self.databases.get(name)

    def clone(self, name: str, template: str) -> None:
        self.cloned.append((name, template))
        self.databases[name] = None

    def drop(self, name: str) -> None:
        self.dropped.append(name)
        del self.databases[name]


def _tree(root: Path, content: str = "x = 1\n") -> Path:
    mig = root / "apps" / "demo" / "migrations"
    mig.mkdir(parents=True)
    (mig / "0001_initial.py").write_text(content)
    return root


def test_fingerprint_is_stable_and_follows_content_and_names(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    first = t.fingerprint(root)
    assert t.fingerprint(root) == first
    (root / "apps/demo/migrations/0001_initial.py").write_text("x = 2\n")
    changed = t.fingerprint(root)
    assert changed != first
    (root / "apps/demo/migrations/0002_more.py").write_text("")
    assert t.fingerprint(root) != changed


@pytest.mark.parametrize("name", ["mpmv", "postgres", "", "test_x; DROP DATABASE mpmv", 'test_"x'])
def test_name_guard_refuses_non_test_names(name: str) -> None:
    with pytest.raises(ValueError, match="refusing"):
        t.check_test_name(name)


def test_name_guard_accepts_test_names() -> None:
    assert t.check_test_name("test_mpmv_feature_gw0") == "test_mpmv_feature_gw0"


def test_enabled_only_when_opted_in_and_not_ci() -> None:
    assert not t.enabled({})
    assert t.enabled({t.ENV_FLAG: "1"})
    assert not t.enabled({t.ENV_FLAG: "1", "CI": "true"})


def test_clones_when_missing_and_template_current() -> None:
    admin = FakeAdmin({t.TEMPLATE_NAME: t.comment_for("abc")})
    assert t.prepare_clone(admin, "test_mpmv_a", "abc")
    assert admin.cloned == [("test_mpmv_a", t.TEMPLATE_NAME)]


@pytest.mark.parametrize(
    "databases",
    [{}, {t.TEMPLATE_NAME: None}, {t.TEMPLATE_NAME: t.comment_for("old")}],
    ids=["no-template", "no-fingerprint", "stale"],
)
def test_falls_back_without_a_current_template(databases: dict[str, str | None]) -> None:
    admin = FakeAdmin(databases)
    assert not t.prepare_clone(admin, "test_mpmv_a", "abc")
    assert admin.cloned == []


def test_existing_database_is_dropped_and_cloned_again() -> None:
    admin = FakeAdmin({t.TEMPLATE_NAME: t.comment_for("abc"), "test_mpmv_a": "old"})
    assert t.prepare_clone(admin, "test_mpmv_a", "abc")
    assert admin.dropped == ["test_mpmv_a"]
    assert admin.cloned == [("test_mpmv_a", t.TEMPLATE_NAME)]


def test_second_run_starts_from_a_fresh_clone() -> None:
    admin = FakeAdmin({t.TEMPLATE_NAME: t.comment_for("abc")})
    for _ in range(2):
        assert t.prepare_clone(admin, "test_mpmv_a", "abc")
    assert len(admin.cloned) == 2
    assert admin.dropped == ["test_mpmv_a"]


def test_existing_database_with_a_stale_template_is_left_alone() -> None:
    admin = FakeAdmin({t.TEMPLATE_NAME: t.comment_for("old"), "test_mpmv_a": None})
    assert not t.prepare_clone(admin, "test_mpmv_a", "abc")
    assert admin.dropped == []
    assert admin.cloned == []


@pytest.mark.parametrize("name", ["test_mpmv_lane-a_fix", "test_mpmv_arc-39", "test_x"])
def test_branch_names_with_a_dash_are_accepted(name: str) -> None:
    assert t.check_test_name(name) == name


@pytest.mark.parametrize(
    "name", ['test_a"b', "test_a;drop", "test_", "mpmv", "test_a b", "test_" + "x" * 60]
)
def test_unsafe_or_foreign_names_are_refused(name: str) -> None:
    with pytest.raises(ValueError, match="refusing"):
        t.check_test_name(name)


def test_fingerprint_follows_post_migrate_seeding_sources(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    seed = root / t.SEEDING_SOURCES[1]
    seed.parent.mkdir(parents=True, exist_ok=True)
    seed.write_text("ROLES = 1\n")
    first = t.fingerprint(root)
    seed.write_text("ROLES = 2\n")
    assert t.fingerprint(root) != first


def test_seeding_sources_exist_and_cover_every_post_migrate_receiver() -> None:
    for name in t.SEEDING_SOURCES:
        assert (t._ROOT / name).exists(), f"{name} renamed? update SEEDING_SOURCES"
    for apps_py in (t._ROOT / "apps").glob("*/apps.py"):
        if "post_migrate.connect" in apps_py.read_text():
            assert str(apps_py.relative_to(t._ROOT)) in t.SEEDING_SOURCES
    for signals_py in (t._ROOT / "apps").glob("*/signals.py"):
        if "post_migrate" in signals_py.read_text():
            assert str(signals_py.relative_to(t._ROOT)) in t.SEEDING_SOURCES


def test_never_clones_onto_the_template_or_a_real_database() -> None:
    admin = FakeAdmin({t.TEMPLATE_NAME: t.comment_for("abc")})
    assert not t.prepare_clone(admin, t.TEMPLATE_NAME, "abc")
    with pytest.raises(ValueError, match="refusing"):
        t.prepare_clone(admin, "mpmv", "abc")
    assert admin.cloned == []
