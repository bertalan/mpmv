"""ARC.18 guard: every mutating service accepts `dry_run` (spec 01 §1.3, "Dry-run").

A public function of a service module is *mutating* when it writes through the
ORM: it calls `save`, `delete`, `create`, `bulk_create`, `bulk_update`, `get_or_create`,
`update_or_create` (or their async forms), or `update` on a queryset, directly or through a
function of the same module. Such a service must take `dry_run`, or take the caller's
`ChangeSet` (it then belongs to the caller's dry run), or be one of the accepted exceptions
below.

Scan rule: every module under `apps/<app>/` (the package root and its sub-packages) is a
service module unless it is excluded by kind (engines, views, admin, forms, URLs, app config,
system checks, models, migrations, tests, management commands, template tags). A new helper
module is therefore held to the rule from its first commit.

The exceptions are the owner's list (decision Q-18): telemetry, throttle counters, one-time code
consumption and migration hooks; plus two kinds that keep the scan honest: services that run
inside a transaction that is always rolled back, and real mutating services that still need
`dry_run` and a `ChangeSet` (ARC.18 follow-up). The same list is the "Dry-run exceptions" table
of spec 01 §1.3; the last test keeps the two in step. The scan is a heuristic on the source: it
catches direct ORM write calls (`save`, `delete`, `create`, `update` on a queryset, ...), also
through a function of the same module, but not a write made only through another module's
service; a reviewer still reads the rest.
"""

import ast
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Final

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = ROOT / "docs" / "spec" / "01-stack-and-architecture.md"

TELEMETRY: Final = "telemetry"
THROTTLE: Final = "throttle counter"
ONE_TIME_CODE: Final = "one-time code"
MIGRATION_HOOK: Final = "migration hook"
ROLLED_BACK: Final = "rolled back"
FOLLOW_UP: Final = "follow-up"
CATEGORIES: Final = frozenset(
    {TELEMETRY, THROTTLE, ONE_TIME_CODE, MIGRATION_HOOK, ROLLED_BACK, FOLLOW_UP}
)

