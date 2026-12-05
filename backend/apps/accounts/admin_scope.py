from django.contrib import admin


class GroupScopedAdminMixin:
    """学校超级管理员维护全部数据，其他后台成员只处理本组记录。"""

    group_lookup = "research_group_id"

    def get_queryset(self, request):
        records = super().get_queryset(request)
        if request.user.is_superuser:
            return records
        return records.filter(**{self.group_lookup: request.user.active_research_group_id})

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if not request.user.is_superuser:
            group_id = request.user.active_research_group_id
            model = db_field.remote_field.model
            lookups = {
                "accounts.researchgroup": "pk",
                "inventory.item": "research_group_id",
                "inventory.storagelocation": "research_group_id",
                "procurement.purchaseorder": "research_group_id",
                "procurement.purchaseorderline": "order__research_group_id",
            }
            lookup = lookups.get(model._meta.label_lower)
            if lookup:
                kwargs["queryset"] = model.objects.filter(**{lookup: group_id})
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_add_permission(self, request, *args):
        allowed = request.user.is_superuser or bool(request.user.active_research_group_id)
        return allowed and super().has_add_permission(request, *args)


class GroupOwnedAdmin(GroupScopedAdminMixin, admin.ModelAdmin):
    ownership_relations = ()

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        # Moving a master record would also move the history that references it.
        if not request.user.is_superuser or (
            obj and any(getattr(obj, name).exists() for name in self.ownership_relations)
        ):
            fields.append("research_group")
        return fields

    def save_form(self, request, form, change):
        obj = super().save_form(request, form, change)
        if not change and not request.user.is_superuser:
            obj.research_group_id = request.user.active_research_group_id
        return obj
