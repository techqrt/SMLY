from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.testsupport.models import Note


@override_settings(ROOT_URLCONF="smly_apps.testsupport.api")
class ApiTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.green = make_society("Org A", "GREEN")
        cls.blue = make_society("Org A", "BLUE")
        cls.other = make_society("Org B", "OTHER")
        cls.green_note = Note.objects.create(society=cls.green, title="Green note")
        cls.blue_note = Note.objects.create(society=cls.blue, title="Blue note")
        cls.other_note = Note.objects.create(society=cls.other, title="Other note")

        cls.admin = make_user("9000000001")
        make_member(cls.admin, Roles.society_admin, cls.green)
        cls.rwp = make_user("9000000002")
        make_member(cls.rwp, Roles.rwp_super_admin, organization=cls.green.organization)
        cls.outsider = make_user("9000000003")
        make_member(cls.outsider, Roles.owner, cls.green)

    def client_for(self, user=None) -> APIClient:
        client = APIClient()
        if user:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(user)}")
        return client

    def titles(self, user, query: str = "", **headers) -> list:
        response = self.client_for(user).get(f"/notes/{query}", **headers)
        self.assertEqual(response.status_code, 200, response.content)
        return [row["title"] for row in response.json()["data"]["data"]]


class AccessTests(ApiTestCase):
    def test_anonymous_gets_401(self):
        response = self.client_for().get("/notes/")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["status"], False)

    def test_bad_token_gets_401(self):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION="Bearer not-a-token")
        self.assertEqual(client.get("/notes/").status_code, 401)

    def test_wrong_role_gets_403(self):
        self.assertEqual(self.client_for(self.outsider).get("/notes/").status_code, 403)

    def test_endpoint_without_permission_is_denied(self):
        self.assertEqual(self.client_for(self.rwp).get("/undeclared/").status_code, 403)

    def test_deactivated_user_is_rejected(self):
        client = self.client_for(self.admin)
        self.admin.deactivate()
        self.assertEqual(client.get("/notes/").status_code, 401)


class IsolationTests(ApiTestCase):
    def test_society_admin_sees_only_own_society(self):
        self.assertEqual(self.titles(self.admin), ["Green note"])

    def test_rwp_admin_sees_own_organization_only(self):
        self.assertEqual(self.titles(self.rwp), ["Green note", "Blue note"])

    def test_header_narrows_to_one_own_society(self):
        self.assertEqual(self.titles(self.rwp, HTTP_X_SOCIETY_ID=str(self.blue.pk)), ["Blue note"])

    def test_foreign_or_malformed_header_is_404(self):
        for value in (str(self.other.pk), str(self.blue.pk), "abc", "-1", "999999", ""):
            with self.subTest(value=value):
                response = self.client_for(self.admin).get("/notes/", HTTP_X_SOCIETY_ID=value)
                self.assertEqual(response.status_code, 404)

    def test_foreign_object_id_is_404(self):
        client = self.client_for(self.admin)
        self.assertEqual(client.get(f"/notes/{self.green_note.pk}/").status_code, 200)
        self.assertEqual(client.get(f"/notes/{self.blue_note.pk}/").status_code, 404)
        self.assertEqual(client.get(f"/notes/{self.other_note.pk}/").status_code, 404)

    def test_search_and_filter_do_not_widen_scope(self):
        self.assertEqual(self.titles(self.admin, "?search_key=note"), ["Green note"])
        self.assertEqual(self.titles(self.admin, "?filter_key=title&filter_value=Blue"), [])

    def test_role_in_one_society_does_not_carry_to_another(self):
        make_member(self.admin, Roles.owner, self.blue)
        self.assertEqual(self.titles(self.admin), ["Green note"])
        client = self.client_for(self.admin)
        self.assertEqual(client.get("/notes/", HTTP_X_SOCIETY_ID=str(self.blue.pk)).status_code, 403)

    def test_inactive_membership_society_or_organization_gives_no_access(self):
        for target in (self.admin.memberships.get(), self.green, self.green.organization):
            with self.subTest(target=type(target).__name__):
                target.is_active = False
                target.save()
                self.assertEqual(self.client_for(self.admin).get("/notes/").status_code, 403)
                target.is_active = True
                target.save()

    def test_organization_is_taken_from_the_society(self):
        self.assertEqual(self.other_note.organization_id, self.other.organization_id)


class ListInputTests(ApiTestCase):
    def test_pages_and_urls(self):
        first = self.client_for(self.rwp).get("/notes/?limit=1&search_key=note").json()["data"]
        self.assertEqual((first["presentPage"], first["totalPage"], first["totalCount"]), (1, 2, 2))
        self.assertIn("page_num=2", first["nextPageUrl"])
        self.assertNotIn("previousPageUrl", first)
        second = self.client_for(self.rwp).get("/notes/?limit=1&page_num=2").json()["data"]
        self.assertIn("page_num=1", second["previousPageUrl"])
        self.assertNotIn("nextPageUrl", second)

    def test_sorting(self):
        self.assertEqual(self.titles(self.rwp, "?sort_by=title"), ["Blue note", "Green note"])
        self.assertEqual(self.titles(self.rwp, "?sort_by=title&sort_order=desc"), ["Green note", "Blue note"])

    def test_encoded_values_are_decoded(self):
        self.assertEqual(self.titles(self.admin, "?search_key=Green%20note"), ["Green note"])

    def test_date_range(self):
        self.assertEqual(self.titles(self.admin, "?from_date=2000-01-01&to_date=2999-01-01"), ["Green note"])
        self.assertEqual(self.titles(self.admin, "?to_date=2000-01-01"), [])

    def test_values_selects_columns_and_nests(self):
        row = self.client_for(self.admin).get("/notes/?values=title,society.name").json()["data"]["data"][0]
        self.assertEqual(row, {"title": "Green note", "society": {"name": "Society GREEN"}})

    def test_invalid_input_is_400(self):
        queries = (
            "limit=101", "limit=0", "page_num=0", "page_num=9", "page_num=x", "sort_by=society__organization",
            "filter_key=organization__name&filter_value=a", "sort_order=sideways", "values=password",
            "from_date=01-01-26", "from_date=2026-02-01&to_date=2026-01-01",
        )
        for query in queries:
            with self.subTest(query=query):
                response = self.client_for(self.admin).get(f"/notes/?{query}")
                self.assertEqual(response.status_code, 400, response.content)
                self.assertEqual(response.json()["status"], False)


class ErrorTests(ApiTestCase):
    def test_conflict_hides_database_text(self):
        response = self.client_for(self.admin).get("/conflict/")
        self.assertEqual(response.status_code, 409)
        self.assertNotIn("secret_table_name", response.content.decode())

    def test_crash_hides_exception_text(self):
        with self.assertLogs("smly_apps.common.exceptions", level="ERROR"):
            response = self.client_for(self.admin).get("/crash/")
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response.json(), {"status": False, "message": "Server Error", "error": ["Server Error"]})

    def test_wrong_method_and_unknown_url_use_envelope(self):
        for response in (self.client_for(self.admin).post("/notes/"), self.client_for().get("/nowhere/")):
            self.assertIn(response.status_code, (404, 405))
            self.assertEqual(response.json()["status"], False)

    def test_response_carries_request_id(self):
        self.assertEqual(len(self.client_for().get("/notes/")["X-Request-ID"]), 32)
