"""One way of writing a number plate, for storing and for looking one up."""
import re


def plate_form(value: str) -> str:
    return re.sub(r"[\s\-.]", "", value).upper()
