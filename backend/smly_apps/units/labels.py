"""Names and flat numbers that look the same are stored the same."""
import unicodedata

from rest_framework import serializers

JOINERS = "\u200c\u200d"  # Hindi and other scripts use them to shape letters
INVISIBLE = {"\u034f", *(chr(code) for code in range(0xFE00, 0xFE10))}


def clean_label(text: str) -> str:
    """Full-width letters become ordinary ones, invisible characters go, spaces are single."""
    kept: list = []
    for char in unicodedata.normalize("NFKC", text):
        if char in INVISIBLE:
            continue
        if unicodedata.category(char) == "Cf" and not (char in JOINERS and kept and not kept[-1].isascii()):
            continue
        kept.append(char)
    return " ".join("".join(kept).split())


class LabelField(serializers.CharField):
    def to_internal_value(self, data):
        value = clean_label(super().to_internal_value(data))
        if not value and not self.allow_blank:
            self.fail("blank")
        return value
