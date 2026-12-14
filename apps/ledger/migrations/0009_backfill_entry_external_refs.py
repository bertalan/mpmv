"""PAY.8: backfill the provider reference of transfer reversals that a retry finished before the
link existed. Until then the retry kept the reference only in its `ledger.refund_reversal_done`
audit entry (`after.reversal_refs`, a list of strings whose first element is the reversal of the
refund's one transfer); this writes one `EntryExternalRef` per refund whose reversal line has no
reference, with the audit entry's time. The source audit entry stays the record of the change,
so a link written here has no new audit entry.

Nothing is guessed. An entry of another shape, a refund that does not resolve, a line already
holding its own reference and the like are skipped, and each kind of skip is counted. A conflict
(two retry entries of one refund naming different references, one reference named by the
entries of several refunds, a reference already linked to another entry, a line already linked
to another reference) links nothing for that refund (for a shared reference: for any of the
refunds that name it, since the audit order does not tell which one is right): it is
counted and audited as `ledger.external_ref_backfill_conflict` for staff, and the migration
completes (owner choice: a conflict is reported, it does not block the deploy). The counts are
printed when the migration runs. Idempotent: a second run writes no link and no new conflict
entry.

The reverse does nothing. Rolling back to 0007 drops the table, and so the links (owner choice:
acceptable, because the references stay in the audit trail and this migration links them again
going forward).
"""

import uuid
from collections import Counter
from typing import Any

from django.db import migrations

REVERSAL_DONE = "ledger.refund_reversal_done"
CONFLICT = "ledger.external_ref_backfill_conflict"
REFUND_MODEL = "ledger.refund"
EXTERNAL_REF_MAX = 128
ACTOR = "system:migration-ledger-0009"

# What a run counts. The shape skips count retry entries; the others count refunds.
LINKED = "linked"
SKIP_MALFORMED = "skipped_malformed"  # `after` not an object, refs not a list of strings
SKIP_NO_REF = "skipped_no_ref"  # an empty list or an empty first reference
SKIP_REF_TOO_LONG = "skipped_ref_too_long"
SKIP_REPEATED = "skipped_repeated_entry"  # another retry entry naming the same reference
SKIP_BAD_TARGET = "skipped_bad_target_key"  # the target key is not a refund id
SKIP_NO_REFUND = "skipped_refund_not_found"
SKIP_NO_LINE = "skipped_no_reversal_line"  # the refund posted no reversal line
SKIP_OWN_REF = "skipped_line_has_own_ref"  # the reversal succeeded first time
SKIP_LINKED = "skipped_already_linked"  # linked to this same reference already
CONFLICT_REFS = "conflict_differing_refs"
CONFLICT_REF_SHARED = "conflict_ref_shared_by_refunds"
CONFLICT_REF_IN_USE = "conflict_ref_linked_elsewhere"
CONFLICT_LINE_LINKED = "conflict_line_linked_to_other_ref"


def _first_ref(after: object) -> tuple[str, str]:
    """(the reference, "") or ("", the skip kind): only the shape the retry writes is read."""
    if not isinstance(after, dict):
        return "", SKIP_MALFORMED
    refs = after.get("reversal_refs")
    if not isinstance(refs, list) or not all(isinstance(ref, str) for ref in refs):
        return "", SKIP_MALFORMED
    if not refs or not refs[0]:
        return "", SKIP_NO_REF
    if len(refs[0]) > EXTERNAL_REF_MAX:
        return "", SKIP_REF_TOO_LONG
    return refs[0], ""


def run(apps: Any) -> Counter[str]:
    """Link what can be linked; returns the count of each outcome."""
    audit_log = apps.get_model("core", "AuditLog")
    refund_model = apps.get_model("ledger", "Refund")
    entry_model = apps.get_model("ledger", "LedgerEntry")
    link_model = apps.get_model("ledger", "EntryExternalRef")
    counts: Counter[str] = Counter()
    by_refund: dict[str, list[tuple[str, Any]]] = {}
    done = audit_log.objects.filter(action=REVERSAL_DONE, target_model=REFUND_MODEL).order_by("id")
    for log in done.iterator():
        ref, skip = _first_ref(log.after)
        if skip:
            counts[skip] += 1
        else:
            by_refund.setdefault(log.target_key, []).append((ref, log))
    named_by: dict[str, set[str]] = {}
    for target_key, found in by_refund.items():
        for ref, _ in found:
            named_by.setdefault(ref, set()).add(target_key)
    for target_key, found in by_refund.items():
        refs = list(dict.fromkeys(ref for ref, _ in found))
        sources = [log for _, log in found]
        counts[SKIP_REPEATED] += len(found) - len(refs)
        try:
            refund_id = uuid.UUID(target_key)
        except ValueError:
            counts[SKIP_BAD_TARGET] += 1
            continue
        refund = refund_model.objects.filter(public_id=refund_id).first()
        if refund is None:
            counts[SKIP_NO_REFUND] += 1
            continue
        line = entry_model.objects.filter(
            idempotency_key=f"refund:{refund.public_id}:transfer_reversal",
            kind="transfer_reversal",
        ).first()
        if line is None:
            counts[SKIP_NO_LINE] += 1
            continue
        if line.external_ref:
            counts[SKIP_OWN_REF] += 1
            continue
        if len(refs) > 1:
            _conflict(audit_log, target_key, sources, CONFLICT_REFS, refs, counts)
            continue
        ref = refs[0]
        if len(named_by[ref]) > 1:
            shared = sorted(named_by[ref] - {target_key})
            _conflict(audit_log, target_key, sources, CONFLICT_REF_SHARED, refs, counts, shared)
            continue
        own = link_model.objects.filter(entry=line).first()
        if own is not None:
            if own.external_ref == ref:
                counts[SKIP_LINKED] += 1
            else:
                refs = [own.external_ref, ref]
                _conflict(audit_log, target_key, sources, CONFLICT_LINE_LINKED, refs, counts)
            continue
        if link_model.objects.filter(external_ref=ref).exists():
            _conflict(audit_log, target_key, sources, CONFLICT_REF_IN_USE, refs, counts)
            continue
        link_model.objects.create(
            entry=line, external_ref=ref, origin="backfill", recorded_at=sources[0].created_at
        )
        counts[LINKED] += 1
    return counts


def _conflict(
    audit_log: Any,
    target_key: str,
    sources: list[Any],
    kind: str,
    refs: list[str],
    counts: Counter[str],
    shared_with: list[str] | None = None,
) -> None:
    """Count the conflict and audit it once for staff; the refund stays unlinked."""
    counts[kind] += 1
    after: dict[str, object] = {
        "conflict": kind,
        "refs": refs,
        "audit_entries": [str(log.public_id) for log in sources],
    }
    if shared_with:
        after["shared_with_refunds"] = shared_with
    if audit_log.objects.filter(
        action=CONFLICT, target_model=REFUND_MODEL, target_key=target_key, after=after
    ).exists():
        return
    audit_log.objects.create(
        actor_label=ACTOR,
        source="system",
        action=CONFLICT,
        target_model=REFUND_MODEL,
        target_key=target_key,
        before=None,
        after=after,
        vendor_key=sources[0].vendor_key,
    )


def backfill(apps: Any, schema_editor: Any) -> None:
    counts = run(apps)
    if counts:
        report = ", ".join(f"{kind}={n}" for kind, n in sorted(counts.items()))
        print(f"\n  ledger 0009 external ref backfill: {report}")  # noqa: T201


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0035_platformoperator_business_time_zone"),
        ("ledger", "0008_entry_external_ref"),
    ]

    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
