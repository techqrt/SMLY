import datetime as dt
import io
import re
import zipfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from openpyxl import Workbook
from rest_framework.test import APIClient

from smly_apps.audit.models import AuditLog
from smly_apps.finance.models import Fund
from smly_apps.maintenance.models import Bill
from smly_apps.parking.models import ParkingAllocation, ParkingSlot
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


class SpreadsheetDamageTests(ImportTestCase):
    def test_dates_times_errors_and_fractions_are_refused(self):
        rows = [("Court", "", 1, value, "", "") for value in (
            dt.datetime(2026, 1, 12), dt.time(10, 30), True, "#REF!", 101.5, "12-Jan", "1.01E+03", "101.0", "Jan-12"
        )]
        body = self.xlsx(*rows, expected=400)
        self.assertEqual(len(self.reasons(body)), len(rows))
        self.assertEqual(self.counts(), (1, 1, 1, 1))

    def test_usual_numbers_still_import(self):
        rows = [("Court", "", 1, value, "", 950.5) for value in (101.0, "007", "12-1", "A-101", "G1", "१०१")]
        self.assertEqual(self.xlsx(*rows)["data"]["flats"], 6)

    def test_lost_letters_are_refused(self):
        self.assertIn("CSV UTF-8", self.reasons(self.csv("????? ???,,1,101,,", expected=400))[0])
        self.csv("Court,,1,101,?? ????,", expected=400)

    def test_rows_past_the_declared_size_are_read(self):
        body = self.upload(
            _declared(b'<dimension ref="A1:F2"/>', [("Court", "", 1, n, "", "") for n in ("1", "2", "3")]),
            name="units.xlsx",
        )
        self.assertEqual(body["data"]["flats"], 3)

    def test_a_row_past_excels_limit_is_refused(self):
        far = b'<row r="1048577"><c r="A1048577" t="inlineStr"><is><t>x</t></is></c></row></sheetData>'
        content = _declared(b"", [("Court", "", 1, "1", "", "")], (b"</sheetData>", far))
        self.assertIn("goes beyond row", self.upload(content, name="units.xlsx", expected=400)["error"][0]["file"][0])


def _declared(dimension: bytes, rows: list, swap: tuple | None = None) -> bytes:
    """A workbook whose sheet declares a size of our choosing."""
    workbook = Workbook()
    for row in (HEADER.split(","), *rows):
        workbook.active.append(row)
    made, out = io.BytesIO(), io.BytesIO()
    workbook.save(made)
    with zipfile.ZipFile(made) as source, zipfile.ZipFile(out, "w") as target:
        for entry in source.infolist():
            data = source.read(entry)
            if entry.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'<dimension ref="[^"]*"\s*/>', dimension, data)
                data = data.replace(*swap) if swap else data
            target.writestr(entry.filename, data)
    return out.getvalue()


class LookAlikeTests(ImportTestCase):
    def test_look_alikes_are_the_same_flat(self):
        for number in ("10\u200b1", "\ufeff101", "１０１", "101\u00ad", "101\u200d"):
            with self.subTest(number=number):
                self.post("flats/", {"floor_id": self.floor.pk, "number": number}, expected=409)
        self.post("buildings/", {"society_id": self.green.pk, "name": "Ｔower\u200b"}, expected=409)
        self.csv("Tower,A,1,１０１,,", expected=400)
        self.post("flats/", {"floor_id": self.floor.pk, "number": "\u200b"}, expected=400)

    def test_hindi_keeps_its_joiners(self):
        name = "क्\u200dष भवन"
        self.assertEqual(self.post("buildings/", {"society_id": self.green.pk, "name": name})["name"], name)


class DeactivateFlatTests(UnitTestCase):
    def test_parking_blocks_and_unpaid_bills_need_confirmation(self):
        slot = ParkingSlot.objects.create(society=self.green, number="P1", slot_type="car")
        parked = ParkingAllocation.objects.create(
            society=self.green, slot=slot, flat=self.flat, starts_on=dt.date.today(), allocated_by=self.admin
        )
        path = f"flats/{self.flat.pk}/"
        self.delete(path + "?confirm=true", expected=409)
        ParkingAllocation.objects.filter(pk=parked.pk).update(ended_at=timezone.now())
        fund = Fund.objects.create(society=self.green, name="Main", fund_type="maintenance")
        Bill.objects.create(
            society=self.green, number=1, flat=self.flat, fund=fund, period=dt.date.today().replace(day=1),
            issue_date=dt.date.today(), due_date=dt.date.today(), charges_total=100,
        )
        self.delete(path, expected=409)
        self.patch(path, {"is_active": False}, expected=409)
        self.patch(path, {"is_active": False, "confirm": True})
        self.patch(path, {"is_active": True})
        self.delete(path + "?confirm=true")
