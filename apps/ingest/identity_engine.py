"""Pure identity heuristics of the daily report (ING.17, parity for ING.10): a product-line
word that changes in a title, and one supplier page shared by two products (a copied page).
Both open an `identity_change` review item; `reason` in the payload tells them apart. No ORM,
no Django: the services load the rows and call these functions."""

import re
from collections import defaultdict
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from typing import Any, Final, Literal
from urllib.parse import urlsplit

KIND: Final = "identity_change"

type IdentityReason = Literal["product_line", "shared_page"]


@dataclass(frozen=True)
class PageRef:
    """A supplier item as the shared-page check sees it; `ref` is the caller's handle."""

    ref: int
    product_id: int | None
    url: str


@dataclass(frozen=True)
class IdentityFinding:
    ref: int
    reason: IdentityReason
    payload: dict[str, Any] = field(default_factory=dict)
    kind: str = KIND


def line_words(title: str, lines: Collection[str]) -> frozenset[str]:
    """The product-line words (whole words, any case) that the title carries."""
    words = set(re.findall(r"\w+", title.casefold()))
    return frozenset(line.casefold() for line in lines if line.casefold() in words)


def product_line_change(
    ref: int, old_title: str, new_title: str, lines: Collection[str]
) -> IdentityFinding | None:
    """A finding when the product-line words of the title differ between two observations."""
    old, new = line_words(old_title, lines), line_words(new_title, lines)
    if not old_title.strip() or old == new:
        return None
    return IdentityFinding(
        ref,
        "product_line",
        {
            "old_title": old_title,
            "new_title": new_title,
            "old_lines": sorted(old),
            "new_lines": sorted(new),
        },
    )


def _page_key(url: str) -> str:
    parts = urlsplit(url.strip())
    return f"{(parts.hostname or '').casefold()}{parts.path.rstrip('/')}"


def shared_pages(pages: Sequence[PageRef]) -> list[IdentityFinding]:
    """A finding for every item whose page address is also the address of an item of another
    product. Unlinked items and the same product twice are not a copied page."""
    groups: dict[str, list[PageRef]] = defaultdict(list)
    for page in pages:
        if page.product_id is not None:
            groups[_page_key(page.url)].append(page)
    findings: list[IdentityFinding] = []
    for key, group in groups.items():
        product_ids = sorted({p.product_id for p in group if p.product_id is not None})
        if len(product_ids) < 2:
            continue
        findings += [
            IdentityFinding(p.ref, "shared_page", {"page": key, "product_ids": product_ids})
            for p in group
        ]
    return sorted(findings, key=lambda f: f.ref)
