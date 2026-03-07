"""Lift operations: lifts and examinations."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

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
from voltline.specs_lift import EXAM_RESULTS
from voltline.store import Record, transaction

EXAM_INTERVAL_DAYS = 182


def register_lift(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, label: str,
                  capacity_persons: int,
                  next_exam_on: date) -> Record:
    """Register a passenger lift."""
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "passenger_lift", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a lift carries a label",
                          code="blank_lift_label"),
                      status="in_service",
                      capacity_persons=capacity_persons,
                      next_exam_on=next_exam_on.isoformat())


def examine_lift(conn: sqlite3.Connection, lift_id: int, *,
                 actor: str, result: str, examiner: str,
                 examined_on: date) -> Record:
    """Examine a lift; failures leave service."""
    if result not in EXAM_RESULTS:
        raise ValidationError(f"unknown exam result {result!r}",
                              code="bad_exam_result")
    with transaction(conn):
        load(conn, "passenger_lift", lift_id)
        exam = insert(conn, "lift_exam", actor,
                      passenger_lift_id=lift_id, result=result,
                      examiner=require_text(
                          examiner, "an exam names its examiner",
                          code="blank_examiner"),
                      examined_on=examined_on.isoformat())
        apply(conn, "passenger_lift", lift_id, actor,
              status="out_of_service" if result == "fail"
              else "in_service",
              next_exam_on=(examined_on + timedelta(
                  days=EXAM_INTERVAL_DAYS)).isoformat())
        return exam


def lift_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Lifts in service and exams in a period."""
    lift_period = checked_period(start, end)
    lifts = conn.execute(
        "SELECT status, COUNT(*) AS n FROM passenger_lifts"
        " GROUP BY status").fetchall()
    exams = conn.execute(
        "SELECT result, COUNT(*) AS n FROM lift_exams"
        " WHERE examined_on >= ? AND examined_on <= ?"
        " GROUP BY result",
        (lift_period[0], lift_period[1])).fetchall()
    total = sum(int(row["n"]) for row in lifts)
    return {"period": lift_period, "lift_count": total,
            "in_service_permille": permille_of(
                sum(int(row["n"]) for row in lifts
                    if row["status"] == "in_service"), total),
            "exam_count": sum(int(row["n"]) for row in exams),
            "fail_count": sum(int(row["n"]) for row in exams
                              if row["result"] == "fail")}
