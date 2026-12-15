import pytest
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

pytestmark = [pytest.mark.slow, pytest.mark.django_db(transaction=True)]


def test_sale_collection_migration_preserves_existing_items():
    executor = MigrationExecutor(connection)
    latest = executor.loader.graph.leaf_nodes()
    old = [("inventory", "0090_set_tag_item_links")]
    try:
        executor.migrate(old)
        apps = executor.loader.project_state(old).apps
        sale = apps.get_model("inventory", "SetTagCollection").objects.create(
            name="Existing sale", source_link="https://example.com/sale"
        )
        item = apps.get_model("inventory", "SetTagItem").objects.create(
            collection_id=sale.pk,
            description="Existing chair",
            color="Oak",
            quantity_available=7,
            source_row=4,
            product_url="https://example.com/chair",
        )
        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        apps = executor.loader.project_state(latest).apps
        saved = apps.get_model("inventory", "SetTagItem").objects.get(pk=item.pk)
        group = apps.get_model("inventory", "SetTagCollection").objects.get(pk=sale.pk)
        assert group.highlight_color == ""
        assert group.source_link == "https://example.com/sale"
        assert not saved.additional_collections.exists()
        assert (
            saved.collection_id,
            saved.quantity_available,
            saved.source_row,
            saved.color,
            saved.product_url,
        ) == (sale.pk, 7, 4, "Oak", "https://example.com/chair")
        executor.migrate(old)
        old_item = (
            executor.loader.project_state(old)
            .apps.get_model("inventory", "SetTagItem")
            .objects.get(pk=item.pk)
        )
        assert (
            old_item.collection_id,
            old_item.quantity_available,
            old_item.source_row,
        ) == (sale.pk, 7, 4)
    finally:
        MigrationExecutor(connection).migrate(latest)
