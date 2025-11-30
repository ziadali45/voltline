"""Archive operations: storage, retrieval, destruction."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def store_box(conn: sqlite3.Connection, *, actor: str,
              box_code: str, contents: str, location: str,
              stored_on: date, destroy_after: date) -> Record:
    """Store an archive box offsite."""
    if destroy_after <= stored_on:
        raise ValidationError("destruction must follow storage",
                              code="bad_archive_window")
    named_box = require_text(box_code, "a box needs its code",
                             code="blank_box_code")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM archive_boxes WHERE box_code = ?",
            (named_box,)).fetchone()
        if clash is not None:
            raise StateError("box code already used",
                             code="box_code_taken")
        return insert(conn, "archive_box", actor,
                      box_code=named_box,
                      contents=require_text(
                          contents, "a box lists its contents",
                          code="blank_box_contents"),
                      location=require_text(
                          location, "a box names its location",
                          code="blank_box_location"),
                      status="stored",
                      stored_on=stored_on.isoformat(),
                      destroy_after=destroy_after.isoformat())


def retrieve_box(conn: sqlite3.Connection, box_id: int, *,
                 actor: str, requester: str,
                 requested_on: date) -> Record:
    """Retrieve a stored box for a requester."""
    with transaction(conn):
        box = load(conn, "archive_box", box_id)
        require_status(box, "archive_box", ("stored",), "retrieve")
        retrieval = insert(conn, "box_retrieval", actor,
                           archive_box_id=box_id,
                           requester=require_text(
                               requester,
                               "a retrieval names its requester",
                               code="blank_requester"),
                           status="delivered",
                           requested_on=requested_on.isoformat())
        apply(conn, "archive_box", box_id, actor,
              status="retrieved")
        return retrieval


def return_box(conn: sqlite3.Connection, retrieval_id: int, *,
               actor: str, returned_on: date) -> Record:
    """Return a retrieved box to storage."""
    with transaction(conn):
        retrieval = load(conn, "box_retrieval", retrieval_id)
        require_status(retrieval, "box_retrieval",
                       ("delivered",), "return")
        apply(conn, "archive_box",
              int(str(retrieval["archive_box_id"])), actor,
              status="stored")
        return apply(conn, "box_retrieval", retrieval_id, actor,
                     status="returned",
                     returned_on=returned_on.isoformat())


def destroy_due(conn: sqlite3.Connection, today: date, *,
                actor: str) -> Record:
    """Destroy stored boxes past their retention date."""
    with transaction(conn):
        due = conn.execute(
            "SELECT id FROM archive_boxes WHERE status = 'stored'"
            " AND destroy_after < ?",
            (today.isoformat(),)).fetchall()
        ids = [int(row["id"]) for row in due]
        if ids:
            apply_many(conn, "archive_box", ids, actor,
                       status="destroyed")
        return {"today": today.isoformat(),
                "destroyed": len(ids)}


def archive_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Boxes stored and retrievals in a period."""
    archive_period = checked_period(start, end)
    boxes = conn.execute(
        "SELECT status, COUNT(*) AS n FROM archive_boxes"
        " WHERE stored_on >= ? AND stored_on <= ? GROUP BY status",
        (archive_period[0], archive_period[1])).fetchall()
    retrievals = conn.execute(
        "SELECT status, COUNT(*) AS n FROM box_retrievals"
        " WHERE requested_on >= ? AND requested_on <= ?"
        " GROUP BY status",
        (archive_period[0], archive_period[1])).fetchall()
    total = sum(int(row["n"]) for row in retrievals)
    return {"period": archive_period,
            "box_count": sum(int(row["n"]) for row in boxes),
            "retrieval_count": total,
            "returned_permille": permille_of(
                sum(int(row["n"]) for row in retrievals
                    if row["status"] == "returned"), total)}
