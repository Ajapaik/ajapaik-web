from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from time import time

from django.contrib.sessions.backends.base import SessionBase

# Session keys shared with the legacy selection views, so both UIs see the same selection.
SESSION_KEY = "photo_selection"
SESSION_TIMESTAMP_KEY = "photo_selection_ts"


@dataclass(frozen=True)
class PhotoSelection:
    photo_ids: list[int]
    updated_at: datetime | None


def get_selected_photo_ids(session: SessionBase) -> set[int]:
    """The selected photo ids; older sessions may hold string ids, which are converted and invalid ones skipped."""
    photo_ids = set()
    for photo_id in session.get(SESSION_KEY) or []:
        try:
            photo_ids.add(int(photo_id))
        except (ValueError, TypeError):
            continue
    return photo_ids


def save_selected_photo_ids(session: SessionBase, photo_ids: Iterable[int]) -> None:
    session[SESSION_KEY] = sorted(set(photo_ids))
    session[SESSION_TIMESTAMP_KEY] = int(time() * 1000)
    session.modified = True


def get_photo_selection(session: SessionBase) -> PhotoSelection:
    timestamp = session.get(SESSION_TIMESTAMP_KEY) or 0
    return PhotoSelection(
        photo_ids=sorted(get_selected_photo_ids(session)),
        updated_at=datetime.fromtimestamp(timestamp / 1000, tz=UTC) if timestamp else None,
    )


def change_photo_selection(
    session: SessionBase, add: Iterable[int] = (), remove: Iterable[int] = ()
) -> PhotoSelection:
    """Add and then remove photo ids, so an id in both lists ends up unselected."""
    photo_ids = (get_selected_photo_ids(session) | set(add)) - set(remove)
    save_selected_photo_ids(session, photo_ids)
    return get_photo_selection(session)
