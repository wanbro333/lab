import csv
from io import StringIO

from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from .models import ResearchGroup, User


MEMBER_COLUMNS = ("用户名", "显示名称", "邮箱")


class MemberImportForm(forms.Form):
    research_group = forms.ModelChoiceField(
        label="所属课题组",
        queryset=ResearchGroup.objects.select_related("college").filter(is_active=True, college__is_active=True),
    )
    roster = forms.FileField(label="成员名单", help_text="使用 UTF-8 编码的 CSV 文件，最大 1 MiB。")

    def clean_roster(self):
        upload = self.cleaned_data["roster"]
        if upload.size > 1024 * 1024:
            raise ValidationError("文件超过 1 MiB，请拆分名单。")
        try:
            return upload.read().decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValidationError("请将文件另存为 CSV UTF-8 后重试。") from None


@transaction.atomic
def import_members(group, roster):
    reader = csv.DictReader(StringIO(roster, newline=""), strict=True)
    count = 0
    try:
        if sorted(reader.fieldnames or []) != sorted(MEMBER_COLUMNS):
            raise ValidationError("请使用模板表头：用户名、显示名称、邮箱。")
        for row in reader:
            if None in row or None in row.values():
                raise ValidationError(f"第 {reader.line_num} 行列数不正确。")
            user = User(
                username=User.normalize_username(row["用户名"].strip()), display_name=row["显示名称"].strip(),
                email=row["邮箱"].strip(), research_group=group,
            )
            user.set_unusable_password()
            try:
                user.full_clean()
                user.save(force_insert=True)
            except ValidationError as error:
                raise ValidationError(f"第 {reader.line_num} 行：{'；'.join(error.messages)}") from error
            except IntegrityError as error:
                raise ValidationError(f"第 {reader.line_num} 行无法创建，请核对用户名及课题组。") from error
            count += 1
    except csv.Error as error:
        raise ValidationError(f"第 {reader.line_num} 行附近的 CSV 格式有误。") from error
    if not count:
        raise ValidationError("名单中至少需要一名成员。")
    return count
