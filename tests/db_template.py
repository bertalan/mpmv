"""ARC.39: fast local test databases, cloned from a migrated template database.

A fresh test database costs a long migration run. `make test-db-template` migrates one template
database (`test_mpmv_template`) and stamps it with a fingerprint of the migration graph. When
`MPMV_TEST_DB_TEMPLATE=1` and a worktree's test database is missing, the root conftest clones the
template (`CREATE DATABASE ... TEMPLATE ...`, seconds) when the fingerprint still matches, and
otherwise falls back to the normal pytest-django creation. CI never sets the variable.

Pure logic lives here; the database calls sit behind `TemplateAdmin`, so unit tests need no server.
"""

import hashlib
import os
import re
import sys
from pathlib import Path
from typing import Any, Protocol

import django

TEMPLATE_NAME = "test_mpmv_template"
ENV_FLAG = "MPMV_TEST_DB_TEMPLATE"
_BUILD_LOCK = 3918261
COMMENT_PREFIX = "mpmv-migrations:"
_ROOT = Path(__file__).resolve().parent.parent
_NAME_RE = re.compile(r"test_[A-Za-z0-9_-]+")
# Modules behind the `post_migrate` receivers (roles, groups, locales, workflows, indexes, language
# state): a change there gives a clone other rows than a fresh migrate. Add a file here when a new
# receiver is connected (a unit test fails for an `apps.py` that connects one and is not listed).
# Not covered: data migrations that read the environment (`MPMV_LANGUAGES`, the operator): the
# template holds what the environment of `make test-db-template` gave them.
SEEDING_SOURCES = (
    "apps/cms/apps.py",
    "apps/cms/roles.py",
    "apps/cms/editor_roles.py",
    "apps/cms/models.py",  # the snippet-workflow seeder (lane-b review of #1209)
    "apps/cms/snippet_workflow.py",
    "apps/cms/services.py",
    "apps/core/apps.py",
    "apps/core/language_services.py",
    "apps/events/apps.py",
    "apps/events/signals.py",
    "apps/events/services.py",
    "apps/manager/apps.py",  # the site editor page grant (CORE.21)
    "apps/manager/role_groups.py",
    "apps/manager/roles.py",
)


class TemplateAdmin(Protocol):
    """The few database calls the decision needs (the only thing unit tests fake)."""

    def database_exists(self, name: str) -> bool: ...

    def read_comment(self, name: str) -> str | None: ...

    def clone(self, name: str, template: str) -> None: ...

    def drop(self, name: str) -> None: ...


def enabled(environ: "os._Environ[str] | dict[str, str] | None" = None) -> bool:
    """Opt-in: only `MPMV_TEST_DB_TEMPLATE=1`, and never when `CI` is set."""
    env = os.environ if environ is None else environ
    return env.get(ENV_FLAG) == "1" and not env.get("CI")


def check_test_name(name: str) -> str:
    """Refuses any database name that is not a test database (never touch a real one)."""
    if not _NAME_RE.fullmatch(name) or len(name) > 63:
        raise ValueError(
            f"refusing database name {name!r}: test databases are test_ followed by letters, "
            "digits, `_` or `-` (63 characters at most)"
        )
    return name


def fingerprint(root: Path = _ROOT) -> str:
    """Hash of every migration file (name and content), the lock file, Python and Django."""
    digest = hashlib.sha256()
    digest.update(f"py{sys.version_info[:3]}|django{django.get_version()}".encode())
    for path in sorted((root / "apps").glob("*/migrations/*.py")):
        digest.update(str(path.relative_to(root)).encode())
        digest.update(path.read_bytes())
    for name in SEEDING_SOURCES:
        path = root / name
        if path.exists():
            digest.update(name.encode())
            digest.update(path.read_bytes())
    lock = root / "uv.lock"
    if lock.exists():
        digest.update(lock.read_bytes())
    return digest.hexdigest()


