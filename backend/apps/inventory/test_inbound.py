from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest import skipUnless
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, connection, connections, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse

from apps.procurement.services import post_receipt
from apps.accounts.models import College, ResearchGroup
from apps.procurement.test_posting import PostingFixtures

from .models import Item, StockBatch, StockMovement, StorageLocation
from .services import InboundConflict, record_inbound


class InboundData:
    def setUp(self):
        self.group = ResearchGroup.objects.create(college=College.objects.create(name="测试学院"), name="测试组")
        self.actor = get_user_model().objects.create_user(username="keeper", research_group=self.group)
        self.actor.user_permissions.add(Permission.objects.get(codename="record_inbound"))
        self.item = Item.objects.create(code="E", name="烧杯", kind="equipment", unit="个", quantity=13, research_group=self.group)
        self.a = StorageLocation.objects.create(code="A", name="一号柜", research_group=self.group)
        self.b = StorageLocation.objects.create(code="B", name="二号柜", research_group=self.group)

    def payload(self, **overrides):
        return {"item_id": self.item.pk, "location_id": self.a.pk, "source_type": "opening",
                "quantity": "10.00", "request_id": str(uuid4()), **overrides}


class InboundApiTests(InboundData, TestCase):
    def post(self, data):
        return self.client.post("/api/inventory/inbound/", data, content_type="application/json")

    def test_stock_by_item_and_location_and_replay(self):
        self.client.force_login(self.actor)
        self.assertTrue(self.client.get("/api/auth/me/").json()["user"]["can_record_inbound"])
        stock = "/api/inventory/stock/"
        self.assertEqual(self.client.get(stock).json()["results"][0]["stock_quantity"], "0.00")
        key = self.payload()
        self.assertEqual(self.post(key).status_code, 201)
        self.assertEqual(self.post(key).status_code, 200)
        self.assertEqual(self.post(dict(key, quantity="11")).status_code, 409)
        self.assertEqual(self.post(self.payload()).status_code, 409)
        self.assertEqual(self.post(self.payload(location_id=self.b.pk, quantity="3")).status_code, 201)
        self.assertEqual(self.post(self.payload(source_type="direct", quantity="4.25")).status_code, 201)
        item = self.client.get(stock, {"item_id": self.item.pk, "q": "烧杯"}).json()["results"][0]
        self.assertEqual(item["stock_quantity"], "17.25")
        self.assertEqual([(l["code"], l["quantity"]) for l in item["locations"]],
                         [("A", "14.25"), ("B", "3.00")])
        scoped = self.client.get(stock, {"location_id": self.b.pk}).json()["results"][0]
        self.assertEqual(scoped["stock_quantity"], "3.00")
        self.assertEqual(scoped["locations"], item["locations"][1:])
        self.assertEqual(self.client.get(stock, {"kind": "material"}).json()["count"], 0)
        self.assertEqual(StockMovement.objects.count(), 0)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, 13)

    def test_requires_permission_for_writes_and_login_for_queries(self):
        self.assertEqual(self.post(self.payload()).status_code, 401)
        for path in ("stock", "locations"):
            self.assertEqual(self.client.get(f"/api/inventory/{path}/").status_code, 401)
        user = get_user_model().objects.create_user(username="reader", research_group=self.group)
        self.client.force_login(user)
        self.assertEqual(self.client.get("/api/inventory/stock/").status_code, 200)
        self.assertEqual(len(self.client.get("/api/inventory/locations/").json()["results"]), 2)
        self.assertEqual(self.post(self.payload()).status_code, 403)
        self.assertFalse(StockBatch.objects.exists())

    def test_validation_and_opening_cutoff(self):
        self.client.force_login(self.actor)
        self.b.is_active = False
        self.b.save()
        for change in [{"quantity": "0"}, {"quantity": "1.001"}, {"item_id": 9999},
                       {"location_id": self.b.pk}, {"source_type": "receipt"}, {"request_id": "x"}]:
            with self.subTest(change=change):
                self.assertEqual(self.post(self.payload(**change)).status_code, 400)
        self.assertEqual(self.post(self.payload(source_type="direct")).status_code, 201)
        self.assertEqual(self.post(self.payload()).status_code, 409)
        self.assertEqual(StockBatch.objects.count(), 1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StockBatch.objects.update(source_type="receipt")


class MixedStockTests(PostingFixtures, TestCase):
    def test_purchase_and_manual_batches_share_one_balance(self):
        self.client.force_login(self.actor)
        order, line = self.make_order()
        receipt = self.make_receipt(order, line, quantities=("6",))
        post_receipt(receipt.pk, self.actor)
        purchase = StockBatch.objects.get()
        self.assertEqual((purchase.source_type, purchase.registered_by_id), ("receipt", self.actor.pk))
        data = {"source_type": "opening", "request_id": str(uuid4()), "quantity": "2.25",
                "item_id": self.item.pk, "location_id": self.location.pk}
        with self.assertRaises(InboundConflict):
            record_inbound(self.actor, data)
        record_inbound(self.actor, dict(data, source_type="direct"))
        row = self.client.get("/api/inventory/stock/").json()["results"][0]
        self.assertEqual((row["stock_quantity"], row["locations"][0]["quantity"]), ("8.25", "8.25"))
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertContains(self.client.get(reverse("admin:inventory_item_changelist")), "8.25")


@skipUnless(connection.vendor == "mysql", "并发入库需要真实 MySQL 行锁")
class InboundConcurrencyTests(InboundData, TransactionTestCase):
    def post_together(self, first, second):
        gate = Barrier(2)
        def post(data):
            try:
                actor = get_user_model().objects.get(pk=self.actor.pk)
                gate.wait(timeout=10)
                return record_inbound(actor, data)[1]
            except InboundConflict:
                return "conflict"
            finally:
                connections.close_all()
        with ThreadPoolExecutor(max_workers=2) as pool:
            return list(pool.map(post, (first, second)))

    def test_concurrent_openings(self):
        self.assertCountEqual(self.post_together(self.payload(), self.payload()), [True, "conflict"])
        self.assertEqual(StockBatch.objects.count(), 1)

    def test_concurrent_retry(self):
        data = self.payload(source_type="direct")
        self.assertCountEqual(self.post_together(data, data), [True, False])
        self.assertEqual(StockBatch.objects.count(), 1)
