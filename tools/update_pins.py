"""Find container image pins that Dependabot does not cover and bump tag and digest (OPS.15).

Dependabot's `docker` ecosystem reads only the Containerfile. This tool finds every other image
reference (Quadlet units, CI service images, `make db`), resolves the digest that the tag points
to today and rewrites the pin. The scheduled workflow `update-pins.yml` runs it once per image.

Usage:
    python tools/update_pins.py list               # one auto-bumpable image name per line
    python tools/update_pins.py manual             # pins in workflow files, bumped by hand
    python tools/update_pins.py bump IMAGE [--dry-run]   # rewrite every pin of IMAGE, print files
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parents[1]
# Files Dependabot's docker ecosystem already updates (tag and digest together).
DEPENDABOT_FILES = frozenset({"Containerfile"})
# Pins in these folders are never rewritten here: a push made with GITHUB_TOKEN cannot change
# workflow files (owner decision, option B). They are listed as manual instead.
MANUAL_DIRS = (".github/workflows",)
# Images built locally: nothing to resolve in a registry.
LOCAL_PREFIXES = ("localhost/", "mpmv-app")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
# One pattern per place an image reference can live; group 1 is the reference.
LINE_PATTERNS = (
    re.compile(r"^\s*image:\s*([^\s#]+)"),  # workflow services and steps
    re.compile(r"^FROM\s+(?:--\S+\s+)?([^\s]+)"),  # Containerfile
    re.compile(r"^Image=(\S+)"),  # Quadlet units
    re.compile(r"^[A-Z_]+_IMAGE\s*:?=\s*(\S+)"),  # Makefile variables
)
ACCEPT = ", ".join(
    (
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
    )
)


@dataclass(frozen=True)
class ImageRef:
    path: Path
    line: int
    reference: str
    name: str
    tag: str | None
    digest: str | None

    @property
    def pinned(self) -> bool:
        return (
            self.tag is not None and self.digest is not None and bool(DIGEST.fullmatch(self.digest))
        )


def scan_files(root: Path = ROOT) -> list[Path]:
    files = [root / "Containerfile", root / "Makefile"]
    files += sorted((root / "deploy" / "quadlet").glob("*.container"))
    files += sorted((root / ".github" / "workflows").glob("*.yml"))
    return [f for f in files if f.is_file()]


def parse_reference(path: Path, line: int, reference: str) -> ImageRef:
    """Split `[registry/]name[:tag][@digest]`; Docker Hub names get their full `docker.io/` form."""
    rest, _, digest = reference.partition("@")
    last = rest.rsplit("/", 1)[-1]
    name, tag = rest, None
    if ":" in last:
        name, _, tag = rest.rpartition(":")
    first, _, after = name.partition("/")
    if not after:
        name = f"docker.io/library/{name}"
    elif "." not in first and ":" not in first and first != "localhost":
        name = f"docker.io/{name}"
    return ImageRef(path, line, reference, name, tag, digest or None)


def is_manual(path: Path, root: Path = ROOT) -> bool:
    """True for files the workflow must not rewrite (workflow files)."""
    relative = path.relative_to(root).as_posix()
    return any(relative.startswith(f"{d}/") for d in MANUAL_DIRS)


def find_images(
    root: Path = ROOT, *, include_dependabot: bool = False, include_manual: bool = True
) -> list[ImageRef]:
    found: list[ImageRef] = []
    for path in scan_files(root):
        if not include_dependabot and path.name in DEPENDABOT_FILES:
            continue
        if not include_manual and is_manual(path, root):
            continue
        for number, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            for pattern in LINE_PATTERNS:
                match = pattern.match(text)
                if not match:
                    continue
                reference = match.group(1)
                if reference.startswith(LOCAL_PREFIXES) or "$" in reference:
                    continue
                found.append(parse_reference(path, number, reference))
    return found


def registry_parts(name: str) -> tuple[str, str]:
    """Return (registry host, repository path) for an image name."""
    first, _, rest = name.partition("/")
    if rest and ("." in first or ":" in first or first == "localhost"):
        host, repo = first, rest
    else:
        host, repo = "docker.io", name
    if host == "docker.io":
        host = "registry-1.docker.io"
        if "/" not in repo:
            repo = f"library/{repo}"
    return host, repo


def _open(url: str, headers: dict[str, str]) -> urllib.request.addinfourl:
    request = urllib.request.Request(url, method="HEAD", headers=headers)  # noqa: S310 (https registry URL built in this file)
    return urllib.request.urlopen(request, timeout=30)  # type: ignore[no-any-return]  # noqa: S310 (https registry URL built in this file)


def resolve_digest(name: str, tag: str) -> str:
    """Ask the registry which digest `name:tag` points to now (anonymous pull token)."""
    host, repo = registry_parts(name)
    url = f"https://{host}/v2/{repo}/manifests/{tag}"
    headers = {"Accept": ACCEPT}
    try:
        response = _open(url, headers)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
        challenge = error.headers.get("WWW-Authenticate", "")
        fields = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        token_url = (
            f"{fields['realm']}?service={fields.get('service', '')}&scope=repository:{repo}:pull"
        )
        with urllib.request.urlopen(token_url, timeout=30) as reply:  # noqa: S310 (https registry token URL from its own auth header)
            body = json.load(reply)
        headers["Authorization"] = f"Bearer {body.get('token') or body['access_token']}"
        response = _open(url, headers)
    digest = response.headers.get("Docker-Content-Digest", "")
    if not DIGEST.fullmatch(digest):
        raise RuntimeError(f"no digest returned for {name}:{tag}")
    return digest


MAX_TAG_PAGES = 50
_NEXT_LINK = re.compile(r'<([^>]+)>\s*;[^,]*\brel="?next"?')


def collect_tags(
    url: str,
    headers: dict[str, str],
    fetch: Callable[[str, dict[str, str]], tuple[list[str], str]],
    *,
    max_pages: int = MAX_TAG_PAGES,
) -> list[str]:
    """Read every page of a tag list by following `Link: <...>; rel="next"`.

    Stops with an error after `max_pages` instead of returning a partial list, because a missed
    newest tag would silently keep an old pin.
    """
    tags: list[str] = []
    for _ in range(max_pages):
        page, link = fetch(url, headers)
        tags += page
        match = _NEXT_LINK.search(link or "")
        if not match:
            return tags
        url = urljoin(url, match.group(1))
    raise RuntimeError(f"tag list of {url} has more than {max_pages} pages")


def _page(url: str, headers: dict[str, str]) -> tuple[list[str], str]:
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 (https registry URL built in this file)
    with urllib.request.urlopen(request, timeout=30) as reply:  # noqa: S310 (https registry URL built in this file)
        tags = [str(t) for t in json.load(reply).get("tags") or []]
        return tags, str(reply.headers.get("Link", ""))


def list_tags(name: str) -> list[str]:
    """All tags of an image (anonymous pull token), following the registry's pagination."""
    host, repo = registry_parts(name)
    url = f"https://{host}/v2/{repo}/tags/list?n=1000"
    headers = {"Accept": "application/json"}
    try:
        return collect_tags(url, headers, _page)
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
        fields = dict(re.findall(r'(\w+)="([^"]*)"', error.headers.get("WWW-Authenticate", "")))
        token_url = (
            f"{fields['realm']}?service={fields.get('service', '')}&scope=repository:{repo}:pull"
        )
        with urllib.request.urlopen(token_url, timeout=30) as reply:  # noqa: S310 (https registry token URL from its own auth header)
            body = json.load(reply)
        headers["Authorization"] = f"Bearer {body.get('token') or body['access_token']}"
        return collect_tags(url, headers, _page)


