from django import forms
from decimal import Decimal
from .models import Item, StockBatch


class InboundForm(forms.Form):
    source_type = forms.ChoiceField(choices=[
        (value.value, value.label) for value in (StockBatch.Source.OPENING, StockBatch.Source.DIRECT)
    ])
    item_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    location_id = forms.IntegerField(min_value=1, max_value=2**63 - 1)
    quantity = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    request_id = forms.UUIDField()


class StockFilterForm(forms.Form):
    item_id = forms.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    location_id = forms.IntegerField(required=False, min_value=1, max_value=2**63 - 1)
    kind = forms.ChoiceField(required=False, choices=Item.Kind.choices)
    q = forms.CharField(required=False, max_length=100)
    page = forms.IntegerField(required=False, min_value=1, max_value=100000000)


class ItemForm(forms.ModelForm):
    class Meta:
        model = Item
        labels = {"quantity": "旧台账数量", "location": "旧台账位置"}
        help_texts = {"quantity": "仅作期初盘点参考。在库量由入库登记按库位汇总。"}
        fields = [
            "code",
            "name",
            "kind",
            "specification",
            "unit",
            "quantity",
            "location",
            "expires_on",
        ]

    def clean(self):
        data = super().clean()
        if data.get("kind") == Item.Kind.EQUIPMENT and data.get("expires_on"):
            self.add_error("expires_on", "器材暂不使用有效期字段，请清空后提交。")
        return data
