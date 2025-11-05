"""Swap operations: packs, swaps and station throughput."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction

RETIRE_HEALTH = 700
SWAP_FEE_CENTS = 1_500


def register_pack(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, pack_code: str,
                  health_permille: int) -> Record:
    """Register a swappable pack at a station."""
    if not 0 <= health_permille <= 1_000:
        raise ValidationError("health must be 0 to 1000 permille",
                              code="bad_pack_health")
    named_pack = require_text(pack_code, "a pack needs its code",
                              code="blank_pack_code")
    with transaction(conn):
        site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM swap_packs WHERE pack_code = ?",
            (named_pack,)).fetchone()
        if clash is not None:
            raise StateError("pack code already registered",
                             code="pack_code_taken")
        return insert(conn, "swap_pack", actor,
                      site_id=as_int(site, "id"),
                      pack_code=named_pack, status="charged",
                      health_permille=health_permille, cycles=0)


def perform_swap(conn: sqlite3.Connection, *, actor: str,
                 customer_id: int, site_id: int,
                 duration_minutes: int, swapped_on: date) -> Record:
    """Swap a depleted pack for a charged one at a station."""
    if duration_minutes < 0:
        raise ValidationError("duration must not be negative",
                              code="bad_swap_duration")
    with transaction(conn):
        driver = load(conn, "customer", customer_id)
        site = load(conn, "site", site_id)
        pack = conn.execute(
            "SELECT id, cycles FROM swap_packs WHERE site_id = ?"
            " AND status = 'charged' ORDER BY health_permille DESC"
            " LIMIT 1", (site_id,)).fetchone()
        if pack is None:
            raise StateError("no charged pack at this station",
                             code="no_charged_pack")
        conn.execute(
            "UPDATE swap_packs SET status = 'depleted',"
            " cycles = cycles + 1 WHERE id = ?", (pack["id"],))
        return insert(conn, "battery_swap", actor,
                      customer_id=as_int(driver, "id"),
                      site_id=as_int(site, "id"),
                      status="completed",
                      duration_minutes=duration_minutes,
                      fee_cents=SWAP_FEE_CENTS,
                      swapped_on=swapped_on.isoformat())


def recharge_pack(conn: sqlite3.Connection, pack_id: int, *,
                  actor: str, health_permille: int) -> Record:
    """Return a depleted pack to charged, or retire it."""
    with transaction(conn):
        pack = load(conn, "swap_pack", pack_id)
        require_status(pack, "swap_pack",
                       ("depleted", "charging"), "recharge")
        status = ("retired" if health_permille < RETIRE_HEALTH
                  else "charged")
        return apply(conn, "swap_pack", pack_id, actor,
                     status=status, health_permille=health_permille)


def swap_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Swaps, fees and pack availability in a period."""
    swap_period = checked_period(start, end)
    swaps = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(fee_cents) AS cents,"
        " SUM(duration_minutes) AS minutes FROM battery_swaps"
        " WHERE swapped_on >= ? AND swapped_on <= ? GROUP BY status",
        (swap_period[0], swap_period[1])).fetchall()
    packs = conn.execute(
        "SELECT status, COUNT(*) AS n FROM swap_packs"
        " GROUP BY status").fetchall()
    completed = [row for row in swaps if row["status"] == "completed"]
    completed_count = sum(int(row["n"]) for row in completed)
    total_packs = sum(int(row["n"]) for row in packs)
    charged = sum(int(row["n"]) for row in packs
                  if row["status"] == "charged")
    return {"period": swap_period,
            "swap_count": sum(int(row["n"]) for row in swaps),
            "fee_cents": sum(int(row["cents"]) for row in completed),
            "mean_duration_minutes": round_ratio(
                sum(int(row["minutes"]) for row in completed),
                completed_count) if completed_count else 0,
            "charged_permille": permille_of(charged, total_packs)}
