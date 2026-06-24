"""Archive operations: storage, retrieval, destruction."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    checked_period,
    insert,
    permille_of,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    load_in_status,
    period_trend,
    refuse_invalid,
    require_unique,
)
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def store_box(conn: sqlite3.Connection, *, actor: str, box_code: str, contents: str,
              location: str, stored_on: date, destroy_after: date) -> Record:
    """Store an archive box offsite."""
    refuse_invalid(destroy_after <= stored_on, "destruction must follow storage",
                code="bad_archive_window")
    named_box = require_text(box_code, "a box needs its code", code="blank_box_code")
    with transaction(conn):
        require_unique(conn, "archive_box", "box code already used", code="box_code_taken",
                       box_code=named_box)
        return insert(conn, "archive_box", actor, box_code=named_box,
                      contents=require_text(contents, "a box lists its contents",
                                            code="blank_box_contents"),
                      location=require_text(location, "a box names its location",
                                            code="blank_box_location"),
                      status="stored", stored_on=stored_on.isoformat(),
                      destroy_after=destroy_after.isoformat())


def retrieve_box(conn: sqlite3.Connection, box_id: int, *, actor: str, requester: str,
                 requested_on: date) -> Record:
    """Retrieve a stored box for a requester."""
    with transaction(conn):
        load_in_status(conn, "archive_box", box_id, ("stored",),
                       f"cannot retrieve archive_box {box_id} while it is"
                       " {status} (allowed: stored)", code="invalid_state")
        return create_child(conn, actor, "box_retrieval", "archive_box", box_id,
                            "archive_box_id", {"status": "retrieved"},
                            requester=require_text(requester, "a retrieval names its requester",
                                                   code="blank_requester"),
                            status="delivered", requested_on=requested_on.isoformat())


def return_box(conn: sqlite3.Connection, retrieval_id: int, *, actor: str,
               returned_on: date) -> Record:
    """Return a retrieved box to storage."""
    with transaction(conn):
        retrieval = load_in_status(conn, "box_retrieval", retrieval_id, ("delivered",),
                                   f"cannot return box_retrieval {retrieval_id} while it is"
                                   " {status} (allowed: delivered)", code="invalid_state")
        apply(conn, "archive_box", int(str(retrieval["archive_box_id"])), actor, status="stored")
        return apply(conn, "box_retrieval", retrieval_id, actor, status="returned",
                     returned_on=returned_on.isoformat())


def destroy_due(conn: sqlite3.Connection, today: date, *, actor: str) -> Record:
    """Destroy stored boxes past their retention date."""
    with transaction(conn):
        due = conn.execute("SELECT id FROM archive_boxes WHERE status = 'stored'"
                           " AND destroy_after < ?", (today.isoformat(),)).fetchall()
        ids = [int(row["id"]) for row in due]
        if ids:
            apply_many(conn, "archive_box", ids, actor, status="destroyed")
        return {"today": today.isoformat(), "destroyed": len(ids)}


def archive_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Boxes stored and retrievals in a period."""
    period = checked_period(start, end)
    boxes = grouped_rows(conn, "archive_box", "status", date_field="stored_on", period=period)
    retrievals = grouped_rows(conn, "box_retrieval", "status", date_field="requested_on",
                              period=period)
    total = rows_total(retrievals)
    return {"period": period, "box_count": rows_total(boxes), "retrieval_count": total,
            "returned_permille": permille_of(rows_share(retrievals, "status", "returned"), total)}


def archive_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Archive trend against the previous equal period.

    The archive metrics for ``start``..``end`` beside the equal
    window before it, one delta per archive metric.
    """
    return period_trend(conn, start, end, archive_report)
