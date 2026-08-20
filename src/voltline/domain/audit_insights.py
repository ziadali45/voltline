"""Audit trail read models: who changed what, and trail soundness.

These read the audit log only; before/after payloads are never
selected, so hidden fields cannot leak through an activity report.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, validate_limit
from voltline.store import Record
from voltline.timeutil import period_bounds


def _audit_window(period_start: date, period_end: date) -> tuple[tuple[str, str], list[str]]:
    return period_bounds(period_start, period_end), period_pair(period_start, period_end)


def _actions_by(rows: list[sqlite3.Row], key: str) -> dict[str, dict[str, int]]:
    grouped: dict[str, dict[str, int]] = {}
    for action_row in rows:
        grouped.setdefault(str(action_row[key]), {})[str(action_row["action"])] = int(
            action_row["n"]
        )
    return grouped


def actor_activity(
    conn: sqlite3.Connection, period_start: date, period_end: date, limit: int = 20
) -> Record:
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
        " GROUP BY actor ORDER BY mutations DESC, actor",
        actor_bounds,
    ).fetchall()
    action_rows = conn.execute(
        "SELECT actor, action, COUNT(*) AS n FROM audit_log"
        " WHERE recorded_at >= ? AND recorded_at < ?"
        " GROUP BY actor, action ORDER BY actor, action",
        actor_bounds,
    ).fetchall()
    actions_by_actor = _actions_by(action_rows, "actor")
    actors = [
        {
            "actor": row["actor"],
            "mutations": int(row["mutations"]),
            "entities": int(row["entities"]),
            "actions": int(row["actions"]),
            "records": int(row["records"]),
            "first_at": row["first_at"],
            "last_at": row["last_at"],
            "by_action": actions_by_actor.get(str(row["actor"]), {}),
        }
        for row in rows
    ]
    return {
        "period": actor_period,
        "total_mutations": sum(as_int(entry, "mutations") for entry in actors),
        "distinct_actors": len(actors),
        "actors": actors[:limit],
        "limit": limit,
        "truncated": len(actors) > limit,
    }


def entity_activity(conn: sqlite3.Connection, period_start: date, period_end: date) -> Record:
    """Mutations per entity in a period, hottest first.

    Share is permille of all mutations in the period, so a single
    entity dominating the trail is visible at a glance.
    """
    entity_bounds, entity_period = _audit_window(period_start, period_end)
    rows = conn.execute(
        "SELECT entity, COUNT(*) AS mutations,"
        " COUNT(DISTINCT actor) AS actors,"
        " COUNT(DISTINCT entity_id) AS records,"
        " MAX(recorded_at) AS last_at FROM audit_log"
        " WHERE recorded_at >= ? AND recorded_at < ?"
        " GROUP BY entity ORDER BY mutations DESC, entity",
        entity_bounds,
    ).fetchall()
    action_rows = conn.execute(
        "SELECT entity, action, COUNT(*) AS n FROM audit_log"
        " WHERE recorded_at >= ? AND recorded_at < ?"
        " GROUP BY entity, action ORDER BY entity, action",
        entity_bounds,
    ).fetchall()
    actions_by_entity = _actions_by(action_rows, "entity")
    total = sum(int(row["mutations"]) for row in rows)
    entities = [
        {
            "entity": row["entity"],
            "mutations": int(row["mutations"]),
            "actors": int(row["actors"]),
            "records": int(row["records"]),
            "last_at": row["last_at"],
            "share_permille": permille_of(int(row["mutations"]), total),
            "by_action": actions_by_entity.get(str(row["entity"]), {}),
        }
        for row in rows
    ]
    return {
        "period": entity_period,
        "total_mutations": total,
        "distinct_entities": len(entities),
        "entities": entities,
        "hotspot": entities[0]["entity"] if entities else None,
        "hotspot_share_permille": (entities[0]["share_permille"] if entities else 0),
    }


def trail_check(conn: sqlite3.Connection, period_start: date, period_end: date) -> Record:
    """Structural soundness of the audit trail in a period.

    Every mutation the store writes has an entity id, a known action
    and the payload side that action implies (create: after, update:
    both, delete: before). Anything else was written around the
    store and is counted here, never silently normalised.
    """
    trail_bounds, trail_period = _audit_window(period_start, period_end)
    row = conn.execute(
        "SELECT COUNT(*) AS total,"
        " COALESCE(SUM(entity_id IS NULL), 0) AS missing_entity_id,"
        " COALESCE(SUM(action NOT IN ('create', 'update', 'delete')), 0)"
        "   AS unknown_action,"
        " COALESCE(SUM(action = 'create' AND after_json IS NULL), 0)"
        "   AS create_without_after,"
        " COALESCE(SUM(action = 'update'"
        "   AND (before_json IS NULL OR after_json IS NULL)), 0)"
        "   AS update_without_payload,"
        " COALESCE(SUM(action = 'delete' AND before_json IS NULL), 0)"
        "   AS delete_without_before,"
        " COUNT(DISTINCT actor) AS actors,"
        " COUNT(DISTINCT entity) AS entities,"
        " MIN(recorded_at) AS first_at, MAX(recorded_at) AS last_at"
        " FROM audit_log WHERE recorded_at >= ? AND recorded_at < ?",
        trail_bounds,
    ).fetchone()
    checks = (
        "missing_entity_id",
        "unknown_action",
        "create_without_after",
        "update_without_payload",
        "delete_without_before",
    )
    anomalies = [{"check": name, "rows": int(row[name])} for name in checks if int(row[name])]
    return {
        "period": trail_period,
        "total_rows": int(row["total"]),
        "actors": int(row["actors"]),
        "entities": int(row["entities"]),
        "first_at": row["first_at"],
        "last_at": row["last_at"],
        "checks": {name: int(row[name]) for name in checks},
        "anomalies": anomalies,
        "sound": not anomalies,
    }
