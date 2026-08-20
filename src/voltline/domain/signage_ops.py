"""Signage operations: signs, inspections and remediation.

An inspection below the brand score fails and opens remediation
in the same transaction; completing remediation returns the
sign to installed and stamps the inspection date.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, grouped_sum, load_in_status, refuse_when
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_signage import SIGN_KINDS
from voltline.store import Record, transaction

BRAND_MIN_SCORE = 80


def plan_sign(
    conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, location: str
) -> Record:
    """Plan a sign at a site."""
    refuse_when(
        kind not in SIGN_KINDS,
        f"unknown sign kind {kind!r}",
        code="bad_sign_kind",
        error=ValidationError,
    )
    sign_location = require_text(location, "a sign states its location", code="blank_sign_location")
    return create_child(
        conn,
        actor,
        "site_sign",
        "site",
        site_id,
        "site_id",
        status="planned",
        kind=kind,
        location=sign_location,
    )


def install_sign(
    conn: sqlite3.Connection, sign_id: int, *, actor: str, installed_on: date
) -> Record:
    """Mark a planned sign installed."""
    with transaction(conn):
        load_in_status(
            conn,
            "site_sign",
            sign_id,
            ("planned", "damaged"),
            f"cannot install site_sign {sign_id} while it is"
            " {status} (allowed:"
            " planned, damaged)",
            code="invalid_state",
        )
        return apply(
            conn,
            "site_sign",
            sign_id,
            actor,
            status="installed",
            installed_on=installed_on.isoformat(),
        )


def inspect_sign(
    conn: sqlite3.Connection,
    sign_id: int,
    *,
    actor: str,
    inspected_on: date,
    inspector: str,
    score: int,
    defects: str | None = None,
) -> Record:
    """Inspect a sign; failure opens remediation."""
    refuse_when(
        not (0 <= score <= 100),
        "score sits outside 0..100",
        code="bad_sign_score",
        error=ValidationError,
    )
    named_inspector = require_text(
        inspector, "an inspection names its inspector", code="blank_inspector"
    )
    with transaction(conn):
        load_in_status(
            conn,
            "site_sign",
            sign_id,
            ("installed", "damaged"),
            f"cannot inspect site_sign {sign_id} while it is"
            " {status} (allowed:"
            " installed, damaged)",
            code="invalid_state",
        )
        passed = score >= BRAND_MIN_SCORE
        inspection = insert(
            conn,
            "sign_inspection",
            actor,
            site_sign_id=sign_id,
            status="passed" if passed else "failed",
            inspected_on=inspected_on.isoformat(),
            inspector=named_inspector,
            score=score,
            defects=defects,
        )
        apply(
            conn,
            "site_sign",
            sign_id,
            actor,
            status="installed" if passed else "damaged",
            last_inspected_on=inspected_on.isoformat(),
        )
        if not passed:
            insert(
                conn,
                "sign_remediation",
                actor,
                sign_inspection_id=as_int(inspection, "id"),
                status="open",
                description=defects or "Restore brand standard",
                due_on=(inspected_on + timedelta(days=14)).isoformat(),
            )
        return inspection


def complete_remediation(
    conn: sqlite3.Connection, remediation_id: int, *, actor: str, done_on: date
) -> Record:
    """Complete remediation, returning the sign to installed."""
    with transaction(conn):
        remediation = load_in_status(
            conn,
            "sign_remediation",
            remediation_id,
            ("open",),
            f"cannot complete sign_remediation {remediation_id} while it is"
            " {status}"
            " (allowed: open)",
            code="invalid_state",
        )
        inspection = load(conn, "sign_inspection", as_int(remediation, "sign_inspection_id"))
        result = apply(
            conn,
            "sign_remediation",
            remediation_id,
            actor,
            status="done",
            done_on=done_on.isoformat(),
        )
        apply(conn, "site_sign", as_int(inspection, "site_sign_id"), actor, status="installed")
        return result


def signs_due_inspection(
    conn: sqlite3.Connection, today: date, *, within_days: int = 30, interval_days: int = 180
) -> Record:
    """Installed signs whose inspection interval has elapsed."""
    window = horizon_window(today, within_days)
    cutoff = horizon_after(today, within_days) - timedelta(days=interval_days)
    rows = conn.execute(
        "SELECT * FROM site_signs WHERE status = 'installed'"
        " AND (last_inspected_on IS NULL OR last_inspected_on <= ?)"
        " ORDER BY id",
        (cutoff.isoformat(),),
    ).fetchall()
    return {"sign_count": len(rows), **window, "signs": [dict(row) for row in rows]}


def signage_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspections, pass rate and remediation in a period."""
    signage_period = checked_period(start, end)
    inspections = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(score) AS score"
        " FROM sign_inspections WHERE inspected_on >= ?"
        " AND inspected_on <= ? GROUP BY status",
        (signage_period[0], signage_period[1]),
    ).fetchall()
    passed = grouped_sum(inspections, "status", "passed", "n")
    total = rows_total(inspections)
    return {
        "period": signage_period,
        "inspection_count": total,
        "passed_count": passed,
        "pass_permille": permille_of(passed, total),
        "mean_score": round_ratio(rows_sum(inspections, "score"), total) if total else 0,
    }