# Mutating services without `dry_run`, with their category and the reason (spec 01 §1.3).
DRY_RUN_EXCEPTIONS: Final[dict[str, tuple[str, str]]] = {
    "apps.accounts.services.start_totp_enrolment": (
        ONE_TIME_CODE,
        "creates the pending device with a fresh secret; a preview would issue one too",
    ),
    "apps.accounts.services.confirm_totp_device": (
        ONE_TIME_CODE,
        "verifying the code consumes it",
    ),
    "apps.accounts.services.use_recovery_code": (
        ONE_TIME_CODE,
        "verifying a recovery code consumes it",
    ),
    "apps.accounts.services.register_passkey": (
        ONE_TIME_CODE,
        "stores a registration whose one-time WebAuthn challenge is already spent",
    ),
    "apps.accounts.services.authenticate_passkey": (
        ONE_TIME_CODE,
        "spends the one-time WebAuthn challenge and advances the signature counter",
    ),
    "apps.accounts.services.issue_action_token": (
        ONE_TIME_CODE,
        "issues a single-use link; recording its generation is what revokes the older links",
    ),
    "apps.accounts.services.redeem_action_token": (
        ONE_TIME_CODE,
        "spends the single sign-in use of a secure action link (CORE.15)",
    ),
    "apps.accounts.services.enrol_totp_key": (
        ONE_TIME_CODE,
        "stores an authenticator key whose first code was just checked (VEN.24 claim page)",
    ),
    "apps.accounts.services.spend_email_bound_link": (
        ONE_TIME_CODE,
        "spends the single use of an email-bound secure action link (VEN.24)",
    ),
    "apps.accounts.services.spend_session_free_link": (
        ONE_TIME_CODE,
        "spends the single use of a session-free secure action link (CORE.33 password reset)",
    ),
    "apps.vendors.services.confirm_claim_identity": (
        THROTTLE,
        "counts a wrong VAT number or TIN against the claim and locks it after too many (VEN.24)",
    ),
    "apps.vendors.services.submit_claim": (
        ONE_TIME_CODE,
        "spends the claim link and the authenticator code that creates the account (VEN.24)",
    ),
    "apps.vendors.services.confirm_application": (
        ONE_TIME_CODE,
        "spends the single-use email link that activates an applicant account (VEN.22)",
    ),
    "apps.vendors.services.submit_claim_as_account": (
        ONE_TIME_CODE,
        "spends the claim link of an existing account that just signed in (VEN.24)",
    ),
    "apps.api.services.authenticate": (
        TELEMETRY,
        "records when an API key was last used",
    ),
    "apps.api.services.record_refused_key": (
        THROTTLE,
        "counts one refused-key (401) answer per client IP, blocking it past the limit (CORE.20)",
    ),
    "apps.api.services.purge_expired_refused_keys": (
        THROTTLE,
        "deletes refused-key rows older than the window (CORE.20)",
    ),
    "apps.api.services.purge_mutation_log": (
        TELEMETRY,
        "Deletes API call log rows past their 12 months, which the trigger alone allows (CORE.29)",
    ),
    "apps.cms.services.sync_locales": (
        MIGRATION_HOOK,
        "post-migrate handler that adds the missing Wagtail locales",
    ),
    "apps.cms.services.seed_site": (
        MIGRATION_HOOK,
        "idempotent setup seed (`seed_cms`) that only adds missing sample pages",
    ),
    "apps.core.services.record_heartbeat": (
        TELEMETRY,
        "operational heartbeat of a scheduled job",
    ),
    "apps.core.services.record_throttle_failure": (
        THROTTLE,
        "counts one failed attempt",
    ),
    "apps.core.services.clear_throttle": (
        THROTTLE,
        "forgets the failures of a key after a success",
    ),
    "apps.core.services.purge_expired_throttles": (
        THROTTLE,
        "deletes expired counters",
    ),
    "apps.core.services.consume_rate_limit": (
        THROTTLE,
        "counts one request against a fixed-window rate limit",
    ),
    "apps.core.language_services.sync_language_state": (
        MIGRATION_HOOK,
        "post-migrate handler that records the configured languages (I18N.15)",
    ),
    "apps.tax.services.record_vat_validation": (
        TELEMETRY,
        "append-only record of a VIES answer",
    ),
    "apps.tax.services.verify_vat_number": (
        TELEMETRY,
        "asking VIES stores its answer in the append-only validation log; a check is a lookup",
    ),
    "apps.tax.services.verify_vat_number_for_order": (
        TELEMETRY,
        "same lookup as verify_vat_number, always fresh and keyed to the vendor, for an order",
    ),
    "apps.tax.services.recheck_vat_number": (
        TELEMETRY,
        "same lookup as verify_vat_number, forced past the cache by the background job",
    ),
    "apps.accounts.levels.create_grant": (
        ONE_TIME_CODE,
        "mints the single-use elevation grant of a session, user and action",
    ),
    "apps.accounts.levels.spend_grant": (
        ONE_TIME_CODE,
        "spends the single-use elevation grant with one conditional UPDATE",
    ),
    "apps.accounts.levels.grant_single": (
        ONE_TIME_CODE,
        "mints a single-use elevation grant after a fresh sign-in check",
    ),
    "apps.accounts.levels.consume_single": (
        ONE_TIME_CODE,
        "spends the single-use elevation grant of one action and audits the use",
    ),
    "apps.accounts.session_store.index_session": (
        TELEMETRY,
        "bookkeeping row of a login session for the device list, not audited",
    ),
    "apps.accounts.session_store.touch_session": (
        TELEMETRY,
        "refreshes the last-seen time and address of the session index row",
    ),
    "apps.accounts.session_store.prune_session_index": (
        TELEMETRY,
        "drops index rows whose session is gone or expired",
    ),
    "apps.core.audit.record": (
        TELEMETRY,
        "writes the append-only audit row that the caller's own dry run never reaches",
    ),
    "apps.core.cache_generations.bump": (
        TELEMETRY,
        "advances a cache generation counter; stale caches are rebuilt, no business state changes",
    ),
    "apps.core.geocoding.services.purge_expired_geocode_cache": (
        TELEMETRY,
        "deletes expired rows of the geocoding cache",
    ),
    "apps.core.geocoding.services.geocode_address": (
        TELEMETRY,
        "a lookup whose only write is the geocoding cache and the provider health counters",
    ),
    "apps.vendors.closure_cache.drop_closure_cache": (
        TELEMETRY,
        "bumps the closure cache generation of a vendor inside the caller's transaction",
    ),
    "apps.cms.editor_roles.sync_editor_roles": (
        MIGRATION_HOOK,
        "post-migrate handler that seeds the editor roles not seeded yet",
    ),
    "apps.manager.role_groups.sync_role_groups": (
        MIGRATION_HOOK,
        "data migration and post-migrate handler that aligns the role groups with the role table",
    ),
    "apps.fitment.references.register_builtin_references": (
        MIGRATION_HOOK,
        "post-migrate handler that registers the built-in fitment reference sources",
    ),
    "apps.seed.demo_home.seed_blog": (
        MIGRATION_HOOK,
        "idempotent demo-home seed step (`seed_cms`) that only adds missing blog pages",
    ),
    "apps.seed.demo_home.seed_navigation": (
        MIGRATION_HOOK,
        "idempotent demo-home seed step (`seed_cms`) that only adds missing menu entries",
    ),
    "apps.seed.demo_home.remove_contact_entries": (
        MIGRATION_HOOK,
        "demo-home reset step that removes the seeded Contact menu entry before the pages go",
    ),
    "apps.orders.simulator.simulate_cart": (
        ROLLED_BACK,
        "previews a virtual cart inside a transaction that is always rolled back",
    ),
    "apps.cms.editor_roles.grant_role_on_page": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): grants a role its page permissions",
    ),
    "apps.cms.editor_roles.grant_for_new_page": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): grants every bound role on a new page",
    ),
    "apps.fitment.references.register_node_reference": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): registers a node reference",
    ),
    "apps.fitment.references.register_proposal_reference": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): registers a proposal reference",
    ),
    "apps.ingest.image_job.import_batch": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): imports a batch of product images",
    ),
    "apps.ingest.sync.run_sync": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): runs a catalogue sync",
    ),
    "apps.ledger.refunds.submit_pending_refund": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): submits one recorded refund",
    ),
    "apps.ledger.refunds.submit_pending_refunds": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): sweep that submits recorded refunds",
    ),
    "apps.ledger.refunds.alert_refunds_near_due": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): sweep that alerts on refunds near due",
    ),
    "apps.ledger.refunds.retry_pending_reversals": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): sweep that finishes pending reversals",
    ),
    "apps.manager.site_editor_grant.grant_site_editor_page_access": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): grants the site editor group page access",
    ),
    "apps.orders.amendment_notices.amendment_applied": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): queues the notices of an applied amendment",
    ),
    "apps.orders.amendment_notices.package_cancelled": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): queues the notices of a cancelled package",
    ),
    "apps.orders.amendments.supersede_open_amendment": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): supersedes an open amendment",
    ),
    "apps.orders.amendments.withdraw_open_amendment": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): withdraws an open amendment",
    ),
    "apps.orders.amendments.discard_idle_drafts": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): discards idle amendment drafts",
    ),
    "apps.orders.staff_drafts.open_link": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): opens a staff draft link",
    ),
    "apps.orders.versions.create_version_one": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): writes the first order version",
    ),
    "apps.orders.versions.create_next_version": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): writes the next order version",
    ),
    "apps.payments.duplicates.flag_duplicate": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): flags a duplicate payment",
    ),
    "apps.payments.duplicates.refund_pending_duplicates": (
        FOLLOW_UP,
        "needs dry_run + ChangeSet (ARC.18 follow-up): sweep that refunds pending duplicates",
    ),
}

