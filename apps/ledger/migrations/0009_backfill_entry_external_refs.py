"""PAY.8: backfill the provider reference of transfer reversals that a retry finished before the
link existed. Until then the retry kept the reference only in its `ledger.refund_reversal_done`
audit entry (`after.reversal_refs`); this writes one `EntryExternalRef` per such entry whose
reversal line has no reference, with the audit entry's time. Idempotent: a line already linked,
or holding its own reference, is skipped, so a second run writes nothing. The source audit entry
stays the record of the change, so no new audit entry is written. The reverse does nothing: the
links are append-only and stay.
"""

import uuid
from typing import Any

from django.db import migrations

REVERSAL_DONE = "ledger.refund_reversal_done"
REFUND_MODEL = "ledger.refund"


def backfill(apps: Any, schema_editor: Any) -> None:
    audit_log = apps.get_model("core", "AuditLog")
    refund_model = apps.get_model("ledger", "Refund")
    entry_model = apps.get_model("ledger", "LedgerEntry")
    link_model = apps.get_model("ledger", "EntryExternalRef")
    done = audit_log.objects.filter(action=REVERSAL_DONE, target_model=REFUND_MODEL).order_by("id")
    for log in done.iterator():
        refs = (log.after or {}).get("reversal_refs") or []
        ref = refs[0] if refs and isinstance(refs[0], str) else ""
        if not ref or len(ref) > 128:
            continue
        try:
            refund_id = uuid.UUID(log.target_key)
        except ValueError:
            continue
        refund = refund_model.objects.filter(public_id=refund_id).first()
        if refund is None:
            continue
        line = entry_model.objects.filter(
            idempotency_key=f"refund:{refund.public_id}:transfer_reversal",
            kind="transfer_reversal",
            external_ref="",
        ).first()
        if line is None or link_model.objects.filter(entry=line).exists():
            continue
        link_model.objects.create(
            entry=line, external_ref=ref, origin="backfill", recorded_at=log.created_at
        )


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0035_platformoperator_business_time_zone"),
        ("ledger", "0008_entry_external_ref"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
