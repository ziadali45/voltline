"""Flag operations: flagpoles and replacements."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_flags import FLAG_KINDS, REPLACEMENT_REASONS
from voltline.store import Record


def register_pole(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    location: str,
    height_m: int,
    current_flag: str,
) -> Record:
    """Register a flagpole."""
    require_choice(current_flag, FLAG_KINDS, "flag kind", code="bad_flag_kind")
    return create_child(
        conn,
        actor,
        "flagpole",
        "site",
        site_id,
        "site_id",
        location=require_text(location, "a pole names its location", code="blank_pole_location"),
        status="sound",
        height_m=height_m,
        current_flag=current_flag,
    )


def replace_flag(
    conn: sqlite3.Connection,
    pole_id: int,
    *,
    actor: str,
    reason: str,
    new_flag: str,
    replaced_on: date,
    cost_cents: int,
) -> Record:
    """Replace the flag on a pole."""
    require_choice(reason, REPLACEMENT_REASONS, "reason", code="bad_replacement_reason")
    require_choice(new_flag, FLAG_KINDS, "flag kind", code="bad_flag_kind")
    return create_child(
        conn,
        actor,
        "flag_replacement",
        "flagpole",
        pole_id,
        "flagpole_id",
        {"current_flag": new_flag, "status": "sound"},
        reason=reason,
        new_flag=new_flag,
        cost_cents=cost_cents,
        replaced_on=replaced_on.isoformat(),
    )


def flags_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Poles sound and replacements in a period."""
    return family_report(
        conn,
        start,
        end,
        "flagpole",
        "flag_replacement",
        child_group="reason",
        child_date="replaced_on",
        count_key="pole_count",
        good_status="sound",
        permille_key="sound_permille",
        child_count_key="replacement_count",
        child_sums=(("cost_cents", "cost_cents"),),
    )


def flags_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Flags trend against the previous equal period.

    The flags metrics for ``start``..``end`` beside the equal
    window before it, one delta per flags metric.
    """
    return period_trend(conn, start, end, flags_report)
