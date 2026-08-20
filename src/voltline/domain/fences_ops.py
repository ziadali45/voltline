"""Fence operations: sections, breaches, repairs."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, move_record, period_trend
from voltline.specs_fences import FENCE_KINDS, REPAIR_KINDS
from voltline.store import Record


def register_section(
    conn: sqlite3.Connection, *, actor: str, site_id: int, location: str, kind: str, length_m: int
) -> Record:
    """Register a fence section."""
    require_choice(kind, FENCE_KINDS, "fence kind", code="bad_fence_kind")
    return create_child(
        conn,
        actor,
        "fence_section",
        "site",
        site_id,
        "site_id",
        location=require_text(
            location, "a section names its location", code="blank_fence_location"
        ),
        kind=kind,
        status="sound",
        length_m=length_m,
    )


def report_breach(conn: sqlite3.Connection, section_id: int, *, actor: str) -> Record:
    """Mark a fence section breached."""
    return move_record(
        conn,
        "fence_section",
        section_id,
        actor,
        ("sound", "overgrown"),
        "breached",
        verb="report a breach on",
    )


def repair_section(
    conn: sqlite3.Connection,
    section_id: int,
    *,
    actor: str,
    kind: str,
    repaired_on: date,
    cost_cents: int,
) -> Record:
    """Repair a fence section."""
    require_choice(kind, REPAIR_KINDS, "repair kind", code="bad_repair_kind")
    return create_child(
        conn,
        actor,
        "fence_repair",
        "fence_section",
        section_id,
        "fence_section_id",
        {"status": "sound", "last_inspected_on": repaired_on.isoformat()},
        kind=kind,
        repaired_on=repaired_on.isoformat(),
        cost_cents=cost_cents,
    )


def fences_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sections sound, length and repair cost in a period."""
    return family_report(
        conn,
        start,
        end,
        "fence_section",
        "fence_repair",
        child_group="kind",
        child_date="repaired_on",
        count_key="section_count",
        good_status="sound",
        permille_key="sound_permille",
        child_sums=(("repair_cost_cents", "cost_cents"),),
        parent_sums=(("length_m", "length_m"),),
    )


def fences_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fences trend against the previous equal period.

    The fences metrics for ``start``..``end`` beside the equal
    window before it, one delta per fences metric.
    """
    return period_trend(conn, start, end, fences_report)
