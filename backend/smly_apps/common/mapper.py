from rest_framework.exceptions import ValidationError


def map_rows(rows: list[dict], columns: dict[str, str], values: str = "") -> list[dict]:
    """Renames ORM keys to response keys. A dotted response key nests the value.

    `values` is the client's comma separated list of response keys to return.
    """
    selected = _selected_columns(columns, values)
    return [_map_row(row, selected) for row in rows]


def _selected_columns(columns: dict[str, str], values: str) -> dict[str, str]:
    wanted = [value.strip() for value in values.split(",") if value.strip()]
    if not wanted:
        return columns
    unknown = [value for value in wanted if value not in columns.values()]
    if unknown:
        raise ValidationError({"values": f"Unknown columns: {', '.join(unknown)}"})
    return {source: target for source, target in columns.items() if target in wanted}


def _map_row(row: dict, columns: dict[str, str]) -> dict:
    result: dict = {}
    for source, target in columns.items():
        if source not in row:
            continue
        *parents, key = target.split(".")
        current = result
        for parent in parents:
            current = current.setdefault(parent, {})
        current[key] = row[source]
    return result
