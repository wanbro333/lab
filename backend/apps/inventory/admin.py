from django.contrib import admin
from apps.accounts.admin_scope import GroupOwnedAdmin, GroupScopedAdminMixin

from .forms import ItemForm
from .models import Item, StorageLocation, StockBatch, StockMovement
from .selectors import get_items_with_stock


@admin.register(Item)
class ItemAdmin(GroupOwnedAdmin):
    ownership_relations = ("stock_batches", "purchase_order_lines")
    form = ItemForm
    fields = ["research_group", *ItemForm.Meta.fields]
    list_display = ["code", "name", "research_group", "kind", "stock_total", "unit"]
    list_filter = ["kind"]
    search_fields = ["code", "name", "location"]

    def get_queryset(self, request):
        return get_items_with_stock(super().get_queryset(request))

    @admin.display(description="总在库量", ordering="stock_quantity")
    def stock_total(self, obj):
        return format(obj.stock_quantity, ".2f")

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and (obj.stock_batches.exists() or obj.purchase_order_lines.exists()):
            # 历史采购和批次余额都使用这个单位。
            fields.append("unit")
        return fields


@admin.register(StorageLocation)
class StorageLocationAdmin(GroupOwnedAdmin):
    ownership_relations = ("stock_batches", "receipt_lines")
    list_display = ["code", "name", "research_group", "is_active"]
    search_fields = ["code", "name"]
    list_filter = ["is_active"]


class StockReadOnlyAdmin(GroupScopedAdminMixin, admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(StockBatch)
class StockBatchAdmin(StockReadOnlyAdmin):
    group_lookup = "item__research_group_id"
    list_display = ["code", "source_type", "item", "location", "quantity", "unit", "expires_on"]
    search_fields = ["code", "item__code", "item__name", "manufacturer_batch_no"]
    list_filter = ["source_type", ("location", admin.RelatedOnlyFieldListFilter)]
    list_select_related = ["item", "location"]


@admin.register(StockMovement)
class StockMovementAdmin(StockReadOnlyAdmin):
    group_lookup = "batch__item__research_group_id"
    list_display = ["id", "batch", "kind", "quantity_change", "posted_by", "posted_at"]
    search_fields = ["batch__code", "receipt_line__receipt__code"]
    list_filter = ["kind"]
    list_select_related = ["batch", "posted_by"]
