"""Image import service (ING.6, spec 08): hash, storage, rendition, cover protection.

Takes photo bytes (`image_fetch` fetches them through the SSRF-guarded client) and puts them
through `apps.catalog.media`: the vendor's dedup by SHA-256, the SEC.2 image checks, the
`MediaImage` storage and the `core.render_image` job that makes the renditions. Nothing here
stores a file or renders by itself. A changed photo (same source reference, other hash) replaces
the old one; a cover a person locked is never replaced (`media.set_cover(automatic=True)`).
"""

import logging
import re
from collections import Counter
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from apps.catalog import media
from apps.catalog.models import Product, ProductImage
from apps.core.audit import AuditContext
from apps.core.changeset import ChangeSet
from apps.core.models import ImageLicence

from . import image_engine as engine

logger = logging.getLogger(__name__)


@dataclass
class ImageImportResult:
    plan: list[engine.PlannedImage]
    rejected: list[str] = field(default_factory=list)  # source references that failed the checks
    reasons: dict[str, str] = field(default_factory=dict)  # source reference -> why it failed
    # What the run changed, or in a dry run would change: the gallery rows created and removed
    # (the catalog media services' own change sets, merged; a dry run lists them from the plan).
    changes: ChangeSet = field(default_factory=ChangeSet)

    @property
    def counts(self) -> Counter[str]:
        actions = Counter(item.action for item in self.plan)
        actions[engine.REJECTED] = len(self.rejected)
        return actions


_REF = re.compile(
    r"^(?P<scheme>[A-Za-z][A-Za-z0-9+.-]*)://(?:[^/?#@]*@)?(?P<host>[^/?#]*)(?P<path>[^?#]*)"
)


def display_ref(ref: str) -> str:
    """A source reference without userinfo, query or fragment, for change sets and logs: a vendor
    URL may carry a token there. The stored reference (the dedup key) is not changed. No URL
    library here: this module imports no HTTP client (a test keeps it so)."""
    match = _REF.match(ref.strip())
    if match is None:
        return re.split(r"[?#]", ref, maxsplit=1)[0]
    return f"{match['scheme']}://{match['host']}{match['path']}"


def known_images(product: Product) -> list[engine.KnownImage]:
    """The product's own (neutral) gallery images that came from a source."""
    rows = ProductImage.objects.filter(product=product, variant=None, language=None).exclude(
        image__source_url=""
    )
    return [
        engine.KnownImage(
            row_id=row.pk,
            source_ref=row.image.source_url,
            source_hash=row.source_hash,
            is_cover=row.is_cover,
            cover_locked=row.cover_locked,
        )
        for row in rows.select_related("image")
    ]


def held_hashes(product: Product) -> set[str]:
    """Hashes of the neutral gallery's images without a source (hand uploads, `known_images`
    leaves them out): the same bytes from a source are a duplicate, not a second upload."""
    return set(
        ProductImage.objects.filter(
            product=product, variant=None, language=None, image__source_url=""
        )
        .exclude(source_hash="")
        .values_list("source_hash", flat=True)
    )


def import_product_images(
    product: Product,
    incoming: Sequence[engine.IncomingImage],
    *,
    licence: ImageLicence | None,
    author: str,
    ctx: AuditContext,
    dry_run: bool = False,
) -> ImageImportResult:
    """Bring the product's source-fed gallery in line with `incoming`.

    A dry run returns the plan and its `ChangeSet` and writes nothing. A file that fails the
    image checks, or cannot be decoded (a decompression bomb included), is rejected and the rest
    go on. Gallery changes are audited by the catalog media services.
    """
    result = ImageImportResult(
        plan=engine.plan_import(incoming, known_images(product), held_hashes(product))
    )
    if dry_run:
        _describe_plan(result)
        return result
    kept: list[engine.PlannedImage] = []
    with transaction.atomic():
        for item in result.plan:
            if item.action in (engine.UNCHANGED, engine.DUPLICATE):
                kept.append(item)
                continue
            reason = _apply(
                product, item, licence=licence, author=author, ctx=ctx, changes=result.changes
            )
            if reason:
                result.rejected.append(item.incoming.source_ref)
                result.reasons[item.incoming.source_ref] = reason
                continue
            kept.append(item)
    result.plan = kept
    return result


