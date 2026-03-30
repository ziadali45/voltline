"""Shower operations: staff rooms and cleaning."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_showers import CLEAN_RESULTS, ROOM_KINDS
from voltline.store import Record, transaction


def register_room(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, label: str, kind: str,
                  capacity: int) -> Record:
    """Register a staff facility room."""
    if kind not in ROOM_KINDS:
        raise ValidationError(f"unknown room kind {kind!r}",
                              code="bad_room_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "staff_room", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a room carries a label",
                          code="blank_room_label"),
                      kind=kind, status="open",
                      capacity=capacity)


def clean_room(conn: sqlite3.Connection, room_id: int, *,
               actor: str, result: str, cleaner: str,
               cleaned_on: date) -> Record:
    """Clean a room; faults close it."""
    if result not in CLEAN_RESULTS:
        raise ValidationError(f"unknown clean result {result!r}",
                              code="bad_clean_result")
    with transaction(conn):
        load(conn, "staff_room", room_id)
        clean = insert(conn, "room_clean", actor,
                       staff_room_id=room_id, result=result,
                       cleaner=require_text(
                           cleaner, "a clean names its cleaner",
                           code="blank_cleaner"),
                       cleaned_on=cleaned_on.isoformat())
        apply(conn, "staff_room", room_id, actor,
              status="fault" if result == "fault_found"
              else "open")
        return clean


def showers_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Rooms open and cleans in a period."""
    showers_period = checked_period(start, end)
    rooms = conn.execute(
        "SELECT status, COUNT(*) AS n FROM staff_rooms"
        " GROUP BY status").fetchall()
    cleans = conn.execute(
        "SELECT result, COUNT(*) AS n FROM room_cleans"
        " WHERE cleaned_on >= ? AND cleaned_on <= ?"
        " GROUP BY result",
        (showers_period[0], showers_period[1])).fetchall()
    total = sum(int(row["n"]) for row in rooms)
    return {"period": showers_period, "room_count": total,
            "open_permille": permille_of(
                sum(int(row["n"]) for row in rooms
                    if row["status"] == "open"), total),
            "clean_count": sum(int(row["n"]) for row in cleans)}
