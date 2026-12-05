from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class HistoricalOwnershipTests(TransactionTestCase):
    def test_existing_members_and_stock_are_quarantined_together(self):
        before = [
            ("accounts", "0001_initial"),
            ("inventory", "0004_simple_inbound"),
            ("procurement", "0005_alter_purchaseorder_options_alter_receipt_options_and_more"),
        ]
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate(before)
        old = executor.loader.project_state(before).apps
        member = old.get_model("accounts", "User").objects.create(username="old")
        item = old.get_model("inventory", "Item").objects.create(
            code="OLD-I", name="原物品", unit="个", quantity=0, kind="material",
        )
        location = old.get_model("inventory", "StorageLocation").objects.create(code="OLD-L", name="原库位")
        supplier = old.get_model("procurement", "Supplier").objects.create(code="OLD-S", name="原供应商")
        order = old.get_model("procurement", "PurchaseOrder").objects.create(
            code="OLD-P", created_by=member, supplier=supplier,
        )
        batch = old.get_model("inventory", "StockBatch").objects.create(
            code="OLD-B", source_type="opening", item=item, location=location,
            registered_by=member, quantity=7, unit="个",
        )

        executor = MigrationExecutor(connection)
        executor.migrate(latest)
        current = executor.loader.project_state(latest).apps
        user = current.get_model("accounts", "User").objects.get(pk=member.pk)
        stock = current.get_model("inventory", "StockBatch").objects.get(pk=batch.pk)
        purchase = current.get_model("procurement", "PurchaseOrder").objects.get(pk=order.pk)
        self.assertFalse(user.research_group.is_active)
        self.assertEqual(stock.quantity, 7)
        self.assertEqual(stock.item.research_group_id, user.research_group_id)
        self.assertEqual(stock.location.research_group_id, user.research_group_id)
        self.assertEqual(purchase.research_group_id, user.research_group_id)