def replace_reference(line: str, reference: str, new: str) -> str:
    """Replace `reference` in `line` only where it is a whole token (`pg:17` not in `pg:17-alpine`)."""
    pattern = rf"(?<![\w./:@-]){re.escape(reference)}(?![\w./:@-])"
    return re.sub(pattern, lambda _: new, line, count=1)


_TAG = re.compile(r"^(\d+(?:\.\d+)*)(.*)$")


def newest_tag(tag: str, available: list[str]) -> str:
    """Highest tag of the same shape and major version; a one-part tag (`17`) never moves.

    Same shape means the same number of dotted parts and the same suffix (`-slim`), so
    `2.11.9` can become `2.12.0` but never `3.0.0` or `2.12`.
    """
    match = _TAG.match(tag)
    if not match or "." not in match.group(1):
        return tag
    parts = match.group(1).split(".")
    best = (tuple(int(p) for p in parts), tag)
    for candidate in available:
        other = _TAG.match(candidate)
        if not other or other.group(2) != match.group(2):
            continue
        numbers = other.group(1).split(".")
        if len(numbers) != len(parts) or numbers[0] != parts[0]:
            continue
        best = max(best, (tuple(int(n) for n in numbers), candidate))
    return best[1]


def bump(
    image: str,
    *,
    root: Path = ROOT,
    dry_run: bool = False,
    resolve: Callable[[str, str], str] = resolve_digest,
    tags: Callable[[str], list[str]] = list_tags,
) -> list[Path]:
    """Rewrite every pin of `image` to its newest tag and that tag's digest; return changed files."""
    changed: list[Path] = []
    refs = [r for r in find_images(root, include_manual=False) if r.name == image and r.tag]
    pins: dict[str, str] = {}
    for r in refs:
        old = str(r.tag)
        if old not in pins:
            tag = newest_tag(old, tags(r.name))
            pins[old] = f"{r.name}:{tag}@{resolve(r.name, tag)}"
    for path in sorted({r.path for r in refs}):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines(keepends=True)
        for r in (r for r in refs if r.path == path):
            lines[r.line - 1] = replace_reference(lines[r.line - 1], r.reference, pins[str(r.tag)])
        new = "".join(lines)
        if new != text:
            changed.append(path)
            if not dry_run:
                path.write_text(new, encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("manual")
    one = sub.add_parser("bump")
    one.add_argument("image")
    one.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "list":
        for name in sorted({r.name for r in find_images(include_manual=False) if r.tag}):
            print(name)
        return 0
    if args.command == "manual":
        for r in find_images(include_dependabot=False):
            if is_manual(r.path):
                print(f"{r.path.relative_to(ROOT)}:{r.line} {r.reference}")
        return 0
    for path in bump(args.image, dry_run=args.dry_run):
        print(path.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    sys.exit(main())
