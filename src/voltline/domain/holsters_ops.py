"""Holster operations: connector holsters and repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice
from voltline.domain.family import create_child, family_report, move_record, period_trend
from voltline.specs_holsters import HOLSTER_KINDS, REPAIR_KINDS
from voltline.store import Record


def register_holster(
    conn: sqlite3.Connection, *, actor: str, charge_point_id: int, kind: str, installed_on: date
) -> Record:
    """Register a connector holster."""
    require_choice(kind, HOLSTER_KINDS, "holster kind", code="bad_holster_kind")
    return create_child(
        conn,
        actor,
        "connector_holster",
        "charge_point",
        charge_point_id,
        "charge_point_id",
        kind=kind,
        status="sound",
        installed_on=installed_on.isoformat(),
    )


def report_broken(conn: sqlite3.Connection, holster_id: int, *, actor: str) -> Record:
    """Mark a holster broken."""
    return move_record(
        conn, "connector_holster", holster_id, actor, ("sound",), "broken", verb="report broken"
    )


def repair_holster(
    conn: sqlite3.Connection,
    holster_id: int,
    *,
    actor: str,
    kind: str,
    repaired_on: date,
    cost_cents: int,
) -> Record:
    """Repair a connector holster."""
    require_choice(kind, REPAIR_KINDS, "repair kind", code="bad_repair_kind")
    return create_child(
        conn,
        actor,
        "holster_repair",
        "connector_holster",
        holster_id,
        "connector_holster_id",
        {"status": "sound"},
        kind=kind,
        repaired_on=repaired_on.isoformat(),
        cost_cents=cost_cents,
    )


def holsters_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Holsters sound and repair cost in a period."""
    return family_report(
        conn,
        start,
        end,
        "connector_holster",
        "holster_repair",
        child_group="kind",
        child_date="repaired_on",
        count_key="holster_count",
        good_status="sound",
        permille_key="sound_permille",
        child_count_key="repair_count",
        child_sums=(("repair_cost_cents", "cost_cents"),),
    )


def holsters_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Holsters trend against the previous equal period.

    The holsters metrics for ``start``..``end`` beside the equal
    window before it, one delta per holsters metric.
    """
    return period_trend(conn, start, end, holsters_report)
