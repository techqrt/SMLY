"""Filling a template. Only the named placeholders; never `str.format`."""
import re

PLACEHOLDERS = ("title", "message", "society", "name", "number", "flat", "amount", "due")
_FIELD = re.compile(r"\{([^{}]*)\}")


def unknown(text: str) -> list:
    return sorted(set(_FIELD.findall(text)) - set(PLACEHOLDERS))


def fill(text: str, notification) -> str:
    """Raises KeyError when the message has nothing for a placeholder."""
    values = {
        "title": notification.title, "message": notification.body,
        "society": notification.society.name, "name": notification.user.name,
        **{key: str(value) for key, value in notification.data.items() if key in PLACEHOLDERS},
    }
    return _FIELD.sub(lambda found: values[found.group(1)], text)
