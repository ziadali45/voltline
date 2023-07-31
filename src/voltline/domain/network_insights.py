"""Network read models: heartbeat staleness, firmware, heatmaps.

Heartbeat age is exact minutes from the stored timestamp; a charge
point that has never heartbeated is its own tier, not age zero.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds

_STALE_TIERS = ("fresh", "aging", "stale", "silent", "never")
_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday",
             "saturday", "sunday")


def heartbeat_staleness(conn: sqlite3.Connection, moment: datetime,
                        stale_minutes: int = 30) -> Record:
    """Charge points by heartbeat age: fresh, aging, stale, silent.

    Fresh is within ``stale_minutes``, aging within four times that,
    stale within a day and silent beyond; never-heartbeated units are
    listed separately. Future heartbeats count as fresh but are
    tallied, since they mean a clock problem somewhere.
    """
    if not 1 <= stale_minutes <= 360:
        raise ValidationError(
            "stale minutes must be between 1 and 360", code="bad_threshold")
    rows = conn.execute(
        "SELECT cp.id AS charge_point_id, cp.serial AS serial,"
        " cp.status AS status, cp.firmware_version AS firmware_version,"
        " cp.last_heartbeat_at AS last_heartbeat_at, si.code AS site_code"
        " FROM charge_points cp JOIN sites si ON si.id = cp.site_id"
        " ORDER BY si.code, cp.serial").fetchall()
    tiers = dict.fromkeys(_STALE_TIERS, 0)
    by_status: dict[str, int] = {}
    attention = []
    future_heartbeats = 0
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        stamp = row["last_heartbeat_at"]
        if stamp is None:
            tier, age_minutes = "never", None
        else:
            age_minutes = int((moment - parse_ts(str(stamp))).total_seconds()) // 60
            if age_minutes < 0:
                future_heartbeats += 1
            if age_minutes <= stale_minutes:
                tier = "fresh"
            elif age_minutes <= stale_minutes * 4:
                tier = "aging"
            elif age_minutes <= 1440:
                tier = "stale"
            else:
                tier = "silent"
        tiers[tier] += 1
        if tier != "fresh":
            attention.append({
                "charge_point_id": int(row["charge_point_id"]),
                "serial": row["serial"], "site_code": row["site_code"],
                "status": row["status"], "tier": tier, "age_minutes": age_minutes,
                "last_heartbeat_at": stamp})
    rank = {"silent": 0, "never": 1, "stale": 2, "aging": 3}
    attention.sort(key=lambda item: (rank[str(item["tier"])],
                                     -(item["age_minutes"] or 0)))
    return {
        "at": format_ts(moment), "stale_minutes": stale_minutes,
        "charge_points": len(rows), "future_heartbeats": future_heartbeats,
        "tiers": [{"tier": label, "charge_points": tiers[label]}
                  for label in _STALE_TIERS],
        "by_status": by_status, "attention": attention,
    }
