"""Read the update time ETR NFL Main stored in its worksheet."""

from __future__ import annotations

from datetime import datetime


def stored_stamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        stamp = datetime.fromisoformat(value.strip())
    except ValueError:
        # The former CSV publisher stored a local Eastern label with minute precision.
        local, _, zone = value.strip().rpartition(" ")
        offset = {"EST": "-0500", "EDT": "-0400"}.get(zone)
        if offset is None:
            return None
        local = local.replace(" AM", "AM").replace(" PM", "PM")
        try:
            return datetime.strptime(f"{local} {offset}", "%a, %b %d, %Y %I:%M%p %z")
        except ValueError:
            return None
    return stamp if stamp.utcoffset() is not None else None
