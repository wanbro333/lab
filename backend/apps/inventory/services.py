from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction

from .forms import InboundForm
from .models import Item, StockBatch, StorageLocation


class InboundConflict(ValidationError):
    """当前库存状态或请求编号与此次登记冲突。"""


@transaction.atomic
def record_inbound(actor, payload):
    group_id = actor.active_research_group_id
    if group_id is None or not actor.has_perm("inventory.record_inbound"):
        raise PermissionDenied
    form = InboundForm(payload)
    if not form.is_valid():
        raise ValidationError(form.errors.as_data())
    data = form.cleaned_data
    # 采购确认也先锁库位再创建批次。相同库位的检查与写入顺序执行。
    try:
        location = StorageLocation.objects.select_for_update().get(pk=data["location_id"], research_group_id=group_id)
        item = Item.objects.select_for_update().get(pk=data["item_id"], research_group_id=group_id)
    except (Item.DoesNotExist, StorageLocation.DoesNotExist):
        raise ValidationError("物品或库位不存在。") from None

    code = "I" + data["request_id"].hex
    batch = StockBatch.objects.filter(code=code).first()
    created = False
    if batch is None:
        if not location.is_active:
            raise ValidationError("所选库位已停用。")
        if data["source_type"] == StockBatch.Source.OPENING and StockBatch.objects.filter(
            item=item, location=location
        ).exists():
            raise InboundConflict("该物品在这个库位已有入库记录，请核对期初数量。")
        batch, created = StockBatch.objects.get_or_create(
            code=code, defaults={
                "item": item, "location": location, "source_type": data["source_type"],
                "quantity": data["quantity"], "unit": item.unit, "registered_by": actor,
            },
        )
    if (batch.registered_by_id, batch.item_id, batch.location_id, batch.source_type, batch.quantity) != (
        actor.pk, item.pk, location.pk, data["source_type"], data["quantity"]
    ):
        raise InboundConflict("该请求编号已用于其他入库内容。")
    return batch, created
