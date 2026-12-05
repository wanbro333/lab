from django.contrib.auth import login, logout
from django.http import JsonResponse
from django.middleware.csrf import get_token
from django.views.decorators.http import require_GET, require_POST

from apps.core.http import api_error, parse_json
from .models import College
from .services import authenticate_member


def user_data(user):
    if not user.is_authenticated:
        return {"authenticated": False, "user": None}
    group = user.research_group
    return {
        "authenticated": True,
        "user": {
            "username": user.username,
            "display_name": user.display_name or user.username,
            "college": {"id": group.college_id, "name": group.college.name},
            "research_group": {"id": group.pk, "name": group.name},
            "is_staff": user.is_staff,
            "can_record_inbound": bool(user.active_research_group_id) and user.has_perm("inventory.record_inbound"),
        },
    }


@require_GET
def list_colleges(request):
    options = College.objects.filter(is_active=True).values("id", "name")
    return JsonResponse({"results": list(options)})


@require_GET
def list_research_groups(request, college_id):
    college = College.objects.filter(pk=college_id, is_active=True).first()
    if college is None:
        return api_error("学院不存在或已停用。", status=404)
    options = college.research_groups.filter(is_active=True).order_by("name").values("id", "name")
    return JsonResponse({"results": list(options)})


@require_GET
def csrf(request):
    return JsonResponse({"csrfToken": get_token(request)})


@require_GET
def me(request):
    return JsonResponse(user_data(request.user))


@require_POST
def sign_in(request):
    try:
        data = parse_json(request)
    except ValueError as error:
        return api_error(str(error))
    username, password = data.get("username"), data.get("password")
    if not isinstance(username, str) or not isinstance(password, str):
        return api_error("请填写用户名和密码。")
    if (
        not username.strip()
        or not password
        or len(username) > 150
        or len(password) > 1024
    ):
        return api_error("用户名或密码格式不正确。")
    college_id, group_id = data.get("college_id"), data.get("research_group_id")
    if any(type(value) is not int or not 0 < value <= 2**63 - 1 for value in (college_id, group_id)):
        return api_error("请选择学院和课题组，并提交对应的数字 ID。")
    user = authenticate_member(
        request, username=username, password=password, college_id=college_id, research_group_id=group_id,
    )
    if user is None:
        return api_error("登录失败，请核对账号、密码和所选学院、课题组。", status=401)
    login(request, user)
    return JsonResponse(user_data(user))


@require_POST
def sign_out(request):
    logout(request)
    return JsonResponse({"message": "已退出登录。"})
