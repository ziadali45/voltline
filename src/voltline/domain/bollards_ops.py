"""Bollard operations: bollards and vehicle strikes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_bollards import BOLLARD_KINDS, STRIKE_SEVERITIES
from voltline.store import Record

STRIKE_COSTS = {"scuff": 2_500, "bent": 18_000, "destroyed": 45_000}


def register_bollard(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    kind: str,
    installed_on: date,
) -> Record:
    """Register a protective bollard."""
    require_choice(kind, BOLLARD_KINDS, "bollard kind", code="bad_bollard_kind")
    return create_child(
        conn,
        actor,
        "bollard",
        "site",
        site_id,
        "site_id",
        location=require_text(
            location, "a bollard names its location", code="blank_bollard_location"
        ),
        kind=kind,
        status="sound",
        installed_on=installed_on.isoformat(),
    )


def record_strike(
    conn: sqlite3.Connection, bollard_id: int, *, actor: str, severity: str, struck_on: date
) -> Record:
    """Record a vehicle strike on a bollard."""
    require_choice(severity, STRIKE_SEVERITIES, "severity", code="bad_severity")
    return create_child(
        conn,
        actor,
        "bollard_strike",
        "bollard",
        bollard_id,
        "bollard_id",
        {"status": "damaged"} if severity != "scuff" else None,
        severity=severity,
        struck_on=struck_on.isoformat(),
        repair_cost_cents=STRIKE_COSTS[severity],
    )


def bollards_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Bollards sound, strikes and cost in a period."""
    return family_report(
        conn,
        start,
        end,
        "bollard",
        "bollard_strike",
        child_group="severity",
        child_date="struck_on",
        count_key="bollard_count",
        good_status="sound",
        permille_key="sound_permille",
        child_count_key="strike_count",
        child_sums=(("repair_cost_cents", "repair_cost_cents"),),
    )


def bollards_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Bollards trend against the previous equal period.

    The bollards metrics for ``start``..``end`` beside the equal
    window before it, one delta per bollards metric.
    """
    return period_trend(conn, start, end, bollards_report)
