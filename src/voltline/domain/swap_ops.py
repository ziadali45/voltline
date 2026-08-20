"""Swap operations: packs, swaps and station throughput."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    load,
    permille_of,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    grouped_sum,
    move_record,
    refuse_when,
    require_row,
    require_unique,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.store import Record, transaction

RETIRE_HEALTH = 700
SWAP_FEE_CENTS = 1_500


def register_pack(
    conn: sqlite3.Connection, *, actor: str, site_id: int, pack_code: str, health_permille: int
) -> Record:
    """Register a swappable pack at a station."""
    refuse_when(
        not 0 <= health_permille <= 1_000,
        "health must be 0 to 1000 permille",
        code="bad_pack_health",
        error=ValidationError,
    )
    named_pack = require_text(pack_code, "a pack needs its code", code="blank_pack_code")
    with transaction(conn):
        load(conn, "site", site_id)
        require_unique(
            conn,
            "swap_pack",
            "pack code already registered",
            code="pack_code_taken",
            pack_code=named_pack,
        )
        return create_child(
            conn,
            actor,
            "swap_pack",
            "site",
            site_id,
            "site_id",
            pack_code=named_pack,
            status="charged",
            health_permille=health_permille,
            cycles=0,
        )


def perform_swap(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    site_id: int,
    duration_minutes: int,
    swapped_on: date,
) -> Record:
    """Swap a depleted pack for a charged one at a station."""
    refuse_when(
        duration_minutes < 0,
        "duration must not be negative",
        code="bad_swap_duration",
        error=ValidationError,
    )
    with transaction(conn):
        customer = load(conn, "customer", customer_id)
        load(conn, "site", site_id)
        pack = require_row(
            conn.execute(
                "SELECT id, cycles FROM swap_packs WHERE site_id = ? AND status = 'charged'"
                " ORDER BY health_permille DESC LIMIT 1",
                (site_id,),
            ).fetchone(),
            "no charged pack at this station",
            code="no_charged_pack",
        )
        conn.execute(
            "UPDATE swap_packs SET status = 'depleted', cycles = cycles + 1 WHERE id = ?",
            (pack["id"],),
        )
        return create_child(
            conn,
            actor,
            "battery_swap",
            "site",
            site_id,
            "site_id",
            customer_id=as_int(customer, "id"),
            status="completed",
            duration_minutes=duration_minutes,
            fee_cents=SWAP_FEE_CENTS,
            swapped_on=swapped_on.isoformat(),
        )


def recharge_pack(
    conn: sqlite3.Connection, pack_id: int, *, actor: str, health_permille: int
) -> Record:
    """Return a depleted pack to charged, or retire it."""
    status = "retired" if health_permille < RETIRE_HEALTH else "charged"
    return move_record(
        conn,
        "swap_pack",
        pack_id,
        actor,
        ("depleted", "charging"),
        status,
        f"cannot recharge swap_pack {pack_id} while it is {{status}} (allowed: depleted, charging)",
        code="invalid_state",
        health_permille=health_permille,
    )


def swap_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Swaps, fees and pack availability in a period."""
    period = checked_period(start, end)
    swaps = grouped_rows(
        conn,
        "battery_swap",
        "status",
        date_field="swapped_on",
        period=period,
        sums=("fee_cents", "duration_minutes"),
    )
    packs = grouped_rows(conn, "swap_pack", "status")
    completed_count = rows_share(swaps, "status", "completed")
    return {
        "period": period,
        "swap_count": rows_total(swaps),
        "fee_cents": grouped_sum(swaps, "status", "completed", "fee_cents"),
        "mean_duration_minutes": round_ratio(
            grouped_sum(swaps, "status", "completed", "duration_minutes"), completed_count
        )
        if completed_count
        else 0,
        "charged_permille": permille_of(rows_share(packs, "status", "charged"), rows_total(packs)),
    }
