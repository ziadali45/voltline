"""Audit trail read models: who changed what, and trail soundness.

These read the audit log only; before/after payloads are never
selected, so hidden fields cannot leak through an activity report.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, validate_limit
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def _audit_window(period_start: date,
                  period_end: date) -> tuple[tuple[str, str], list[str]]:
    return period_bounds(period_start, period_end), period_pair(
        period_start, period_end)


def _actions_by(rows: list[sqlite3.Row], key: str) -> dict[str, dict[str, int]]:
    grouped: dict[str, dict[str, int]] = {}
    for action_row in rows:
        grouped.setdefault(str(action_row[key]), {})[
            str(action_row["action"])] = int(action_row["n"])
    return grouped


def actor_activity(conn: sqlite3.Connection, period_start: date,
                   period_end: date, limit: int = 20) -> Record:
    """Mutations per actor in a period, busiest first.

    Counts only: payloads are not selected. Distinct entities,
    actions and records show breadth, not just volume.
    """
    validate_limit(limit, maximum=100)
    actor_bounds, actor_period = _audit_window(period_start, period_end)
    rows = conn.execute(
        "SELECT actor, COUNT(*) AS mutations,"
        " COUNT(DISTINCT entity) AS entities,"
        " COUNT(DISTINCT action) AS actions,"
        " COUNT(DISTINCT entity_id) AS records,"
        " MIN(recorded_at) AS first_at, MAX(recorded_at) AS last_at"
        " FROM audit_log WHERE recorded_at >= ? AND recorded_at < ?"
        " GROUP BY actor ORDER BY mutations DESC, actor", actor_bounds).fetchall()
    action_rows = conn.execute(
        "SELECT actor, action, COUNT(*) AS n FROM audit_log"
        " WHERE recorded_at >= ? AND recorded_at < ?"
        " GROUP BY actor, action ORDER BY actor, action", actor_bounds).fetchall()
    actions_by_actor = _actions_by(action_rows, "actor")
    actors = [{
        "actor": row["actor"], "mutations": int(row["mutations"]),
        "entities": int(row["entities"]), "actions": int(row["actions"]),
        "records": int(row["records"]), "first_at": row["first_at"],
        "last_at": row["last_at"], "by_action": actions_by_actor.get(str(row["actor"]), {}),
    } for row in rows]
    return {
        "period": actor_period,
        "total_mutations": sum(as_int(entry, "mutations") for entry in actors),
        "distinct_actors": len(actors), "actors": actors[:limit],
        "limit": limit, "truncated": len(actors) > limit,
    }
