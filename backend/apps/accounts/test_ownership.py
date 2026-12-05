from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.urls import reverse

from apps.inventory.models import Item, StockBatch, StorageLocation
from apps.procurement.models import PurchaseOrder, PurchaseOrderLine, Receipt, ReceiptLine, Supplier
from apps.procurement.services import approve_purchase_order, post_receipt
from .models import College, ResearchGroup, User


class GroupOwnershipTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.college = College.objects.create(name="工学院")
        cls.a = ResearchGroup.objects.create(college=cls.college, name="甲组")
        cls.b = ResearchGroup.objects.create(college=cls.college, name="乙组")
        cls.user = User.objects.create_user(username="member", is_staff=True, research_group=cls.a)
        cls.user.user_permissions.add(*Permission.objects.filter(codename__in=[
            "record_inbound", "view_item", "add_item", "change_item", "approve_purchaseorder", "change_purchaseorder",
        ]))
        cls.item_a = Item.objects.create(code="IA", name="甲物品", kind="material", unit="个", quantity=0, research_group=cls.a)
        cls.item_b = Item.objects.create(code="IB", name="乙物品", kind="material", unit="个", quantity=0, research_group=cls.b)
        cls.loc_a = StorageLocation.objects.create(code="LA", name="甲柜", research_group=cls.a)
        cls.loc_b = StorageLocation.objects.create(code="LB", name="乙柜", research_group=cls.b)

    def setUp(self):
        self.client.force_login(self.user)

    def test_membership_required_and_group_name_unique_within_its_college(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(username="unassigned")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ResearchGroup.objects.create(college=self.college, name=self.a.name)
        ResearchGroup.objects.create(college=College.objects.create(name="理学院"), name=self.a.name)
        with self.assertRaises(ProtectedError):
            self.a.delete()

    def test_school_admin_can_create_the_first_administrator_and_assign_groups(self):
        call_command("createsuperuser", username="root", email="", research_group_id=str(self.a.pk),
                     interactive=False, verbosity=0)
        root = User.objects.get(username="root")
        self.assertEqual(root.research_group_id, self.a.pk)
        self.client.force_login(root)
        form = self.client.get(reverse("admin:accounts_user_change", args=[self.user.pk]))
        self.assertIn("research_group", form.context["adminform"].form.fields)
        form = self.client.get(reverse("admin:accounts_user_add"))
        self.assertIn("research_group", form.context["adminform"].form.fields)
        data = {"code": "ROOT-ITEM", "name": "乙组设备", "kind": "equipment",
                "quantity": "0", "unit": "台", "research_group": self.b.pk}
        self.assertEqual(self.client.post(reverse("admin:inventory_item_add"), data).status_code, 302)
        self.assertEqual(Item.objects.get(code="ROOT-ITEM").research_group_id, self.b.pk)

    def test_read_create_and_inbound_cannot_select_another_group(self):
        for endpoint, expected in [("items", "IA"), ("locations", "LA"), ("stock", "IA")]:
            result = self.client.get(f"/api/inventory/{endpoint}/", {"research_group": self.b.pk}).json()
            self.assertEqual([row["code"] for row in result["results"]], [expected])
        self.assertEqual(self.client.get("/api/inventory/stock/", {"item_id": self.item_b.pk}).json()["count"], 0)
        data = {"code": "NEW", "name": "新物品", "kind": "material", "unit": "个", "quantity": "0", "research_group": self.b.pk}
        self.assertEqual(self.client.post("/api/inventory/items/", data, content_type="application/json").status_code, 201)
        self.assertEqual(Item.objects.get(code="NEW").research_group_id, self.a.pk)
        for item, location in [(self.item_b, self.loc_b), (self.item_a, self.loc_b), (self.item_b, self.loc_a)]:
            data = {"item_id": item.pk, "location_id": location.pk, "source_type": "direct",
                    "quantity": "1", "request_id": str(uuid4())}
            self.assertEqual(self.client.post("/api/inventory/inbound/", data, content_type="application/json").status_code, 400)
        self.assertFalse(StockBatch.objects.exists())
        batch = StockBatch(code="INVALID", item=self.item_a, location=self.loc_b, registered_by=self.user,
                           source_type="direct", quantity=1, unit="个")
        with self.assertRaises(ValidationError):
            batch.full_clean()

    def test_staff_admin_cannot_view_or_modify_other_item(self):
        self.assertNotContains(self.client.get(reverse("admin:inventory_item_changelist")), self.item_b.name)
        data = {"code": "FORGED", "name": "改名", "kind": "equipment", "quantity": "1", "unit": "台"}
        self.client.post(reverse("admin:inventory_item_change", args=[self.item_b.pk]), data)
        self.item_b.refresh_from_db()
        self.assertEqual(self.item_b.code, "IB")
        data["research_group"] = self.b.pk
        self.assertEqual(self.client.post(reverse("admin:inventory_item_add"), data).status_code, 302)
        self.assertEqual(Item.objects.get(code="FORGED").research_group_id, self.a.pk)

    def test_disabled_college_blocks_an_existing_members_session(self):
        self.college.is_active = False
        self.college.save()
        self.assertEqual(self.client.get("/api/inventory/stock/").json()["count"], 0)
        self.assertEqual(self.client.post("/api/inventory/inbound/", {}, content_type="application/json").status_code, 403)

    def test_order_group_does_not_follow_the_creator_and_rejects_foreign_items(self):
        order = PurchaseOrder.objects.create(code="PO", supplier=Supplier.objects.create(code="S", name="供应商"),
                                             created_by=self.user, research_group=self.a)
        PurchaseOrderLine.objects.create(order=order, item=self.item_b, line_no=1, quantity=1, unit_price=0)
        with self.assertRaises(ValidationError):
            approve_purchase_order(order.pk, self.user)
        self.user.research_group = self.b
        self.user.save()
        with self.assertRaises(PermissionDenied):
            approve_purchase_order(order.pk, self.user)

    def test_posting_into_a_foreign_location_is_rejected_before_creating_stock(self):
        self.user.user_permissions.add(*Permission.objects.filter(codename__in=["post_receipt", "change_receipt"]))
        order = PurchaseOrder.objects.create(code="PO", created_by=self.user, research_group=self.a,
                                             supplier=Supplier.objects.create(code="S", name="供应商"))
        line = PurchaseOrderLine.objects.create(order=order, item=self.item_a, line_no=1, quantity=3, unit_price=0)
        approve_purchase_order(order.pk, self.user)
        receipt = Receipt.objects.create(code="R", purchase_order=order, received_by=self.user)
        ReceiptLine.objects.create(receipt=receipt, purchase_line=line, location=self.loc_b, line_no=1, quantity=1)
        with self.assertRaises(ValidationError):
            post_receipt(receipt.pk, self.user)
        receipt.refresh_from_db()
        self.assertEqual(receipt.status, Receipt.Status.DRAFT)
        self.assertFalse(StockBatch.objects.exists())
