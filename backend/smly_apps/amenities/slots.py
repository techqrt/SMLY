"""How many bookings overlap, and when there is room."""


def busy_times(bookings: list, capacity: int) -> list:
    """The stretches, as (start, end), during which no further booking fits."""
    changes = sorted([(start, 1) for start, _ in bookings] + [(end, -1) for _, end in bookings])
    count, since, full = 0, None, []
    for moment, step in changes:
        # At one moment the endings sort first, so back-to-back bookings do not overlap.
        count += step
        if count >= capacity and since is None:
            since = moment
        elif count < capacity and since is not None:
            if moment > since:
                if full and full[-1][1] == since:
                    full[-1] = (full[-1][0], moment)
                else:
                    full.append((since, moment))
            since = None
    return full


def has_room(bookings: list, capacity: int, start, end) -> bool:
    return not any(start < until and since < end for since, until in busy_times(bookings, capacity))


def free_times(bookings: list, capacity: int, opens, closes) -> list:
    free, cursor = [], opens
    for since, until in busy_times(bookings, capacity):
        if since > cursor:
            free.append((cursor, min(since, closes)))
        cursor = max(cursor, until)
    if cursor < closes:
        free.append((cursor, closes))
    return free
