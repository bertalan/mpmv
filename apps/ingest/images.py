"""Image import service (ING.6, spec 08): hash, storage, rendition, cover protection.

Takes photo bytes (fetching them is a later slice, through the SSRF-guarded client) and puts them
through `apps.catalog.media`: the vendor's dedup by SHA-256, the SEC.2 image checks, the
`MediaImage` storage and the `core.render_image` job that makes the renditions. Nothing here
stores a file or renders by itself. A changed photo (same source reference, other hash) replaces
the old one; a cover a person locked is never replaced (`media.set_cover(automatic=True)`).
"""

import io
import logging
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from apps.catalog import media
from apps.catalog.models import Product, ProductImage
from apps.core.audit import AuditContext
from apps.core.models import ImageLicence

from . import image_engine as engine

logger = logging.getLogger(__name__)


@dataclass
class ImageImportResult:
    plan: list[engine.PlannedImage]
    rejected: list[str] = field(default_factory=list)  # source references that failed the checks

    @property
    def counts(self) -> Counter[str]:
        actions = Counter(item.action for item in self.plan)
        actions[engine.REJECTED] = len(self.rejected)
        return actions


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

    A dry run returns the plan and writes nothing. A file that fails the image checks is
    rejected and the rest go on. Gallery changes are audited by the catalog media services.
    """
    result = ImageImportResult(plan=engine.plan_import(incoming, known_images(product)))
    if dry_run:
        return result
    kept: list[engine.PlannedImage] = []
    with transaction.atomic():
        for item in result.plan:
            if item.action in (engine.UNCHANGED, engine.DUPLICATE):
                kept.append(item)
                continue
            if not _apply(product, item, licence=licence, author=author, ctx=ctx):
                result.rejected.append(item.incoming.source_ref)
                continue
            kept.append(item)
    result.plan = kept
    return result


def _file_name(item: engine.PlannedImage) -> str:
    """A neutral name with the extension the bytes themselves say: the upload checks (SEC.2)
    compare the name's extension with the content, and the source's own name is never used."""
    try:
        with Image.open(io.BytesIO(item.incoming.data)) as probe:
            kind = (probe.format or "").lower()
    except (UnidentifiedImageError, OSError):
        kind = ""
    return f"{item.source_hash[:16]}.{ {'jpeg': 'jpg'}.get(kind, kind) or 'bin' }"


def _apply(
    product: Product,
    item: engine.PlannedImage,
    *,
    licence: ImageLicence | None,
    author: str,
    ctx: AuditContext,
) -> bool:
    photo = item.incoming
    try:
        with transaction.atomic():
            media.upload_image(
                product,
                file=ContentFile(photo.data, name=_file_name(item)),
                title=photo.title,
                licence=licence,
                author=author,
                source_url=photo.source_ref,
                ctx=ctx,
            )
    except ValidationError as error:
        logger.info("ingest image rejected: %s (%s)", photo.source_ref, error.messages)
        return False
    new = ProductImage.objects.filter(product=product, source_hash=item.source_hash).latest("pk")
    if item.takes_cover:
        media.set_cover(new, ctx=ctx, automatic=True)
    if item.drop_old and item.replaces is not None:
        old = ProductImage.objects.filter(pk=item.replaces).first()
        if old is not None:
            media.delete_image(old, ctx=ctx)
    return True
