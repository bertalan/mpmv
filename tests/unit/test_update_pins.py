"""OPS.15: every container image is pinned by digest and covered by Dependabot or update-pins."""

import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("update_pins", ROOT / "tools" / "update_pins.py")
assert _spec is not None
assert _spec.loader is not None
update_pins = importlib.util.module_from_spec(_spec)
sys.modules["update_pins"] = update_pins
_spec.loader.exec_module(update_pins)

WORKFLOW = ROOT / ".github" / "workflows" / "update-pins.yml"
DEPENDABOT = ROOT / ".github" / "dependabot.yml"
GUIDE = ROOT / "docs" / "dev" / "dependency-updates.md"
NEW = "b" * 64
# ci.yml is owned by another task and still has bare `postgres:17` service images. Workflow files
# are bumped by hand (option B), so lane-a pins them; remove this exemption once that has merged.
UNPINNED_UNTIL_FIRST_RUN = {"ci.yml"}


def _all_images() -> list[Any]:
    images: list[Any] = update_pins.find_images(include_dependabot=True)
    return images


def test_every_image_is_pinned_by_tag_and_digest() -> None:
    images = _all_images()
    assert images, "the scan found nothing: its patterns are broken"
    unpinned = [
        f"{i.path.relative_to(ROOT)}:{i.line} {i.reference}"
        for i in images
        if not i.pinned and i.path.name not in UNPINNED_UNTIL_FIRST_RUN
    ]
    assert unpinned == []


def test_every_image_is_covered_by_dependabot_or_the_workflow() -> None:
    config = yaml.safe_load(DEPENDABOT.read_text(encoding="utf-8"))
    docker = [u for u in config["updates"] if u["package-ecosystem"] == "docker"]
    assert [u["directory"] for u in docker] == ["/"]  # Dependabot reads the Containerfile only
    by_workflow = {i.name for i in update_pins.find_images(include_manual=False)}
    by_hand = {i.name for i in update_pins.find_images() if update_pins.is_manual(i.path)}
    by_dependabot = {i.name for i in _all_images() if i.path.name in update_pins.DEPENDABOT_FILES}
    names = {i.name for i in _all_images()}
    assert names <= by_workflow | by_dependabot | by_hand
    assert {"docker.io/library/caddy", "docker.io/library/postgres"} <= by_workflow


def test_workflow_permissions_triggers_and_pinned_actions() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    triggers = data.get("on", data.get(True))
    assert "workflow_dispatch" in triggers
    assert triggers["schedule"][0]["cron"]
    assert data["permissions"] == {"contents": "write", "pull-requests": "write"}
    for job in data["jobs"].values():
        assert "permissions" not in job or set(job["permissions"]) <= {"contents", "pull-requests"}
    uses = re.findall(r"uses:\s*(\S+)", text)
    assert uses
    assert all(re.search(r"@[0-9a-f]{40}$", u) for u in uses)
    assert "pre-commit autoupdate" in text
    assert "update_pins.py" in text


def test_workflow_uses_github_token_only_and_lists_manual_pins() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "secrets." not in text
    assert "update_pins.py manual" in text
    assert "GITHUB_STEP_SUMMARY" in text
    assert "${{ matrix.image }}" not in "".join(
        line for line in text.splitlines() if "run:" in line
    )


def test_guide_lists_no_manual_bumps() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert "still bumped by hand" not in text
    assert "update-pins.yml" in text


def test_bump_moves_tag_and_digest_together(tmp_path: Path) -> None:
    quadlet = tmp_path / "deploy" / "quadlet"
    quadlet.mkdir(parents=True)
    unit = quadlet / "web.container"
    unit.write_text(f"[Container]\nImage=docker.io/library/caddy:2.11.9@sha256:{'a' * 64}\n")
    changed = update_pins.bump(
        "docker.io/library/caddy",
        root=tmp_path,
        resolve=lambda name, tag: f"sha256:{NEW}",
        tags=lambda name: ["2.11.9", "2.12.1", "2.12", "3.0.0", "2.12.1-alpine"],
    )
    assert changed == [unit]
    assert unit.read_text().endswith(f"caddy:2.12.1@sha256:{NEW}\n")


def test_floating_major_keeps_its_tag_and_gets_a_digest(tmp_path: Path) -> None:
    make = tmp_path / "Makefile"
    make.write_text("DB_IMAGE     := docker.io/library/postgres:17\n")
    update_pins.bump(
        "docker.io/library/postgres",
        root=tmp_path,
        resolve=lambda name, tag: f"sha256:{NEW}",
        tags=lambda name: ["17", "18"],
    )
    assert make.read_text() == f"DB_IMAGE     := docker.io/library/postgres:17@sha256:{NEW}\n"


