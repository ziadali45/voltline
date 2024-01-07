"""Healthcheck: database integrity, schema, foreign keys, stuck state.

The verdict is ``ok`` only when every check passes. Degraded checks
(stale active sessions, offline charge points, overdue invoices) are
reported as warnings with counts, and the CLI maps a non-ok verdict to
exit 1 — a partial answer, never dressed up as success.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from voltline.observability import observability_status
from voltline.queries import counts_by_entity
from voltline.schema import SCHEMA_VERSION
from voltline.store import Record, schema_version
from voltline.timeutil import format_ts, resolve_moment

STALE_SESSION_HOURS = 24


def healthcheck(conn: sqlite3.Connection, moment: datetime | None = None) -> Record:
    now = resolve_moment(moment)
    integrity_row = conn.execute("PRAGMA integrity_check").fetchone()
    integrity = str(integrity_row[0]) if integrity_row else "unknown"
    fk_violations = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    version = schema_version(conn)
    stale_before = format_ts(now - timedelta(hours=STALE_SESSION_HOURS))
    row = conn.execute(
        "SELECT"
        " (SELECT COUNT(*) FROM sessions WHERE status = 'active'"
        "   AND started_at < ?) AS stale_sessions,"
        " (SELECT COUNT(*) FROM charge_points WHERE status = 'offline') AS offline,"
        " (SELECT COUNT(*) FROM charge_points WHERE status = 'faulted') AS faulted,"
        " (SELECT COUNT(*) FROM faults WHERE severity = 'critical'"
        "   AND status IN ('open', 'acknowledged', 'in_progress')) AS critical_faults,"
        " (SELECT COUNT(*) FROM invoices WHERE status = 'overdue') AS overdue",
        (stale_before,),
    ).fetchone()
    counts = {
        "stale_active_sessions": int(row["stale_sessions"]),
        "offline_charge_points": int(row["offline"]),
        "faulted_charge_points": int(row["faulted"]),
        "open_critical_faults": int(row["critical_faults"]),
        "overdue_invoices": int(row["overdue"]),
    }
    checks: dict[str, object] = {
        "integrity": integrity,
        "foreign_key_violations": fk_violations,
        "schema_version": version,
        "expected_schema_version": SCHEMA_VERSION,
        **counts,
    }
    warnings = [
        name
        for name in (
            "stale_active_sessions",
            "faulted_charge_points",
            "open_critical_faults",
            "overdue_invoices",
        )
        if counts[name] > 0
    ]
    ok = integrity == "ok" and fk_violations == 0 and version == SCHEMA_VERSION
    return {
        "status": "ok" if ok and not warnings else ("degraded" if ok else "failed"),
        "ok": ok and not warnings,
        "checked_at": format_ts(now),
        "checks": checks,
        "warnings": warnings,
        "entities": counts_by_entity(conn),
        "observability": observability_status(),
    }
