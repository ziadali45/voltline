"""Session history read models: duration shape and connector past."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import load, period_pair, validate_limit
from voltline.errors import ValidationError
from voltline.store import Record
from voltline.timeutil import period_bounds


def duration_distribution(
    conn: sqlite3.Connection,
    period_start: date,
    period_end: date,
    *,
    bucket_minutes: int = 30,
) -> Record:
    """Completed-session durations grouped into fixed minute buckets.

    Bucketing happens in SQL over epoch-derived whole minutes, so the
    result is exact and no session rows are loaded into Python. Empty
    buckets between populated ones are omitted; the bucket bounds in
    each row make the gaps explicit rather than implied.
    """
    if not 5 <= bucket_minutes <= 1440:
        raise ValidationError("bucket minutes must be between 5 and 1440", code="bad_bucket")
    rows = conn.execute(
        "SELECT CAST(duration / ? AS INTEGER) AS bucket,"
        " COUNT(*) AS sessions, SUM(energy_mwh) AS energy_mwh,"
        " SUM(amount_cents) AS revenue_cents FROM ("
        "  SELECT CAST(ROUND((julianday(ended_at) - julianday(started_at))"
        "              * 1440) AS INTEGER) AS duration, energy_mwh, amount_cents"
        "  FROM sessions WHERE status = 'completed'"
        "  AND ended_at >= ? AND ended_at < ?)"
        " GROUP BY bucket ORDER BY bucket",
        (bucket_minutes, *period_bounds(period_start, period_end)),
    ).fetchall()
    buckets = [
        {
            "bucket_start_minutes": int(row["bucket"]) * bucket_minutes,
            "bucket_end_minutes": (int(row["bucket"]) + 1) * bucket_minutes,
            "sessions": int(row["sessions"]),
            "energy_mwh": int(row["energy_mwh"]),
            "revenue_cents": int(row["revenue_cents"]),
        }
        for row in rows
    ]
    return {
        "period": period_pair(period_start, period_end),
        "bucket_minutes": bucket_minutes,
        "buckets": buckets,
        "sessions": sum(int(b["sessions"]) for b in buckets),
    }


def connector_history(conn: sqlite3.Connection, connector_id: int, *, limit: int = 20) -> Record:
    """Recent sessions on one connector plus its lifetime status counts.

    The counts cover every session the connector has served (one
    grouped query); the row list is the newest ``limit`` sessions with
    payer identity, so an operator answering "what happened on this
    plug" gets both the shape and the specifics in one answer.
    """
    validate_limit(limit, 200)
    history_connector = load(conn, "connector", connector_id)
    counts = {
        str(row["status"]): int(row["n"])
        for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM sessions WHERE connector_id = ? GROUP BY status",
            (connector_id,),
        ).fetchall()
    }
    rows = [
        dict(row)
        for row in conn.execute(
            "SELECT s.id AS session_id, s.status AS status,"
            " s.started_at AS started_at, s.ended_at AS ended_at,"
            " s.energy_mwh AS energy_mwh, s.amount_cents AS amount_cents,"
            " s.customer_id AS customer_id,"
            " s.roaming_partner_id AS roaming_partner_id,"
            " s.external_id AS external_id FROM sessions s"
            " WHERE s.connector_id = ? ORDER BY s.started_at DESC, s.id DESC"
            " LIMIT ?",
            (connector_id, limit),
        ).fetchall()
    ]
    return {
        "connector_id": connector_id,
        "label": history_connector["label"],
        "status": history_connector["status"],
        "total_sessions": sum(counts.values()),
        "by_status": counts,
        "recent": rows,
    }
