import io
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.test import APIClient

from smly_apps.audit.models import AuditLog
from smly_apps.testsupport.factories import access_token_for
from smly_apps.units.models import Building, Flat, Floor, Wing
from smly_apps.units.tests.base import UNITS, UnitTestCase

HEADER = "building,wing,floor,flat_number,flat_type,area_sqft"


class ImportTestCase(UnitTestCase):
    def upload(self, content: bytes, name: str = "units.csv", user=None, expected: int = 201, **extra):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(user or self.admin)}")
        data = {"society_id": self.green.pk, "file": SimpleUploadedFile(name, content), **extra}
        response = client.post(UNITS + "bulk-import/", data, format="multipart")
        self.assertEqual(response.status_code, expected, response.content)
        return response.json()

    def csv(self, *rows: str, **kwargs):
        return self.upload("\n".join([HEADER, *rows]).encode(), **kwargs)

    def xlsx(self, *rows: tuple, **kwargs):
        workbook = Workbook()
        for row in (HEADER.split(","), *rows):
            workbook.active.append(row)
        buffer = io.BytesIO()
        workbook.save(buffer)
        return self.upload(buffer.getvalue(), name="units.xlsx", **kwargs)

    def counts(self) -> tuple:
        return tuple(model.objects.filter(society=self.green).count() for model in (Building, Wing, Floor, Flat))

    def reasons(self, body: dict) -> list:
        return body["error"][0]["rows"]


class ImportTests(ImportTestCase):
    def test_creates_what_is_missing_and_reuses_the_rest(self):
        body = self.csv("tower,a,1,102,2BHK,900", "Tower,B,0,G1,,", "Court,,1,101,,", "Court,,1,102,,", "")
        self.assertEqual(
            body["data"], {"dryRun": False, "buildings": 1, "wings": 1, "floors": 2, "flats": 4}
        )
        self.assertEqual(self.counts(), (2, 2, 3, 5))
        self.assertEqual(Flat.objects.get(number="102", wing=self.wing).floor, self.floor)
        entry = AuditLog.objects.get(action="units_imported")
        self.assertEqual(entry.new_values["flats"], 4)

    def test_dry_run_saves_nothing(self):
        body = self.csv("Court,,1,101,,", expected=200, dry_run="true")
        self.assertEqual((body["data"]["dryRun"], body["data"]["flats"]), (True, 1))
        self.assertEqual(self.counts(), (1, 1, 1, 1))
        self.assertFalse(AuditLog.objects.filter(action="units_imported").exists())

    def test_one_bad_row_saves_nothing_and_every_bad_row_is_listed(self):
        body = self.csv(
            "Court,,1,101,,",
            "Tower,A,1,101,,",
            "Court,,1,101,,",
            "Court,A,1,103,,",
            "Tower,,1,104,,",
            "Court,,x,105,,",
            "Court,,1,,,",
            expected=400,
        )
        rows = self.reasons(body)
        self.assertEqual([reason.split(":")[0] for reason in rows], [f"Row {n}" for n in (3, 4, 5, 6, 7, 8)])
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_nothing_is_added_under_a_deactivated_record(self):
        Building.objects.filter(pk=self.tower.pk).update(is_active=False)
        self.csv("Tower,A,2,201,,", expected=400)

    def test_bad_files(self):
        self.upload(b"", expected=400)
        self.upload(HEADER.encode(), expected=400)
        self.upload(b"name,number\nTower,1", expected=400)
        self.upload(HEADER.encode() + b"\n\xff\xfe,,1,1,,", expected=400)
        self.upload(HEADER.encode(), name="units.xls", expected=400)
        self.upload(b"not a zip", name="units.xlsx", expected=400)
        self.upload(b"x" * (1024 * 1024 + 1), expected=400)
        self.csv(*[f"Court,,1,{n},," for n in range(5001)], expected=400)

    def test_who_may_import(self):
        for user in (self.guard, self.owner, self.nobody, self.blue_admin):
            expected = 404 if user == self.blue_admin else 403
            self.csv("Court,,1,101,,", user=user, expected=expected)
        self.csv("Court,,1,101,,", user=self.rwp)


class ExcelImportTests(ImportTestCase):
    def test_numbers_read_as_text(self):
        self.xlsx(("Court", None, 1, 101, None, 650.5), ("Court", None, 1.0, "007", "1BHK", None))
        self.assertEqual(set(Flat.objects.filter(building__name="Court").values_list("number", flat=True)),
                         {"101", "007"})

    def test_formula_cells_are_bad_rows(self):
        body = self.xlsx(("Court", None, 1, "=100+1", None, None), expected=400)
        self.assertEqual(self.reasons(body), ["Row 2: Formulas are not allowed"])

    def test_dry_run_and_duplicates(self):
        self.xlsx(("Court", None, 1, 101, None, None), expected=200, dry_run="true")
        self.xlsx(("Tower", "A", 1, 101, None, None), expected=400)

    def test_oversized_unzipped_content_is_refused(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("xl/worksheets/sheet1.xml", b"0" * (21 * 1024 * 1024))
        body = self.upload(buffer.getvalue(), name="units.xlsx", expected=400)
        self.assertIn("too large when unzipped", body["error"][0]["file"][0])
