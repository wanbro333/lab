from decimal import Decimal

from django.db.models import DecimalField, Q, Sum, Value
from django.db.models.functions import Coalesce

from .models import Item, StockBatch


def get_items_with_stock(records=None, *, by_location=False, location_id=None):
    """默认每种物品一行；按库位分组时保留零批次物品。"""
    if records is None:
        records = Item.objects.all()
    if location_id:
        records = records.filter(stock_batches__location_id=location_id)
    if by_location:
        records = records.values(
            "id", "code", "name", "kind", "specification", "unit",
            "stock_batches__location_id", "stock_batches__location__name",
            "stock_batches__location__code",
        )
    return records.annotate(
        stock_quantity=Coalesce(
            Sum("stock_batches__quantity"),
            Value(Decimal("0.00")),
            output_field=DecimalField(
                max_digits=18,
                decimal_places=2,
            ),
        )
    )


def stock_page(*, research_group_id, item_id, location_id, kind, q, page):
    records = Item.objects.filter(research_group_id=research_group_id).order_by("code")
    if item_id:
        records = records.filter(pk=item_id)
    if kind:
        records = records.filter(kind=kind)
    if q:
        records = records.filter(Q(name__icontains=q) | Q(code__icontains=q))
    if location_id:
        records = records.filter(pk__in=StockBatch.objects.filter(
            location_id=location_id
        ).values("item_id"))
    count = records.count()
    size = 20
    start = ((page or 1) - 1) * size
    # MySQL 不支持 LIMIT 位于 IN 子查询；先取本页物品主键。
    ids = list(records.values_list("pk", flat=True)[start:start + size])
    rows = get_items_with_stock(
        Item.objects.filter(pk__in=ids), by_location=True, location_id=location_id
    ).order_by("code", "stock_batches__location__code")
    items = {}
    for row in rows:
        if row["id"] not in items:
            item = {key: row[key] for key in ("id", "code", "name", "kind", "specification", "unit")}
            items[row["id"]] = dict(item, stock_quantity=Decimal(0), locations=[])
        item = items[row["id"]]
        balance = row["stock_quantity"]
        item["stock_quantity"] += balance
        if row["stock_batches__location_id"]:
            item["locations"].append({
                "id": row["stock_batches__location_id"], "code": row["stock_batches__location__code"],
                "name": row["stock_batches__location__name"], "quantity": format(balance, ".2f"),
            })
    for item in items.values():
        item["stock_quantity"] = format(item["stock_quantity"], ".2f")
    return {"count": count, "page": page or 1, "page_size": size, "results": list(items.values())}
