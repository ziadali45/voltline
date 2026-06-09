"""Shower operations: staff rooms and cleaning."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report
from voltline.specs_showers import CLEAN_RESULTS, ROOM_KINDS
from voltline.store import Record


def register_room(conn: sqlite3.Connection, *, actor: str, site_id: int, label: str,
                  kind: str, capacity: int) -> Record:
    """Register a staff facility room."""
    require_choice(kind, ROOM_KINDS, "room kind", code="bad_room_kind")
    return create_child(conn, actor, "staff_room", "site", site_id, "site_id",
                        label=require_text(label, "a room carries a label",
                                           code="blank_room_label"),
                        kind=kind, status="open", capacity=capacity)


def clean_room(conn: sqlite3.Connection, room_id: int, *, actor: str, result: str,
               cleaner: str, cleaned_on: date) -> Record:
    """Clean a room; faults close it."""
    require_choice(result, CLEAN_RESULTS, "clean result", code="bad_clean_result")
    return create_child(conn, actor, "room_clean", "staff_room", room_id, "staff_room_id",
                        {"status": "fault" if result == "fault_found" else "open"},
                        result=result, cleaned_on=cleaned_on.isoformat(),
                        cleaner=require_text(cleaner, "a clean names its cleaner",
                                             code="blank_cleaner"))


def showers_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Rooms open and cleans in a period."""
    return family_report(conn, start, end, "staff_room", "room_clean",
                         child_group="result", child_date="cleaned_on", count_key="room_count",
                         good_status="open", permille_key="open_permille",
                         child_count_key="clean_count")
