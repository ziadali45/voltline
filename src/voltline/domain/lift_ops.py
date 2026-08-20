"""Lift operations: lifts and examinations."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report
from voltline.specs_lift import EXAM_RESULTS
from voltline.store import Record

EXAM_INTERVAL_DAYS = 182


def register_lift(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    label: str,
    capacity_persons: int,
    next_exam_on: date,
) -> Record:
    """Register a passenger lift."""
    return create_child(
        conn,
        actor,
        "passenger_lift",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "a lift carries a label", code="blank_lift_label"),
        status="in_service",
        capacity_persons=capacity_persons,
        next_exam_on=next_exam_on.isoformat(),
    )


def examine_lift(
    conn: sqlite3.Connection,
    lift_id: int,
    *,
    actor: str,
    result: str,
    examiner: str,
    examined_on: date,
) -> Record:
    """Examine a lift; failures leave service."""
    require_choice(result, EXAM_RESULTS, "exam result", code="bad_exam_result")
    return create_child(
        conn,
        actor,
        "lift_exam",
        "passenger_lift",
        lift_id,
        "passenger_lift_id",
        {
            "status": "out_of_service" if result == "fail" else "in_service",
            "next_exam_on": (examined_on + timedelta(days=EXAM_INTERVAL_DAYS)).isoformat(),
        },
        result=result,
        examined_on=examined_on.isoformat(),
        examiner=require_text(examiner, "an exam names its examiner", code="blank_examiner"),
    )


def lift_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Lifts in service and exams in a period."""
    return family_report(
        conn,
        start,
        end,
        "passenger_lift",
        "lift_exam",
        child_group="result",
        child_date="examined_on",
        count_key="lift_count",
        good_status="in_service",
        permille_key="in_service_permille",
        child_count_key="exam_count",
        child_share=("fail_count", "fail"),
    )
