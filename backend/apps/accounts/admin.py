from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path

from .member_import import MEMBER_COLUMNS, MemberImportForm, import_members
from .models import College, ResearchGroup, User


@admin.register(College)
class CollegeAdmin(admin.ModelAdmin):
    list_display = ["name", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["name"]


@admin.register(ResearchGroup)
class ResearchGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "college", "is_active"]
    list_filter = ["college", "is_active"]
    list_select_related = ["college"]
    search_fields = ["name", "college__name"]


@admin.register(User)
class LabUserAdmin(UserAdmin):
    change_list_template = "admin/accounts/user/member_list.html"
    fieldsets = UserAdmin.fieldsets + (("实验室资料", {"fields": ("display_name", "research_group")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("实验室资料", {"fields": ("display_name", "research_group")}),)
    list_display = ("username", "display_name", "email", "research_group", "is_active", "is_staff")
    list_select_related = ["research_group__college"]
    list_filter = (*UserAdmin.list_filter, "research_group__college", "research_group")
    search_fields = (*UserAdmin.search_fields, "display_name", "research_group__name", "research_group__college__name")

    def get_urls(self):
        return [
            path("import-members/", self.admin_site.admin_view(self.import_roster), name="accounts_user_import"),
        ] + super().get_urls()

    def import_roster(self, request):
        if not (self.has_add_permission(request) and self.has_change_permission(request)):
            raise PermissionDenied
        if request.method == "GET" and "template" in request.GET:
            return HttpResponse(
                "\ufeff" + ",".join(MEMBER_COLUMNS) + "\r\n",
                content_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="members.csv"'},
            )
        form = MemberImportForm(request.POST, request.FILES) if request.method == "POST" else MemberImportForm()
        if request.method == "POST" and form.is_valid():
            try:
                count = import_members(form.cleaned_data["research_group"], form.cleaned_data["roster"])
            except ValidationError as error:
                form.add_error("roster", error)
            else:
                self.message_user(request, f"已导入 {count} 名成员，请为新成员设置登录密码。")
                return redirect("admin:accounts_user_changelist")
        request.current_app = self.admin_site.name
        return TemplateResponse(request, "admin/accounts/user/import_members.html", {
            **self.admin_site.each_context(request), "opts": self.opts, "title": "导入成员 CSV", "form": form,
        })
