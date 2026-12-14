"""I18N.26: the schema restore after a migration test survives the test's own refusing data."""

import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from tests.migration_restore import restore_leaf_schema

BEFORE_QUALIFIED = [("shipping", "0007_shipping_template")]


@pytest.mark.django_db(transaction=True)
def test_restore_flushes_rows_that_a_data_migration_refuses() -> None:
    executor = MigrationExecutor(connection)
    executor.migrate(BEFORE_QUALIFIED)
    OldZone = executor.loader.project_state(BEFORE_QUALIFIED).apps.get_model(
        "shipping", "ShippingZone"
    )
    OldZone.objects.create(
        code="remote-islands",
        name="Remote islands",
        priority=10,
        countries=["GR", "PT"],
        postcode_patterns=["84*"],
    )

    restore_leaf_schema()

    executor = MigrationExecutor(connection)
    assert not executor.migration_plan(executor.loader.graph.leaf_nodes())


@pytest.mark.django_db(transaction=True)
def test_restore_does_nothing_when_the_schema_is_current() -> None:
    restore_leaf_schema()
    executor = MigrationExecutor(connection)
    assert not executor.migration_plan(executor.loader.graph.leaf_nodes())
