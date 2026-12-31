import datetime as dt
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile

from smly_apps.community.tests.test_posts import CommunityTestCase
from smly_apps.documents.models import Document
from smly_apps.residents.models import Occupancy
from smly_apps.testsupport.factories import access_token_for
from smly_apps.visitors.tests.test_visitors import PNG, client_for

BASE = "/api/v1/documents/"
PDF = b"%PDF-1.4 bylaws"


class DocumentTestCase(CommunityTestCase):
    def setUp(self):
        super().setUp()
        self.category = self.doc(
            self.admin, "post", "categories/", {"society_id": self.green.pk, "name": "Bylaws"}, 201
        )["categoryId"]

    def doc(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def upload(self, user=None, content=PDF, expected=201, **changes):
        body = {
            "society_id": self.green.pk, "category_id": self.category, "title": "Bylaws 2026",
            "file": SimpleUploadedFile("bylaws.pdf", content), "admins_only": "false", **changes,
        }
        with self.captureOnCommitCallbacks(execute=True):
            response = client_for(access_token_for(user or self.admin)).post(BASE, body, format="multipart")
        return self.data(response, expected)

    def found(self, user, path="") -> list:
        return [row["documentId"] for row in self.doc(user, "get", path)["data"]]

    def url(self, user, pk) -> str:
        return self.doc(user, "get", f"{pk}/download/")["url"]

    def status(self, user, url) -> int:
        return client_for(access_token_for(user)).get(url).status_code


class DocumentTests(DocumentTestCase):
    def test_owner_and_tenant_download_the_same(self):
        made = self.upload()
        pk = made["documentId"]
        self.assertEqual((made["fileName"], made["adminsOnly"]), ("bylaws.pdf", False))
        for user in (self.resident, self.tenant, self.neighbour):
            self.assertEqual(self.found(user), [pk])
            self.assertEqual(self.found(user, "my-documents/"), [pk])
            self.assertEqual(self.told(user), ["document_published"])
            self.assertEqual(self.status(user, self.url(user, pk)), 200)
        self.assertNotIn("uploadedBy", self.doc(self.tenant, "get", f"{pk}/"))
        self.assertEqual(self.found(self.admin, "my-documents/"), [])

    def test_wings_and_admins_only(self):
        wing = self.upload(wing_ids=[self.wing.pk], notify="false")["documentId"]
        private = self.upload(admins_only="true")["documentId"]
        self.assertEqual(self.found(self.tenant), [wing])
        self.assertEqual(self.found(self.neighbour), [])
        self.assertEqual(self.told(self.tenant), [])
        self.doc(self.neighbour, "get", f"{wing}/download/", expected=404)
        self.doc(self.tenant, "get", f"{private}/", expected=404)
        self.assertEqual(len(self.found(self.admin)), 2)

    def test_access_ends_with_moving_out_and_archiving(self):
        pk = self.upload()["documentId"]
        url = self.url(self.tenant, pk)
        Occupancy.objects.filter(resident__user=self.tenant).update(end_date=dt.date(2026, 1, 1))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.doc(self.tenant, "get", expected=403)
        mine = self.url(self.resident, pk)
        self.doc(self.admin, "delete", f"{pk}/")
        self.assertEqual(self.client.get(mine).status_code, 404)
        self.assertEqual(self.found(self.resident), [])
        self.assertIsNotNone(self.doc(self.admin, "get", f"{pk}/")["archivedAt"])
        self.doc(self.admin, "patch", f"{pk}/", {"title": "x"}, 409)

    def test_what_is_refused(self):
        self.upload(user=self.tenant, expected=403)
        self.upload(user=self.watch, expected=403)
        self.doc(self.watch, "get", expected=403)
        self.upload(society_id=self.blue.pk, expected=404)
        self.upload(wing_ids=[999999], expected=404)
        self.upload(content=b"MZ program", expected=400)
        self.upload(content=PDF + b"0" * (10 * 1024 * 1024), expected=400)
        self.upload(content=PNG + b"0" * (6 * 1024 * 1024))
        self.doc(self.admin, "post", "categories/", {"society_id": self.green.pk, "name": "bylaws"}, 409)
        self.doc(self.admin, "delete", f"categories/{self.category}/")
        self.upload(expected=409)
        self.assertEqual(self.doc(self.tenant, "get", "categories/")["totalCount"], 0)

    def test_a_notification_fault_does_not_fail_the_upload(self):
        with mock.patch("smly_apps.notifications.events.store", side_effect=RuntimeError):
            with self.assertLogs("smly_apps.notifications.events", "ERROR"):
                self.upload()
        self.assertEqual(Document.objects.count(), 1)
