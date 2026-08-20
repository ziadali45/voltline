"""Energy demand forecast read models by weekday and site."""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds

_WEEKDAYS = tuple(name.lower() for name in calendar.day_name)


def energy_weekday_forecast(
    conn: sqlite3.Connection, today: date, history_days: int = 28, forecast_days: int = 7
) -> Record:
    """Expected sessions and energy per weekday, from recent history.

    History is completed sessions ending in [today-history, today).
    Each weekday's expectation divides by how many times that weekday
    occurred in the window, so a 28-day window weights weekdays
    equally and a partial window says so through sample_days.
    Forecast starts tomorrow, never on a partial today.
    """
    if history_days not in range(7, 366):
        raise ValidationError("history days must be 7 to 365", code="bad_history")
    if forecast_days not in range(1, 32):
        raise ValidationError("forecast days must be 1 to 31", code="bad_forecast")
    history_start = today - timedelta(days=history_days)
    history_bounds = period_bounds(history_start, today - timedelta(days=1))
    rows = conn.execute(
        "SELECT done.ended_at AS ended_at, done.energy_mwh AS energy_mwh,"
        " done.amount_cents AS amount_cents FROM sessions done"
        " WHERE done.status = 'completed' AND done.ended_at >= ?"
        " AND done.ended_at < ? ORDER BY done.ended_at, done.id",
        history_bounds,
    ).fetchall()
    sample_days = [0] * 7
    cursor = history_start
    while cursor < today:
        sample_days[cursor.weekday()] += 1
        cursor += timedelta(days=1)
    totals = [{"sessions": 0, "energy_mwh": 0, "revenue_cents": 0} for _ in range(7)]
    for row in rows:
        weekday = parse_ts(str(row["ended_at"])).weekday()
        totals[weekday]["sessions"] += 1
        totals[weekday]["energy_mwh"] += int(row["energy_mwh"])
        totals[weekday]["revenue_cents"] += int(row["amount_cents"])
    weekday_rows: list[Record] = []
    for weekday, name in enumerate(_WEEKDAYS):
        samples = sample_days[weekday]
        numerators = {
            "sessions": totals[weekday]["sessions"] * 1000,
            "energy_mwh": totals[weekday]["energy_mwh"],
            "revenue_cents": totals[weekday]["revenue_cents"],
        }
        expected = {
            key: round_ratio(value, samples) if samples else 0 for key, value in numerators.items()
        }
        weekday_rows.append(
            {
                "weekday": name,
                "sample_days": samples,
                "historical_sessions": totals[weekday]["sessions"],
                "historical_energy_mwh": totals[weekday]["energy_mwh"],
                "historical_revenue_cents": totals[weekday]["revenue_cents"],
                "expected_sessions_milli": expected["sessions"],
                "expected_energy_mwh": expected["energy_mwh"],
                "expected_revenue_cents": expected["revenue_cents"],
            }
        )
    forecast: list[Record] = []
    for offset in range(1, forecast_days + 1):
        forecast_date = today + timedelta(days=offset)
        basis = weekday_rows[forecast_date.weekday()]
        forecast.append(
            {
                "date": forecast_date.isoformat(),
                "weekday": _WEEKDAYS[forecast_date.weekday()],
                "expected_sessions_milli": basis["expected_sessions_milli"],
                "expected_energy_mwh": basis["expected_energy_mwh"],
                "expected_revenue_cents": basis["expected_revenue_cents"],
                "sample_days": basis["sample_days"],
            }
        )
    return {
        "as_of": today.isoformat(),
        "history_days": history_days,
        "history_start": history_start.isoformat(),
        "forecast_days": forecast_days,
        "weekdays": weekday_rows,
        "forecast": forecast,
        "forecast_energy_mwh": sum(as_int(entry, "expected_energy_mwh") for entry in forecast),
        "forecast_sessions_milli": sum(
            as_int(entry, "expected_sessions_milli") for entry in forecast
        ),
    }
