"""Cable operations: charging cables and inspections."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import load, require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_cables import CONNECTOR_KINDS, INSPECTION_RESULTS
from voltline.store import Record

INSPECTION_INTERVAL_DAYS = 182
REPLACEMENT_COSTS = {"ccs": 85_000, "chademo": 72_000, "type2": 34_000, "type1": 28_000}


def register_cable(
    conn: sqlite3.Connection,
    *,
    actor: str,
    charge_point_id: int,
    connector: str,
    length_m: int,
    installed_on: date,
    next_inspection_on: date,
) -> Record:
    """Register a tethered charging cable."""
    require_choice(connector, CONNECTOR_KINDS, "connector", code="bad_connector")
    return create_child(
        conn,
        actor,
        "charging_cable",
        "charge_point",
        charge_point_id,
        "charge_point_id",
        connector=connector,
        status="in_service",
        length_m=length_m,
        installed_on=installed_on.isoformat(),
        next_inspection_on=next_inspection_on.isoformat(),
    )


def inspect_cable(
    conn: sqlite3.Connection,
    cable_id: int,
    *,
    actor: str,
    result: str,
    inspector: str,
    inspected_on: date,
) -> Record:
    """Inspect a cable; failures are costed for replacement."""
    require_choice(result, INSPECTION_RESULTS, "result", code="bad_inspection_result")
    cable = load(conn, "charging_cable", cable_id)
    return create_child(
        conn,
        actor,
        "cable_inspection",
        "charging_cable",
        cable_id,
        "charging_cable_id",
        {
            "status": "damaged" if result == "fail" else "in_service",
            "next_inspection_on": (
                inspected_on + timedelta(days=INSPECTION_INTERVAL_DAYS)
            ).isoformat(),
        },
        result=result,
        inspected_on=inspected_on.isoformat(),
        inspector=require_text(
            inspector, "an inspection names its inspector", code="blank_inspector"
        ),
        replacement_cost_cents=(
            REPLACEMENT_COSTS[str(cable["connector"])] if result == "fail" else 0
        ),
    )


def cables_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cables in service and inspections in a period."""
    return family_report(
        conn,
        start,
        end,
        "charging_cable",
        "cable_inspection",
        child_group="result",
        child_date="inspected_on",
        count_key="cable_count",
        good_status="in_service",
        permille_key="in_service_permille",
        child_count_key="inspection_count",
        child_sums=(("replacement_cost_cents", "replacement_cost_cents"),),
    )


def cables_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cables trend against the previous equal period.

    The cables metrics for ``start``..``end`` beside the equal
    window before it, one delta per cables metric.
    """
    return period_trend(conn, start, end, cables_report)