def _describe_plan(result: ImageImportResult) -> None:
    """The dry run's `ChangeSet`: a row per photo that would be added or replaced, a delete for
    the row a replacement drops and an update for the cover a new photo would take. The photo
    itself is not decoded here, so one that would fail the image checks still shows up (the real
    run rejects it). References are shown without query or fragment (`display_ref`).

    Known gap, the same in a real run: the retirements of `retire_missing` (a full import) are
    not part of this `ChangeSet`; that function returns a count only."""
    for item in result.plan:
        if item.action not in (engine.ADD, engine.REPLACE):
            continue
        photo = item.incoming
        label = display_ref(photo.source_ref)
        result.changes.create(
            media.IMAGE_MODEL,
            label,
            {"source_url": label, "source_hash": item.source_hash},
        )
        if item.takes_cover:
            result.changes.update(
                media.IMAGE_MODEL,
                label,
                {"is_cover": False, "cover_locked": False},
                {"is_cover": True, "cover_locked": False},
            )
        if item.drop_old and item.replaces is not None:
            result.changes.delete(media.IMAGE_MODEL, f"#{item.replaces}", {"id": item.replaces})


_MAGIC = (
    (b"\xff\xd8\xff", "jpg"),
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)


def _file_name(item: engine.PlannedImage) -> str:
    """A neutral name with the extension the bytes' signature says: the upload checks (SEC.2)
    compare the name's extension with the content, and the source's own name is never used.
    The signature is read from the first bytes, so nothing is decoded here. Formats outside
    JPEG, PNG, GIF and WebP (SVG included) are out of scope for the import and get `.bin`."""
    data = item.incoming.data
    kind = next((ext for magic, ext in _MAGIC if data.startswith(magic)), "")
    if not kind and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = "webp"
    return f"{item.source_hash[:16]}.{kind or 'bin'}"


def _apply(
    product: Product,
    item: engine.PlannedImage,
    *,
    licence: ImageLicence | None,
    author: str,
    ctx: AuditContext,
    changes: ChangeSet,
) -> str:
    """Carry out one planned photo; returns why it was rejected, or "" when it went in. The
    change sets of the media services it calls are added to `changes`."""
    photo = item.incoming
    try:
        with transaction.atomic():
            uploaded = media.upload_image(
                product,
                file=ContentFile(photo.data, name=_file_name(item)),
                title=photo.title,
                licence=licence,
                author=author,
                source_url=photo.source_ref,
                ctx=ctx,
                reuse_library=False,
            )
    except (
        ValidationError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        UnidentifiedImageError,
        OSError,
    ) as error:
        reason = (
            "; ".join(error.messages)
            if isinstance(error, ValidationError)
            else type(error).__name__
        )
        logger.info("ingest image rejected: %s (%s)", display_ref(photo.source_ref), reason)
        return reason
    changes.changes.extend(uploaded.changes)
    # The gallery refuses a second row with the same bytes, so this is exactly the new row.
    new = ProductImage.objects.get(
        product=product, variant=None, language=None, source_hash=item.source_hash
    )
    if item.takes_cover:
        changes.changes.extend(media.set_cover(new, ctx=ctx, automatic=True).changes)
    if item.drop_old and item.replaces is not None:
        old = ProductImage.objects.filter(pk=item.replaces).first()
        if old is not None:
            changes.changes.extend(media.delete_image(old, ctx=ctx).changes)
    return ""


def retire_missing(
    product: Product,
    offered_refs: Collection[str],
    *,
    offered_hashes: Collection[str] = (),
    ctx: AuditContext,
    dry_run: bool = False,
) -> int:
    """Detach the product's source-fed photos that the source no longer offers (a full import).

    The gallery row goes through `media.delete_image` (audited); the library entry stays, as
    for any removal. A locked cover and hand uploads stay. Returns how many were (or, in a dry
    run, would be) retired. `offered_hashes` are the bytes still offered: a row with one of them
    stays even when its reference is gone (the same picture under a new reference)."""
    rows = engine.plan_retirement(known_images(product), offered_refs, offered_hashes)
    if dry_run:
        return len(rows)
    with transaction.atomic():
        for row in ProductImage.objects.filter(pk__in=rows).order_by("position", "pk"):
            media.delete_image(row, ctx=ctx)
    return len(rows)