_WRITES: Final = (
    "save",
    "delete",
    "create",
    "bulk_create",
    "bulk_update",
    "get_or_create",
    "update_or_create",
)
WRITE_METHODS: Final = frozenset({*_WRITES, *(f"a{m}" for m in _WRITES)})
QUERYSET_UPDATES: Final = frozenset({"update", "aupdate"})

Function = ast.FunctionDef | ast.AsyncFunctionDef


# Receivers whose `save`/`delete` is not an ORM write: a ChangeSet, a PIL image, a workbook, a
# gettext catalogue, a file storage, an element of a sequence, or a Django session.
NON_ORM_RECEIVERS: Final = frozenset(
    {"changes", "changeset", "image", "out", "wb", "po", "storage", "session"}
)


def is_non_orm_receiver(receiver: ast.expr) -> bool:
    if isinstance(receiver, ast.Name):
        return receiver.id in NON_ORM_RECEIVERS
    if isinstance(receiver, ast.Attribute):
        return receiver.attr in NON_ORM_RECEIVERS
    return isinstance(receiver, ast.Subscript)


def is_orm_write(call: ast.Call) -> bool:
    """A call that writes through the ORM. `update` counts only on a queryset expression
    (`Model.objects.update(...)`, `qs.filter(...).update(...)`), not on a dict or a ChangeSet."""
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr in WRITE_METHODS:
        return not is_non_orm_receiver(func.value)
    if func.attr in QUERYSET_UPDATES:
        receiver = func.value
        return isinstance(receiver, ast.Call) or (
            isinstance(receiver, ast.Attribute) and receiver.attr == "objects"
        )
    return False


