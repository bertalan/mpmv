"""I18N.26: restores the shared test database to the leaf migrations after a migration test."""


def restore_leaf_schema() -> None:
    """Migrates the test database forward to the leaf nodes. A test that stopped before its own
    forward migration can leave rows that a data migration refuses (for example unqualified
    shipping zone entries): then the test data is flushed and the migration runs again."""
    from django.core.management import call_command
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    executor = MigrationExecutor(connection)
    targets = executor.loader.graph.leaf_nodes()
    if not executor.migration_plan(targets):
        return
    try:
        executor.migrate(targets)
    except Exception:
        call_command("flush", interactive=False, inhibit_post_migrate=True, verbosity=0)
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())