def comment_for(print_: str) -> str:
    return f"{COMMENT_PREFIX}{print_}"


def template_usable(admin: TemplateAdmin, current: str) -> bool:
    """The template exists and carries the fingerprint of the current migration graph."""
    if not admin.database_exists(TEMPLATE_NAME):
        return False
    return admin.read_comment(TEMPLATE_NAME) == comment_for(current)


def prepare_clone(admin: TemplateAdmin, name: str, current: str) -> bool:
    """Replaces `name` with a fresh clone of the current template.

    A kept database is never reused: transactional tests flush the rows data migrations seeded,
    and its migration stamps may predate a renumbered migration. So an existing `name` is dropped
    and cloned again (seconds). Returns True when `name` is a fresh clone (the caller drops it at
    the end of the session); False means no usable template and the caller keeps the normal
    pytest-django creation, leaving any existing database alone.
    """
    check_test_name(name)
    if name == TEMPLATE_NAME or not template_usable(admin, current):
        return False
    if admin.database_exists(name):
        admin.drop(name)
    admin.clone(name, TEMPLATE_NAME)
    return True


class PostgresAdmin:
    """`TemplateAdmin` on the local PostgreSQL named by the default Django connection."""

    def __init__(self) -> None:
        from django.db import connection

        self._params: dict[str, Any] = connection.get_connection_params() | {"dbname": "postgres"}

    def _run(self, sql: str, args: tuple[str, ...] = ()) -> list[tuple[str, ...]]:
        import psycopg

        with psycopg.connect(**self._params, autocommit=True) as conn:
            cur = conn.execute(sql, args)
            return cur.fetchall() if cur.description else []

    def database_exists(self, name: str) -> bool:
        return bool(self._run("SELECT 1 FROM pg_database WHERE datname = %s", (name,)))

    def read_comment(self, name: str) -> str | None:
        rows = self._run(
            "SELECT shobj_description(oid, 'pg_database') FROM pg_database WHERE datname = %s",
            (name,),
        )
        return str(rows[0][0]) if rows and rows[0][0] else None

    def clone(self, name: str, template: str) -> None:
        check_test_name(name)
        check_test_name(template)
        self._run(f'CREATE DATABASE "{name}" TEMPLATE "{template}"')

    def drop(self, name: str) -> None:
        check_test_name(name)
        if name == TEMPLATE_NAME:
            raise ValueError("refusing to drop the template")
        self._run(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')

    def stamp(self, name: str, print_: str) -> None:
        check_test_name(name)
        self._run(f"COMMENT ON DATABASE \"{name}\" IS '{comment_for(print_)}'")


def main() -> int:
    """`python -m tests.db_template`: (re)builds the template; run by `make test-db-template`."""
    os.environ["DJANGO_SETTINGS_MODULE"] = "mpmv.settings.test"
    os.environ["MPMV_TEST_DB_NAME"] = TEMPLATE_NAME
    django.setup()
    import psycopg

    admin = PostgresAdmin()
    # One build at a time: a second `make test-db-template` waits, then finds it current.
    with psycopg.connect(**admin._params, autocommit=True) as lock:
        lock.execute("SELECT pg_advisory_lock(%s)", (_BUILD_LOCK,))
        return _build(admin)


def _build(admin: "PostgresAdmin") -> int:
    print_ = fingerprint()
    if template_usable(admin, print_):
        print(f"{TEMPLATE_NAME} is current ({print_[:12]}); nothing to do")
        return 0
    admin._run(f'DROP DATABASE IF EXISTS "{check_test_name(TEMPLATE_NAME)}"')
    from django.db import connection

    # Creating the test database through the test runner migrates it exactly as the suite would.
    connection.creation.create_test_db(verbosity=1, autoclobber=True, keepdb=False)
    connection.close()
    admin.stamp(TEMPLATE_NAME, print_)
    print(f"{TEMPLATE_NAME} built ({print_[:12]})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
