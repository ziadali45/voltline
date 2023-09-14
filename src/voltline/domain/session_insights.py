"""Session read models: meter series, reconciliation, stuck sweeps.

These answer operator questions over session and meter-reading rows
without owning new state, except ``sweep_stuck_sessions`` which faults
sessions that have plainly been abandoned. Aggregates are grouped SQL
or a single ordered scan of one session's readings, never a query per
row; money and energy stay integer cents/mWh throughout.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.charging import fault_session
from voltline.domain.common import load, period_pair, permille_of, validate_limit
from voltline.domain.pricing import price_for, select_band_from, tariff_bands
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, now_utc, parse_ts, period_bounds


def meter_series(
    conn: sqlite3.Connection, session_id: int, *, gap_minutes: int = 30
) -> Record:
    """One session's meter readings summarised, with telemetry gaps.

    A gap is an interval between consecutive readings longer than
    ``gap_minutes``: the energy still arrived (the meter is cumulative)
    but power telemetry was missing, which matters when a driver
    disputes the delivered energy. Average power is exact integer
    milli-kW over the first-to-last reading window.
    """
    if gap_minutes < 1:
        raise ValidationError("gap minutes must be positive", code="bad_gap")
    metered_session = load(conn, "session", session_id)
    rows = conn.execute(
        "SELECT recorded_at, meter_mwh, power_kw_milli FROM meter_readings"
        " WHERE session_id = ? ORDER BY recorded_at, id",
        (session_id,),
    ).fetchall()
    gaps: list[Record] = []
    peak_power: int | None = None
    previous: datetime | None = None
    for row in rows:
        moment = parse_ts(str(row["recorded_at"]))
        if previous is not None:
            minutes = int((moment - previous).total_seconds()) // 60
            if minutes > gap_minutes:
                gaps.append({"from": format_ts(previous), "to": format_ts(moment),
                             "minutes": minutes})
        previous = moment
        if row["power_kw_milli"] is not None:
            peak_power = max(peak_power or 0, int(row["power_kw_milli"]))
    energy = int(rows[-1]["meter_mwh"]) - int(rows[0]["meter_mwh"]) if rows else 0
    span = 0
    if len(rows) > 1:
        first = parse_ts(str(rows[0]["recorded_at"]))
        last = parse_ts(str(rows[-1]["recorded_at"]))
        span = int((last - first).total_seconds()) // 60
    return {
        "session_id": session_id, "status": metered_session["status"],
        "readings": len(rows), "energy_mwh": energy, "span_minutes": span,
        "peak_power_kw_milli": peak_power,
        "avg_power_kw_milli": round_ratio(energy * 60, span * 1000) if span else 0,
        "gaps": gaps, "gap_count": len(gaps),
    }


def reconcile_sessions(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> Record:
    """Recompute completed-session prices and flag stored mismatches.

    A mismatch is a review flag, not proof of error: if a tariff was
    edited after the session stopped, the recomputed price uses the
    current tariff. Energy arithmetic (end - start = energy) is
    tariff-independent and reported separately, since a mismatch
    there can only mean the stored row was tampered with or corrupted.
    """
    rows = conn.execute(
        "SELECT id, tariff_id, start_meter_mwh, end_meter_mwh, energy_mwh,"
        " amount_cents, idle_minutes, started_at FROM sessions"
        " WHERE status = 'completed' AND ended_at >= ? AND ended_at < ?"
        " ORDER BY id",
        period_bounds(period_start, period_end),
    ).fetchall()
    # Tariffs and bands preload once; repricing each session is then
    # pure arithmetic, not a tariff query per completed row.
    tariffs = {int(checked_row["id"]): dict(checked_row) for checked_row in conn.execute(
        "SELECT * FROM tariffs ORDER BY id").fetchall()}
    bands_by_tariff = {tariff_id: tariff_bands(conn, tariff_id)
                       for tariff_id in tariffs}
    price_mismatches: list[Record] = []
    energy_mismatches: list[Record] = []
    for checked_row in rows:
        expected_energy = int(checked_row["end_meter_mwh"]) - int(checked_row["start_meter_mwh"])
        if expected_energy != int(checked_row["energy_mwh"]):
            energy_mismatches.append({
                "session_id": int(checked_row["id"]),
                "stored_energy_mwh": int(checked_row["energy_mwh"]),
                "expected_energy_mwh": expected_energy,
            })
        session_tariff = tariffs[int(checked_row["tariff_id"])]
        checked_bands = bands_by_tariff[int(checked_row["tariff_id"])]
        rate, label = select_band_from(
            session_tariff, checked_bands, parse_ts(str(checked_row["started_at"])))
        price = price_for(session_tariff, rate, label, energy_mwh=int(checked_row["energy_mwh"]),
                          idle_minutes=int(checked_row["idle_minutes"]))
        if price.total_cents != int(checked_row["amount_cents"]):
            price_mismatches.append({
                "session_id": int(checked_row["id"]),
                "stored_amount_cents": int(checked_row["amount_cents"]),
                "recomputed_amount_cents": price.total_cents,
                "diff_cents": int(checked_row["amount_cents"]) - price.total_cents,
            })
    return {
        "period": period_pair(period_start, period_end), "checked": len(rows),
        "price_mismatches": price_mismatches,
        "energy_mismatches": energy_mismatches,
        "clean": not price_mismatches and not energy_mismatches,
    }


def sweep_stuck_sessions(
    conn: sqlite3.Connection, *, actor: str, moment: datetime | None = None,
    max_hours: int = 24,
) -> Record:
    """Fault active sessions started more than ``max_hours`` ago.

    A session still active after a day is a forgotten plug or dead
    telemetry, not a charge in progress; it holds its connector and
    its site capacity hostage. Faulting (not cancelling) sends the
    connector for inspection and keeps the session unbilled, since no
    end meter was ever reported. The whole sweep is one transaction.
    """
    if not 1 <= max_hours <= 720:
        raise ValidationError("max hours must be between 1 and 720",
                              code="bad_max_hours")
    now = moment or now_utc()
    cutoff = format_ts(now - timedelta(hours=max_hours))
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM sessions WHERE status = 'active'"
            " AND started_at < ? ORDER BY id",
            (cutoff,),
        ).fetchall()
        faulted = [int(row["id"]) for row in rows]
        for session_id in faulted:
            fault_session(conn, session_id, actor=actor)
    return {"faulted": faulted, "count": len(faulted), "cutoff": cutoff,
            "max_hours": max_hours}


def idle_analysis(
    conn: sqlite3.Connection, period_start: date, period_end: date
) -> Record:
    """How much completed-session time was idle, overall and per tariff.

    Idle minutes are the recorded post-charge dwell; the share with
    any idle time (permille, exact integer) tells operators whether
    idle fees are a nudge or a revenue line, and the per-tariff split
    shows which price plan's grace period is mis-set.
    """
    total = conn.execute(
        "SELECT COUNT(*) AS sessions,"
        " SUM(CASE WHEN idle_minutes > 0 THEN 1 ELSE 0 END) AS with_idle,"
        " COALESCE(SUM(idle_minutes), 0) AS idle_minutes,"
        " COALESCE(MAX(idle_minutes), 0) AS max_idle"
        " FROM sessions WHERE status = 'completed'"
        " AND ended_at >= ? AND ended_at < ?",
        period_bounds(period_start, period_end)).fetchone()
    sessions = int(total["sessions"])
    with_idle = int(total["with_idle"] or 0)
    by_tariff = [
        dict(row) for row in conn.execute(
            "SELECT t.id AS tariff_id, t.name AS tariff_name,"
            " COUNT(s.id) AS sessions, SUM(s.idle_minutes) AS idle_minutes,"
            " SUM(CASE WHEN s.idle_minutes > 0 THEN 1 ELSE 0 END) AS with_idle"
            " FROM tariffs t JOIN sessions s ON s.tariff_id = t.id"
            " AND s.status = 'completed' AND s.ended_at >= ? AND s.ended_at < ?"
            " GROUP BY t.id, t.name ORDER BY idle_minutes DESC, t.id",
            period_bounds(period_start, period_end)).fetchall()
    ]
    return {
        "period": period_pair(period_start, period_end), "sessions": sessions,
        "with_idle": with_idle,
        "with_idle_permille": permille_of(with_idle, sessions),
        "idle_minutes": int(total["idle_minutes"]),
        "avg_idle_minutes_milli": average_milli(
            int(total["idle_minutes"]), sessions) if sessions else 0,
        "max_idle_minutes": int(total["max_idle"]), "by_tariff": by_tariff,
    }


def duration_distribution(
    conn: sqlite3.Connection, period_start: date, period_end: date,
    *, bucket_minutes: int = 30,
) -> Record:
    """Completed-session durations grouped into fixed minute buckets.

    Bucketing happens in SQL over epoch-derived whole minutes, so the
    result is exact and no session rows are loaded into Python. Empty
    buckets between populated ones are omitted; the bucket bounds in
    each row make the gaps explicit rather than implied.
    """
    if not 5 <= bucket_minutes <= 1440:
        raise ValidationError("bucket minutes must be between 5 and 1440",
                              code="bad_bucket")
    rows = conn.execute(
        "SELECT CAST(duration / ? AS INTEGER) AS bucket,"
        " COUNT(*) AS sessions, SUM(energy_mwh) AS energy_mwh,"
        " SUM(amount_cents) AS revenue_cents FROM ("
        "  SELECT CAST((julianday(ended_at) - julianday(started_at)) * 1440"
        "              AS INTEGER) AS duration, energy_mwh, amount_cents"
        "  FROM sessions WHERE status = 'completed'"
        "  AND ended_at >= ? AND ended_at < ?)"
        " GROUP BY bucket ORDER BY bucket",
        (bucket_minutes, *period_bounds(period_start, period_end)),
    ).fetchall()
    buckets = [{
        "bucket_start_minutes": int(row["bucket"]) * bucket_minutes,
        "bucket_end_minutes": (int(row["bucket"]) + 1) * bucket_minutes,
        "sessions": int(row["sessions"]),
        "energy_mwh": int(row["energy_mwh"]),
        "revenue_cents": int(row["revenue_cents"]),
    } for row in rows]
    return {
        "period": period_pair(period_start, period_end),
        "bucket_minutes": bucket_minutes, "buckets": buckets,
        "sessions": sum(int(b["sessions"]) for b in buckets),
    }


def connector_history(
    conn: sqlite3.Connection, connector_id: int, *, limit: int = 20
) -> Record:
    """Recent sessions on one connector plus its lifetime status counts.

    The counts cover every session the connector has served (one
    grouped query); the row list is the newest ``limit`` sessions with
    payer identity, so an operator answering "what happened on this
    plug" gets both the shape and the specifics in one answer.
    """
    validate_limit(limit, 200)
    history_connector = load(conn, "connector", connector_id)
    counts = {
        str(row["status"]): int(row["n"]) for row in conn.execute(
            "SELECT status, COUNT(*) AS n FROM sessions"
            " WHERE connector_id = ? GROUP BY status",
            (connector_id,),
        ).fetchall()
    }
    rows = [dict(row) for row in conn.execute(
        "SELECT s.id AS session_id, s.status AS status,"
        " s.started_at AS started_at, s.ended_at AS ended_at,"
        " s.energy_mwh AS energy_mwh, s.amount_cents AS amount_cents,"
        " s.customer_id AS customer_id,"
        " s.roaming_partner_id AS roaming_partner_id,"
        " s.external_id AS external_id FROM sessions s"
        " WHERE s.connector_id = ? ORDER BY s.started_at DESC, s.id DESC"
        " LIMIT ?",
        (connector_id, limit),
    ).fetchall()]
    return {
        "connector_id": connector_id, "label": history_connector["label"],
        "status": history_connector["status"], "total_sessions": sum(counts.values()),
        "by_status": counts, "recent": rows,
    }
