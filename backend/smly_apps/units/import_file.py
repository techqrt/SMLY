"""Reads an uploaded CSV or `.xlsx` file into rows. Nothing here touches the database."""
import csv
import io
import zipfile

from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError

COLUMNS = ("building", "wing", "floor", "flat_number", "flat_type", "area_sqft")
REQUIRED = ("building", "floor", "flat_number")
MAX_BYTES = 1024 * 1024
MAX_UNZIPPED_BYTES = 20 * 1024 * 1024
MAX_ROWS = 5000
MAX_COLUMNS = 20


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
    if not table:
        raise _error("The file is empty")
    header = _header(table[0][0])

    rows = []
    for number, (cells, formula) in enumerate(table[1:], start=2):
        if not any(cells):
            continue
        values = {column: cells[index] for index, column in enumerate(header) if column and index < len(cells)}
        rows.append((number, values, "Formulas are not allowed" if formula else ""))
        if len(rows) > MAX_ROWS:
            raise _error(f"The file has more than {MAX_ROWS} rows")
    if not rows:
        raise _error("The file has no data rows")
    return rows


def _header(cells: list[str]) -> list[str]:
    header = [cell.lower() for cell in cells]
    unknown = [cell for cell in header if cell and cell not in COLUMNS]
    missing = [column for column in REQUIRED if column not in header]
    named = [cell for cell in header if cell]
    if unknown or missing or len(named) != len(set(named)):
        raise _error(f"The first row must name the columns: {', '.join(COLUMNS)}")
    return header


def _read_csv(content: bytes) -> list[tuple[list[str], bool]]:
    try:
        text = content.decode("utf-8-sig")
        return [([cell.strip() for cell in row], False) for row in csv.reader(io.StringIO(text, newline=""))]
    except (UnicodeDecodeError, csv.Error):
        raise _error("The CSV file must be valid UTF-8") from None


def _read_xlsx(content: bytes) -> list[tuple[list[str], bool]]:
    _check_unzipped_size(content)
    try:
        # openpyxl parses through defusedxml when it is installed.
        workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
        table = []
        for row in workbook.worksheets[0].iter_rows(max_col=MAX_COLUMNS):
            formula = any(cell.data_type == "f" for cell in row)
            table.append(([_text(cell.value) for cell in row], formula))
        workbook.close()
    except Exception:  # a damaged or hostile file can fail in many ways inside the parser
        raise _error("The Excel file could not be read") from None
    return table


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
