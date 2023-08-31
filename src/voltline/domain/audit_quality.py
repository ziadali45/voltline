"""Audit quality: retention planning, index coverage, duplicate candidates."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, count_by, validate_limit
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs import ENTITIES
from voltline.store import Record


def audit_retention_plan(conn: sqlite3.Connection, today: date,
                         retain_days: int = 365) -> Record:
    """What archiving audit rows older than the retention window means.

    Read-only: counts rows inside the window, rows past it and rows
    past twice it, with the payload bytes an archive would carry.
    Payloads are measured by length only, never selected or shown.
    """
    if retain_days not in range(30, 3651):
        raise ValidationError(
            "retain days must be 30 to 3650", code="bad_retain_days")
    cutoff = (today - timedelta(days=retain_days)).isoformat()
    deep_cutoff = (today - timedelta(days=retain_days * 2)).isoformat()
    summary = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(recorded_at < ?), 0) AS expired,"
        " COALESCE(SUM(recorded_at < ?), 0) AS deep_expired,"
        " MIN(recorded_at) AS oldest, MAX(recorded_at) AS newest,"
        " COALESCE(SUM(CASE WHEN recorded_at < ? THEN"
        "   LENGTH(COALESCE(before_json, ''))"
        "   + LENGTH(COALESCE(after_json, '')) ELSE 0 END), 0)"
        "   AS archive_payload_bytes"
        " FROM audit_log", (cutoff, deep_cutoff, cutoff)).fetchone()
    expired_rows = conn.execute(
        "SELECT entity, action FROM audit_log WHERE recorded_at < ?",
        (cutoff,)).fetchall()
    total = int(summary["total"])
    expired = int(summary["expired"])
    return {
        "as_of": today.isoformat(), "retain_days": retain_days,
        "cutoff": cutoff, "deep_cutoff": deep_cutoff,
        "total_rows": total, "retained_rows": total - expired,
        "archive_rows": expired,
        "deep_archive_rows": int(summary["deep_expired"]),
        "archive_share_permille": round_ratio(expired * 1000, total) if total else 0,
        "archive_payload_bytes": int(summary["archive_payload_bytes"]),
        "oldest_recorded_at": summary["oldest"],
        "newest_recorded_at": summary["newest"],
        "archive_by_entity": count_by(
            row["entity"] for row in expired_rows),
        "archive_by_action": count_by(
            row["action"] for row in expired_rows),
        "verdict": "archive_due" if expired else "within_retention",
        "basis": "recorded_at before cutoff; payload lengths only",
    }
