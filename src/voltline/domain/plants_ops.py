"""Plant operations: indoor plants and visits."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report
from voltline.specs_plants import PLANT_KINDS, VISIT_RESULTS
from voltline.store import Record

REPLACEMENT_CHARGE_CENTS = 4_500


def register_plant(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    kind: str,
    installed_on: date,
) -> Record:
    """Register an indoor plant."""
    require_choice(kind, PLANT_KINDS, "plant kind", code="bad_plant_kind")
    return create_child(
        conn,
        actor,
        "indoor_plant",
        "site",
        site_id,
        "site_id",
        location=require_text(location, "a plant names its location", code="blank_plant_location"),
        kind=kind,
        status="healthy",
        installed_on=installed_on.isoformat(),
    )


def visit_plant(
    conn: sqlite3.Connection, plant_id: int, *, actor: str, result: str, visited_on: date
) -> Record:
    """Maintain a plant; replacements are charged."""
    require_choice(result, VISIT_RESULTS, "visit result", code="bad_visit_result")
    return create_child(
        conn,
        actor,
        "plant_visit",
        "indoor_plant",
        plant_id,
        "indoor_plant_id",
        {"status": "healthy"},
        result=result,
        visited_on=visited_on.isoformat(),
        charge_cents=REPLACEMENT_CHARGE_CENTS if result == "replaced" else 0,
    )


def plants_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Plants healthy, visits and charges in a period."""
    return family_report(
        conn,
        start,
        end,
        "indoor_plant",
        "plant_visit",
        child_group="result",
        child_date="visited_on",
        count_key="plant_count",
        good_status="healthy",
        permille_key="healthy_permille",
        child_count_key="visit_count",
        child_sums=(("charge_cents", "charge_cents"),),
    )