def test_newest_tag_never_crosses_major_or_shape() -> None:
    assert update_pins.newest_tag("17", ["18"]) == "17"
    tags = ["1.2.4", "1.3.0-slim", "2.0.0-slim"]
    assert update_pins.newest_tag("1.2.3-slim", tags) == "1.3.0-slim"


def test_workflow_file_pins_are_manual_and_never_rewritten(tmp_path: Path) -> None:
    workflows = tmp_path / ".github" / "workflows"
    workflows.mkdir(parents=True)
    old = f"docker.io/library/postgres:17@sha256:{'a' * 64}"
    ci = workflows / "ci.yml"
    ci.write_text(f"jobs:\n  t:\n    services:\n      db:\n        image: {old}\n")
    make = tmp_path / "Makefile"
    make.write_text("DB_IMAGE := docker.io/library/postgres:17\n")
    changed = update_pins.bump(
        "docker.io/library/postgres",
        root=tmp_path,
        resolve=lambda name, tag: f"sha256:{NEW}",
        tags=lambda name: ["17"],
    )
    assert changed == [make]
    assert old in ci.read_text()
    manual = [
        i for i in update_pins.find_images(tmp_path) if update_pins.is_manual(i.path, tmp_path)
    ]
    assert [(i.path, i.line, i.reference) for i in manual] == [(ci, 5, old)]
    assert update_pins.find_images(tmp_path, include_manual=False)[0].path == make


def test_guide_states_option_b() -> None:
    text = GUIDE.read_text(encoding="utf-8")
    assert "GITHUB_TOKEN" in text
    assert "close and reopen" in text
    assert "`.github/workflows/`" in text


def test_bump_replaces_only_the_exact_reference(tmp_path: Path) -> None:
    make = tmp_path / "Makefile"
    make.write_text(
        "DB_IMAGE     := docker.io/library/postgres:17\n"
        "ALT_IMAGE    := docker.io/library/postgres:17-alpine\n"
        "# docker.io/library/postgres:17 stays in this comment\n"
    )
    update_pins.bump(
        "docker.io/library/postgres",
        root=tmp_path,
        resolve=lambda name, tag: f"sha256:{NEW}",
        tags=lambda name: ["17", "17-alpine"],
    )
    lines = make.read_text().splitlines()
    assert lines[0] == f"DB_IMAGE     := docker.io/library/postgres:17@sha256:{NEW}"
    assert lines[1] == f"ALT_IMAGE    := docker.io/library/postgres:17-alpine@sha256:{NEW}"
    assert lines[2] == "# docker.io/library/postgres:17 stays in this comment"


def test_replace_reference_respects_token_boundaries() -> None:
    replace = update_pins.replace_reference
    assert replace("a postgres:17-alpine b", "postgres:17", "X") == "a postgres:17-alpine b"
    assert replace("a postgres:17 b", "postgres:17", "X") == "a X b"
    assert replace("image: 'postgres:17'", "postgres:17", "X") == "image: 'X'"
    assert replace("a mypostgres:17", "postgres:17", "X") == "a mypostgres:17"


def _pager(pages: dict[str, tuple[list[str], str]]) -> Any:
    calls: list[str] = []

    def fetch(url: str, headers: dict[str, str]) -> tuple[list[str], str]:
        calls.append(url)
        return pages[url]

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def test_tag_pages_follow_the_link_header() -> None:
    first = "https://r.example/v2/x/tags/list?n=2"
    fetch = _pager(
        {
            first: (["1.0.0", "1.1.0"], '</v2/x/tags/list?n=2&last=1.1.0>; rel="next"'),
            "https://r.example/v2/x/tags/list?n=2&last=1.1.0": (["2.0.0"], ""),
        }
    )
    assert update_pins.collect_tags(first, {}, fetch) == ["1.0.0", "1.1.0", "2.0.0"]
    assert len(fetch.calls) == 2


def test_tag_pages_have_a_cap() -> None:
    url = "https://r.example/v2/x/tags/list?n=1"

    def endless(u: str, headers: dict[str, str]) -> tuple[list[str], str]:
        return ["1.0.0"], f'<{url}>; rel="next"'

    with pytest.raises(RuntimeError, match="pages"):
        update_pins.collect_tags(url, {}, endless, max_pages=3)
