"""Reads an uploaded CSV or `.xlsx` file into rows. Nothing here touches the database."""
import csv
import io
import re
import zipfile
from collections.abc import Iterator

from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError

COLUMNS = ("building", "wing", "floor", "flat_number", "flat_type", "area_sqft")
REQUIRED = ("building", "floor", "flat_number")
MAX_BYTES = 1024 * 1024
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 20
MAX_SHEET_ROWS = 1_048_576  # Excel's own limit
MONTHS = "(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)"
CHANGED = re.compile(
    rf"^(\d{{1,2}}-{MONTHS}(-\d{{2,4}})?|{MONTHS}-\d{{2}}"  # 12-Jan, Jan-12
    r"|\d{4}-\d{1,2}-\d{1,2}( [\d:]+)?|\d{1,2}/\d{1,2}/\d{2,4}|\d{1,2}-\d{1,2}-\d{4}"
    r"|\d{1,2}:\d{2}(:\d{2})?( [ap]m)?"
    r"|\d+\.\d+|\d+(\.\d+)?e\+\d+|true|false"
    r"|#(ref!|value!|name\?|div/0!|n/a|num!|null!))$",
    re.IGNORECASE,
)


def read_rows(upload) -> list[tuple[int, dict, str]]:
    """Returns (row number in the file, values by column, problem) for each non-blank row."""
    if upload.size > MAX_BYTES:
        raise _error("The file is larger than 1 MB")
    name = upload.name.lower()
    if name.endswith(".csv"):
        table = _read_csv(upload.read())
    elif name.endswith(".xlsx"):
        table = _read_xlsx(upload.read())
    else:
        raise _error("Upload a .csv or .xlsx file")

    header: list = []
    rows: list = []
    # One row at a time: a tiny file can name a row millions down, and blank ones must not pile up.
    for number, (cells, formula, kinds) in enumerate(table, start=1):
        if number > MAX_SHEET_ROWS:
            raise _error(f"The sheet goes beyond row {MAX_SHEET_ROWS}")
        if number == 1:
            header = _header(cells)
            continue
        if not any(cells):
            continue
        found = {column: index for index, column in enumerate(header) if column and index < len(cells)}
        values = {column: cells[index] for column, index in found.items()}
        problem = "Formulas are not allowed" if formula else _spoiled(values, {c: kinds.get(i) for c, i in found.items()})
        rows.append((number, values, problem))
        if len(rows) > MAX_ROWS:
            raise _error(f"The file has more than {MAX_ROWS} rows")
    if not header:
        raise _error("The file is empty")
    if not rows:
        raise _error("The file has no data rows")
    return rows


def _spoiled(values: dict, kinds: dict) -> str:
    """What a spreadsheet may have done to a value: better refused than stored as a flat."""
    for column in COLUMNS:
        value, kind = values.get(column, ""), kinds.get(column)
        if kind in ("d", "b", "e"):
            return f"{column}: a date, time, true/false or error cell; type it as text"
        if column in ("floor", "area_sqft"):
            continue
        if column == "flat_number" and (kind == "fraction" or CHANGED.match(value)):
            return "flat_number: looks like a date, number or error made by a spreadsheet; type it as text"
        if "?" in value:
            return f"{column}: has '?', so letters were probably lost; save the file as CSV UTF-8 or .xlsx"
    return ""


def _header(cells: list[str]) -> list[str]:
    header = [cell.lower() for cell in cells]
    unknown = [cell for cell in header if cell and cell not in COLUMNS]
    missing = [column for column in REQUIRED if column not in header]
    named = [cell for cell in header if cell]
    if unknown or missing or len(named) != len(set(named)):
        raise _error(f"The first row must name the columns: {', '.join(COLUMNS)}")
    return header


def _read_csv(content: bytes) -> Iterator[tuple[list[str], bool, dict]]:
    try:
        text = content.decode("utf-8-sig")
        for row in csv.reader(io.StringIO(text, newline="")):
            yield [cell.strip() for cell in row], False, {}
    except (UnicodeDecodeError, csv.Error):
        raise _error("The CSV file must be valid UTF-8") from None


def _read_xlsx(content: bytes) -> Iterator[tuple[list[str], bool, dict]]:
    _check_unzipped_size(content)
    try:
        # openpyxl parses through defusedxml when it is installed.
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        sheet = workbook.worksheets[0]
        # The size a file declares may be wrong, and rows past it would be skipped in silence.
        sheet.reset_dimensions()
        for row in sheet.iter_rows(max_col=MAX_COLUMNS):
            formula = any(cell.data_type == "f" for cell in row)
            kinds = {index: _kind(cell) for index, cell in enumerate(row) if cell.value is not None}
            yield [_text(cell.value) for cell in row], formula, kinds
        workbook.close()
    except Exception:  # a damaged or hostile file can fail in many ways inside the parser
        raise _error("The Excel file could not be read") from None


def _kind(cell) -> str:
    if isinstance(cell.value, float) and not cell.value.is_integer():
        return "fraction"
    return cell.data_type


def _check_unzipped_size(content: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            size = sum(entry.file_size for entry in archive.infolist())
    except zipfile.BadZipFile:
        raise _error("The Excel file could not be read") from None
    if size > MAX_UNZIPPED_BYTES:
        raise _error("The Excel file is too large when unzipped")


def _text(value: object) -> str:
    """Excel stores 101 as a number; it must read "101", not "101.0"."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _error(message: str) -> ValidationError:
    return ValidationError({"file": [message]})
