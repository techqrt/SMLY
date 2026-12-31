"""The font every PDF uses: one file covering English and Hinglish, Hindi and the rupee sign.

Hindi also needs shaping (`uharfbuzz`), or vowel signs and joined letters come out wrong. Other
Indian scripts are not covered. Noto Sans Devanagari, SIL Open Font License: `fonts/OFL.txt`.
"""
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph

FONT = "NotoSans"
BOLD = "NotoSans-Bold"
_FILES = {FONT: "NotoSansDevanagari-Regular.ttf", BOLD: "NotoSansDevanagari-Bold.ttf"}

for _name, _file in _FILES.items():
    _font = TTFont(_name, str(Path(__file__).parent / "fonts" / _file))
    if not _font.shapable:
        raise RuntimeError("uharfbuzz is needed to write Hindi in PDFs")
    pdfmetrics.registerFont(_font)
pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=BOLD, italic=FONT, boldItalic=BOLD)


def style(name: str, **changes) -> ParagraphStyle:
    """A sample style (`Title`, `Normal`) in this font, with shaping on."""
    base = getSampleStyleSheet()[name]
    font = BOLD if name == "Title" else FONT
    return ParagraphStyle(f"smly-{name}-{len(changes)}", parent=base, fontName=font, shaping=1, **changes)


CELL_CHARS = 300
CELL_LINES = 25


def fitted(text: str, width: float, size: float = 10) -> str:
    """Typed text as one run, cut to what a column holds in `CELL_LINES` lines. A table row cannot
    run over a page, so line breaks or a very long text would otherwise fail the whole file."""
    # A letter is at most about as wide as the type size; 12 points are the cell's padding.
    most = min(CELL_CHARS, CELL_LINES * max(1, int((width - 12) / size)))
    text = " ".join(text.split())
    return text if len(text) <= most else text[: most - 1] + "…"


def cell(value, width: float, size: float = 10, bold: bool = False, align: int = 0):
    """One table cell. ReportLab shapes paragraphs correctly but not plain table strings (Hindi
    vowel signs land in the wrong place), so anything but short English becomes a paragraph."""
    text = str(value)
    font = BOLD if bold else FONT
    if text.isascii() and "\n" not in text and stringWidth(text, font, size) <= width - 12:
        return text
    made = ParagraphStyle(
        f"smly-cell-{size}-{bold}-{align}", fontName=font, fontSize=size, leading=size * 1.35,
        alignment=align, shaping=1, splitLongWords=1,
    )
    return Paragraph(escape(text).replace("\n", "<br/>"), made)


def table_font(size: float = 10, header_rows: int = 1) -> list:
    """Table style commands matching `cell`."""
    return [
        ("FONTNAME", (0, 0), (-1, -1), FONT),
        ("FONTNAME", (0, 0), (-1, header_rows - 1), BOLD),
        ("FONTSIZE", (0, 0), (-1, -1), size),
        ("LEADING", (0, 0), (-1, -1), size * 1.35),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
