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
import sys
from pathlib import Path
from typing import Protocol

import django

TEMPLATE_NAME = "test_mpmv_template"
ENV_FLAG = "MPMV_TEST_DB_TEMPLATE"
COMMENT_PREFIX = "mpmv-migrations:"
_ROOT = Path(__file__).resolve().parent.parent


class TemplateAdmin(Protocol):
    """The few database calls the decision needs (the only thing unit tests fake)."""

    def database_exists(self, name: str) -> bool: ...

    def read_comment(self, name: str) -> str | None: ...

    def clone(self, name: str, template: str) -> None: ...


def enabled(environ: "os._Environ[str] | dict[str, str] | None" = None) -> bool:
    """Opt-in: only `MPMV_TEST_DB_TEMPLATE=1`, and never when `CI` is set."""
    env = os.environ if environ is None else environ
    return env.get(ENV_FLAG) == "1" and not env.get("CI")


def check_test_name(name: str) -> str:
    """Refuses any database name that is not a test database (never touch a real one)."""
    if not name.startswith("test_") or not name.replace("_", "").isalnum():
        raise ValueError(f"refusing database name {name!r}: test databases start with test_")
    return name


def fingerprint(root: Path = _ROOT) -> str:
    """Hash of every migration file (name and content), the lock file, Python and Django."""
    digest = hashlib.sha256()
    digest.update(f"py{sys.version_info[:3]}|django{django.get_version()}".encode())
    for path in sorted((root / "apps").glob("*/migrations/*.py")):
        digest.update(str(path.relative_to(root)).encode())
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
    """Clones the template into `name` when `name` is missing and the template is current.

    Returns True when the database exists afterwards through this path (cloned now, or already
    there); False means the caller keeps the normal pytest-django creation.
    """
    check_test_name(name)
    if name == TEMPLATE_NAME:
        return False
    if admin.database_exists(name):
        return True
    if not template_usable(admin, current):
        return False
    admin.clone(name, TEMPLATE_NAME)
    return True


class PostgresAdmin:
    """`TemplateAdmin` on the local PostgreSQL named by the default Django connection."""

    def __init__(self) -> None:
        from django.db import connection

        self._params = connection.get_connection_params() | {"dbname": "postgres"}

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

    def stamp(self, name: str, print_: str) -> None:
        check_test_name(name)
        self._run(f"COMMENT ON DATABASE \"{name}\" IS '{comment_for(print_)}'")


def main() -> int:
    """`python -m tests.db_template`: (re)builds the template; run by `make test-db-template`."""
    os.environ["DJANGO_SETTINGS_MODULE"] = "mpmv.settings.test"
    os.environ["MPMV_TEST_DB_NAME"] = TEMPLATE_NAME
    django.setup()
    print_ = fingerprint()
    admin = PostgresAdmin()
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