def takes_dry_run(fn: Function) -> bool:
    args = [*fn.args.posonlyargs, *fn.args.args, *fn.args.kwonlyargs]
    return any(
        arg.arg == "dry_run"
        or (arg.annotation is not None and "ChangeSet" in ast.unparse(arg.annotation))
        for arg in args
    )


def mutating_services(source: str) -> list[str]:
    """Public module-level functions of `source` that write through the ORM without `dry_run`."""
    tree = ast.parse(source)
    functions = {n.name: n for n in tree.body if isinstance(n, Function)}
    writes: dict[str, bool] = {}
    calls: dict[str, set[str]] = {}
    for name, fn in functions.items():
        nodes = [n for n in ast.walk(fn) if isinstance(n, ast.Call)]
        writes[name] = any(is_orm_write(n) for n in nodes)
        calls[name] = {
            n.func.id for n in nodes if isinstance(n.func, ast.Name) and n.func.id in functions
        }

    def mutates(name: str, seen: frozenset[str] = frozenset()) -> bool:
        if writes[name]:
            return True
        return any(mutates(c, seen | {name}) for c in calls[name] - seen - {name})

    return [
        name
        for name, fn in functions.items()
        if not name.startswith("_") and mutates(name) and not takes_dry_run(fn)
    ]


# Modules that are not service code (ARC.18): pure engines, adapters (views, admin, forms, URLs,
# app config, system checks, management commands, template tags), models, migrations and tests.
NON_SERVICE_STEMS: Final = frozenset(
    {
        "__init__",
        "admin",
        "apps",
        "checks",
        "conftest",
        "engine",
        "forms",
        "models",
        "urls",
        "views",
    }
)
NON_SERVICE_SUFFIXES: Final = ("_engine", "_forms", "_urls", "_views", "_admin", "_checks")
NON_SERVICE_DIRS: Final = frozenset(
    {"migrations", "tests", "management", "templatetags", "templates", "static", "views"}
)


def is_service_module(path: Path) -> bool:
    relative = path.relative_to(ROOT / "apps")
    if NON_SERVICE_DIRS & set(relative.parts[1:-1]):
        return False
    stem = path.stem
    return stem not in NON_SERVICE_STEMS and not stem.endswith(NON_SERVICE_SUFFIXES)


def service_files() -> Iterator[tuple[str, Path]]:
    """Every Python module under `apps/<app>/` (the package root and its sub-packages such as
    `services/` or `adapters/`) except the non-service ones: `engine.py`, `*_engine.py`, views,
    admin, forms, URLs, app config, system checks, models, migrations, tests, management commands
    and template tags. The rule is by exclusion, so a new helper module is held to the dry-run
    rule from its first commit; it is excluded here only with a reason."""
    for path in sorted((ROOT / "apps").glob("*/**/*.py")):
        if is_service_module(path):
            yield ".".join(path.relative_to(ROOT).with_suffix("").parts), path


def public_functions(source: str) -> dict[str, Function]:
    return {
        n.name: n
        for n in ast.parse(source).body
        if isinstance(n, Function) and not n.name.startswith("_")
    }


@pytest.mark.parametrize(
    "source",
    [
        "def add(x):\n    x.save()",
        "def wipe():\n    Model.objects.filter(a=1).delete()",
        "def touch():\n    Model.objects.filter(pk=1).update(seen=True)",
        "def bump():\n    Model.objects.update(n=1)",
        "async def make():\n    await Model.objects.acreate()",
        "def outer():\n    _inner()\ndef _inner():\n    Model.objects.get_or_create(a=1)",
        "def change(x, *, dry_run_flag=False):\n    x.save()",
    ],
)
def test_scanner_flags_a_write_without_dry_run(source: str) -> None:
    assert mutating_services(source) != []


