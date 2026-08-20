"""Canopy operations: canopies and inspections."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_canopy import CANOPY_KINDS, INSPECTION_RESULTS
from voltline.store import Record

INSPECTION_INTERVAL_DAYS = 365
_INSPECTION_STATUS = {"sound": "sound", "minor": "defects", "major": "closed"}


def register_canopy(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    label: str,
    kind: str,
    bays_covered: int,
    next_inspection_on: date,
) -> Record:
    """Register a charging canopy."""
    require_choice(kind, CANOPY_KINDS, "canopy kind", code="bad_canopy_kind")
    return create_child(
        conn,
        actor,
        "charging_canopy",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "a canopy carries a label", code="blank_canopy_label"),
        kind=kind,
        status="sound",
        bays_covered=bays_covered,
        next_inspection_on=next_inspection_on.isoformat(),
    )


def inspect_canopy(
    conn: sqlite3.Connection,
    canopy_id: int,
    *,
    actor: str,
    result: str,
    inspector: str,
    inspected_on: date,
) -> Record:
    """Inspect a canopy; major defects close it."""
    require_choice(result, INSPECTION_RESULTS, "result", code="bad_inspection_result")
    return create_child(
        conn,
        actor,
        "canopy_inspection",
        "charging_canopy",
        canopy_id,
        "charging_canopy_id",
        {
            "status": _INSPECTION_STATUS[result],
            "next_inspection_on": (
                inspected_on + timedelta(days=INSPECTION_INTERVAL_DAYS)
            ).isoformat(),
        },
        result=result,
        inspected_on=inspected_on.isoformat(),
        inspector=require_text(
            inspector, "an inspection names its inspector", code="blank_inspector"
        ),
    )


def canopy_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Canopies sound, bays covered, inspections in a period."""
    return family_report(
        conn,
        start,
        end,
        "charging_canopy",
        "canopy_inspection",
        child_group="result",
        child_date="inspected_on",
        count_key="canopy_count",
        good_status="sound",
        permille_key="sound_permille",
        child_count_key="inspection_count",
        parent_sums=(("bays_covered", "bays_covered"),),
    )


def canopy_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Canopy trend against the previous equal period.

    The canopy metrics for ``start``..``end`` beside the equal
    window before it, one delta per canopy metric.
    """
    return period_trend(conn, start, end, canopy_report)
