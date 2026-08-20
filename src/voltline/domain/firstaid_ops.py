"""First aid operations: devices, checks, expiry."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_firstaid import CHECK_RESULTS, DEVICE_KINDS
from voltline.store import Record


def register_device(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    kind: str,
    location: str,
    pads_expire_on: date | None,
) -> Record:
    """Register a first aid device."""
    require_choice(kind, DEVICE_KINDS, "device kind", code="bad_device_kind")
    return create_child(
        conn,
        actor,
        "firstaid_device",
        "site",
        site_id,
        "site_id",
        kind=kind,
        status="ready",
        location=require_text(
            location, "a device names its location", code="blank_device_location"
        ),
        pads_expire_on=pads_expire_on.isoformat() if pads_expire_on else None,
    )


def check_device(
    conn: sqlite3.Connection,
    device_id: int,
    *,
    actor: str,
    result: str,
    checker: str,
    checked_on: date,
) -> Record:
    """Check a device and update its readiness."""
    require_choice(result, CHECK_RESULTS, "check result", code="bad_check_result")
    return create_child(
        conn,
        actor,
        "firstaid_check",
        "firstaid_device",
        device_id,
        "firstaid_device_id",
        {
            "status": "ready" if result != "fault" else "needs_attention",
            "last_checked_on": checked_on.isoformat(),
        },
        result=result,
        checked_on=checked_on.isoformat(),
        checker=require_text(checker, "a check names its checker", code="blank_checker"),
    )


def firstaid_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Devices ready and checks in a period."""
    return family_report(
        conn,
        start,
        end,
        "firstaid_device",
        "firstaid_check",
        child_group="result",
        child_date="checked_on",
        count_key="device_count",
        good_status="ready",
        permille_key="ready_permille",
        child_count_key="check_count",
    )


def firstaid_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firstaid trend against the previous equal period.

    The firstaid metrics for ``start``..``end`` beside the equal
    window before it, one delta per firstaid metric.
    """
    return period_trend(conn, start, end, firstaid_report)
