"""OPS.15: every container image is pinned by digest and covered by Dependabot or update-pins."""

import importlib.util
import re
import sys
from pathlib import Path
from typing import Any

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
# ci.yml is owned by another task and still has bare `postgres:17` service images; the first
# workflow run pins them. Remove this exemption once that PR has merged.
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
    by_workflow = {i.name for i in update_pins.find_images()}
    by_dependabot = {i.name for i in _all_images() if i.path.name in update_pins.DEPENDABOT_FILES}
    names = {i.name for i in _all_images()}
    assert names <= by_workflow | by_dependabot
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
