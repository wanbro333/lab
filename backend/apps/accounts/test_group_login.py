from django.contrib.auth import SESSION_KEY
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from .models import College, ResearchGroup, User


class GroupLoginTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = ResearchGroup.objects.get(name="课题组一", college__name="智能科学与技术学院")
        cls.other = ResearchGroup.objects.create(college=College.objects.create(name="乙学院"), name=cls.group.name)
        cls.sibling = ResearchGroup.objects.create(college=cls.group.college, name="课题组二")
        cls.member = User.objects.create_user("member", research_group=cls.group, password="test-password")

    def credentials(self, **changes):
        return {
            "username": "member", "password": "test-password", "college_id": self.group.college_id,
            "research_group_id": self.group.pk, **changes,
        }

    def post_login(self, payload):
        return self.client.post("/api/auth/login/", payload, content_type="application/json")

    def test_options_are_public_and_scoped(self):
        college = self.group.college
        self.sibling.is_active = False
        self.sibling.save()
        colleges = self.client.get("/api/auth/colleges/").json()["results"]
        self.assertIn({"id": college.pk, "name": college.name}, colleges)
        self.assertNotIn("历史归属待核对", [option["name"] for option in colleges])
        path = f"/api/auth/colleges/{college.pk}/research-groups/"
        self.assertEqual(self.client.get(path).json()["results"], [{"id": self.group.pk, "name": self.group.name}])
        empty = College.objects.create(name="新学院")
        self.assertEqual(self.client.get(f"/api/auth/colleges/{empty.pk}/research-groups/").json(), {"results": []})
        college.is_active = False
        college.save()
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get("/api/auth/colleges/9999/research-groups/").status_code, 404)

    def test_selection_and_credentials_must_all_match_before_session(self):
        for changes in (
            {"college_id": self.other.college_id}, {"research_group_id": self.sibling.pk},
            {"college_id": self.other.college_id, "research_group_id": self.other.pk},
            {"research_group_id": 99999}, {"password": "wrong"}, {"username": "absent"},
        ):
            with self.subTest(changes=changes):
                response = self.post_login(self.credentials(**changes))
                self.assertEqual(response.status_code, 401)
                self.assertNotIn(SESSION_KEY, self.client.session)
        result = self.post_login(self.credentials())
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.client.session[SESSION_KEY], str(self.member.pk))
        self.assertEqual(result.json(), self.client.get("/api/auth/me/").json())
        self.assertEqual(result.json()["user"]["research_group"], {"id": self.group.pk, "name": self.group.name})
        self.assertEqual(result.json()["user"]["college"]["id"], self.group.college_id)

    def test_disabled_organization_cannot_start_session(self):
        for obj in (self.group, self.group.college):
            obj.is_active = False
            obj.save()
            self.assertEqual(self.post_login(self.credentials()).status_code, 401)
            self.assertNotIn(SESSION_KEY, self.client.session)
            obj.is_active = True
            obj.save()

    def test_invalid_or_missing_ids(self):
        for key in ("college_id", "research_group_id"):
            payload = self.credentials()
            del payload[key]
            self.assertEqual(self.post_login(payload).status_code, 400)
            for invalid in (False, True, None, -1, "2", 1.5):
                self.assertEqual(self.post_login(self.credentials(**{key: invalid})).status_code, 400)
        self.assertNotIn(SESSION_KEY, self.client.session)


class MemberImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.group = ResearchGroup.objects.get(name="课题组一", college__name="智能科学与技术学院")
        cls.admin = User.objects.create_superuser("root", research_group=cls.group)

    def setUp(self):
        self.client.force_login(self.admin)
        self.url = reverse("admin:accounts_user_import")

    def upload(self, rows):
        header = "用户名,显示名称,邮箱\r\n"
        return self.client.post(self.url, {
            "research_group": self.group.pk, "roster": SimpleUploadedFile("members.csv", (header + rows).encode("utf-8-sig")),
        })

    def test_changelist_template_and_import(self):
        self.assertContains(self.client.get(reverse("admin:accounts_user_changelist")), self.url)
        self.assertEqual(self.client.get(self.url + "?template=1").content.decode("utf-8-sig"), "用户名,显示名称,邮箱\r\n")
        self.assertRedirects(self.upload('new,"张,三",new@example.com\r\nsecond,,\r\n'), reverse("admin:accounts_user_changelist"))
        user = User.objects.get(username="new")
        self.assertEqual((user.display_name, user.email, user.research_group), ("张,三", "new@example.com", self.group))
        self.assertFalse(user.has_usable_password())
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertEqual(User.objects.get(username="second").research_group, self.group)

    def test_invalid_file_rolls_back_and_preserves_existing_users(self):
        for row in ("root,改名,", "new,重名,", "another,,invalid-email", "another,extra,,column"):
            result = self.upload("new,,\r\n" + row + "\r\n")
            self.assertContains(result, "第 3 行")
            self.assertFalse(User.objects.filter(username="new").exists())
            self.admin.refresh_from_db()
            self.assertEqual(self.admin.display_name, "")

    def test_imported_member_can_sign_in_after_admin_sets_password(self):
        self.assertEqual(self.upload("new,,\r\n").status_code, 302)
        user = User.objects.get(username="new")
        password = "Member-demo-pass-435!"
        change_password = reverse("admin:auth_user_password_change", args=[user.pk])
        self.assertEqual(self.client.post(change_password, {"password1": password, "password2": password}).status_code, 302)
        browser = Client(enforce_csrf_checks=True)
        token = browser.get("/api/auth/csrf/").json()["csrfToken"]
        result = browser.post("/api/auth/login/", {
            "username": user.username, "password": password, "college_id": self.group.college_id,
            "research_group_id": self.group.pk,
        }, content_type="application/json", HTTP_X_CSRFTOKEN=token)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(browser.get("/api/auth/me/").json()["user"]["username"], user.username)

    def test_import_requires_enabled_organization(self):
        self.group.college.is_active = False
        self.group.college.save()
        self.assertTrue(self.upload("new,,\r\n").context["form"].has_error("research_group"))
        self.assertFalse(User.objects.filter(username="new").exists())

    def test_import_requires_user_administration_permissions(self):
        staff = User.objects.create_user("staff", is_staff=True, research_group=self.group)
        staff.user_permissions.add(Permission.objects.get(content_type__app_label="accounts", codename="add_user"))
        self.client.force_login(staff)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.upload("new,,\r\n").status_code, 403)
        self.assertFalse(User.objects.filter(username="new").exists())
