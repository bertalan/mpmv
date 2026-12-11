"""Pure plan of an image import (ING.6, spec 08): hash comparison and cover protection.

No ORM, no I/O. The service (`images.py`) feeds it the photos a source offers and the images
the gallery already holds from that source, and carries out the plan through the catalog media
services (`apps.catalog.media`), so storage, renditions and cover rules live in one place.
"""

import hashlib
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass

ADD = "add"
UNCHANGED = "unchanged"
REPLACE = "replace"
DUPLICATE = "duplicate"
REJECTED = "rejected"  # set by the service when a file fails the image checks


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class IncomingImage:
    """A photo a source offers. `source_ref` is its stable identity at the source (URL or id)."""

    source_ref: str
    data: bytes
    title: str


@dataclass(frozen=True)
class KnownImage:
    """A gallery image that came from the source (`source_ref` equals the library entry's
    source URL)."""

    row_id: int
    source_ref: str
    source_hash: str
    is_cover: bool
    cover_locked: bool


@dataclass(frozen=True)
class PlannedImage:
    incoming: IncomingImage
    action: str
    source_hash: str
    replaces: int | None = None  # the known row a changed photo supersedes
    drop_old: bool = False  # remove that row after the new photo is in
    takes_cover: bool = False  # make the new photo the cover (automatic, never locked)


def plan_import(
    incoming: Sequence[IncomingImage],
    known: Sequence[KnownImage],
    held_hashes: Collection[str] = (),
) -> list[PlannedImage]:
    """One planned action per incoming photo, in order.

    Same reference and hash: unchanged. Same reference, other hash: replace. New reference: add.
    Bytes already in the gallery or earlier in this batch: duplicate (stored once). Cover
    `held_hashes` are bytes the gallery holds without a source reference (a hand upload): they
    count as already stored. Cover
    protection: a locked cover is never dropped nor taken over; an unlocked cover passes to the
    photo that replaces it; a gallery without a cover gives it to its first new photo.
    """
    by_ref = {item.source_ref: item for item in known}
    seen = {item.source_hash for item in known} | set(held_hashes)
    has_cover = any(item.is_cover for item in known)
    plan: list[PlannedImage] = []
    for photo in incoming:
        digest = sha256_hex(photo.data)
        old = by_ref.get(photo.source_ref)
        if old is not None and old.source_hash == digest:
            plan.append(PlannedImage(photo, UNCHANGED, digest))
            continue
        if digest in seen:
            plan.append(PlannedImage(photo, DUPLICATE, digest))
            continue
        seen.add(digest)
        if old is not None:
            locked = old.is_cover and old.cover_locked
            plan.append(
                PlannedImage(
                    photo,
                    REPLACE,
                    digest,
                    replaces=old.row_id,
                    drop_old=not locked,
                    takes_cover=old.is_cover and not locked,
                )
            )
            continue
        plan.append(PlannedImage(photo, ADD, digest, takes_cover=not has_cover))
        has_cover = True
    return plan


def counts(actions: Sequence[str]) -> Counter[str]:
    return Counter(actions)


def plan_retirement(
    known: Sequence[KnownImage],
    offered_refs: Collection[str],
    offered_hashes: Collection[str] = (),
) -> list[int]:
    """Row ids of source-fed gallery images the source no longer offers, to detach on a full
    import. A cover a person locked stays (the vendor chose it); hand uploads are never in
    `known`. The offered references include the photos that failed to fetch: a failed fetch is
    not a withdrawal. A row whose bytes are still offered under another reference stays: the
    picture is still in the offer, so the product must not lose it (same bytes, new reference)."""
    return [
        item.row_id
        for item in known
        if item.source_ref not in offered_refs
        and item.source_hash not in offered_hashes
        and not (item.is_cover and item.cover_locked)
    ]