@pytest.mark.parametrize(
    "source",
    [
        "def add(x, *, dry_run=False):\n    x.save()",
        "def add(x, dry_run):\n    _write(x)\ndef _write(x):\n    x.save()",
        "def hook(vendor, changes: ChangeSet):\n    Model.objects.filter(v=vendor).delete()",
        "def _private(x):\n    x.save()",
        "def snapshot(x):\n    data = {}\n    data.update(a=x)\n    return data",
        "def plan(changes):\n    changes.delete('m', 'k', {})",
        "def read():\n    return Model.objects.filter(a=1).first()",
    ],
)
def test_scanner_ignores_dry_run_services_reads_and_non_orm_calls(source: str) -> None:
    assert mutating_services(source) == []


def test_scan_covers_the_service_modules() -> None:
    modules = {module for module, _ in service_files()}
    assert "apps.core.services" in modules
    assert "apps.catalog.services" in modules
    assert "apps.ingest.images" in modules  # a service module not called `services.py`
    assert "apps.accounts.password_reset" in modules
    assert "apps.core.language_services" in modules  # `*_services.py`
    assert "apps.vendors.terms_services" in modules
    assert "apps.core.geocoding.services" in modules  # a sub-package
    assert "apps.ledger.refunds" in modules
    assert "apps.orders.versions" in modules
    assert "apps.seed.demo_home" in modules


def test_scan_skips_the_modules_that_are_not_service_code() -> None:
    modules = {module for module, _ in service_files()}
    assert "apps.core.models" not in modules
    assert "apps.core.__init__" not in modules
    assert not [
        m for m in modules if m.endswith((".views", ".admin", ".forms", ".urls", ".engine"))
    ]
    assert not [m for m in modules if ".migrations." in m or ".tests." in m or ".management." in m]


def test_every_mutating_service_accepts_dry_run_or_is_an_accepted_exception() -> None:
    offenders = [
        f"{module}.{name}"
        for module, path in service_files()
        for name in mutating_services(path.read_text(encoding="utf-8"))
        if f"{module}.{name}" not in DRY_RUN_EXCEPTIONS
    ]
    assert offenders == [], (
        "Mutating services without dry_run (add `dry_run=True` support returning a ChangeSet, "
        "or, for telemetry, throttle counters, one-time codes or migration hooks, list them in "
        "spec 01 §1.3 and in DRY_RUN_EXCEPTIONS): " + ", ".join(offenders)
    )


def test_every_exception_names_an_existing_service_without_dry_run() -> None:
    functions = {
        f"{module}.{name}": fn
        for module, path in service_files()
        for name, fn in public_functions(path.read_text(encoding="utf-8")).items()
    }
    stale = [name for name in DRY_RUN_EXCEPTIONS if name not in functions]
    with_dry_run = [name for name in DRY_RUN_EXCEPTIONS if name in functions]
    with_dry_run = [name for name in with_dry_run if takes_dry_run(functions[name])]
    assert stale == [], f"Exceptions naming no service: {stale}"
    assert with_dry_run == [], f"Exceptions that now accept dry_run (remove them): {with_dry_run}"


def test_every_exception_has_an_accepted_category_and_a_reason() -> None:
    for name, (category, reason) in DRY_RUN_EXCEPTIONS.items():
        assert category in CATEGORIES, f"{name}: category {category!r} is not in {CATEGORIES}"
        assert reason.strip(), f"{name}: give the reason"


SPEC_ROW = re.compile(r"^\|\s*`(apps\.[\w.]+)`\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|\s*$")


def spec_exceptions() -> dict[str, str]:
    """Service -> category from the "Dry-run exceptions" table of spec 01 §1.3."""
    text = SPEC.read_text(encoding="utf-8")
    start = text.index("### Dry-run exceptions")
    end = text.index("\n#", start + 1)
    rows: dict[str, str] = {}
    for line in text[start:end].splitlines():
        match = SPEC_ROW.match(line)
        if match:
            rows[match.group(1)] = match.group(2)
    return rows


def test_spec_lists_the_same_exceptions() -> None:
    assert spec_exceptions() == {
        name: category for name, (category, _) in DRY_RUN_EXCEPTIONS.items()
    }
