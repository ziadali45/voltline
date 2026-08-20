"""Spare-part operations: catalogue, stock and the movement ledger.

On-hand and reserved quantities only move through named operations,
each writing its movement row in the same transaction, so the stock
figure and its history can never disagree. Reservations promise
parts to a job without removing them from the shelf count.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import ConflictError, ValidationError
from voltline.specs_parts import MOVEMENT_KINDS
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


def register_spare_part(
    conn: sqlite3.Connection,
    *,
    actor: str,
    sku: str,
    name: str,
    category: str,
    unit_cost_cents: int,
    reorder_level: int,
    supplier: str | None = None,
) -> Record:
    """Register a catalogue part with its cost and reorder level."""
    if unit_cost_cents < 0 or reorder_level < 0:
        raise ValidationError(
            "unit cost and reorder level must not be negative", code="negative_part_value"
        )
    sku = require_text(sku, "part sku must not be blank", code="blank_sku")
    with transaction(conn):
        return insert(
            conn,
            "spare_part",
            actor,
            sku=sku.strip(),
            name=name,
            category=category,
            status="active",
            unit_cost_cents=unit_cost_cents,
            reorder_level=reorder_level,
            supplier=supplier,
        )


def discontinue_spare_part(conn: sqlite3.Connection, part_id: int, *, actor: str) -> Record:
    """Discontinue a part once no site still holds reserved stock."""
    with transaction(conn):
        part = load(conn, "spare_part", part_id)
        require_status(part, "spare_part", ("active",), "discontinue")
        row = conn.execute(
            "SELECT COALESCE(SUM(reserved), 0) AS n FROM part_stocks WHERE spare_part_id = ?",
            (part_id,),
        ).fetchone()
        if int(row["n"]):
            raise ConflictError(
                f"spare part {part_id} still has {int(row['n'])} reserved", code="part_reserved"
            )
        return apply(conn, "spare_part", part_id, actor, status="discontinued")


def _stock_row(conn: sqlite3.Connection, spare_part_id: int, site_id: int) -> Record | None:
    row = conn.execute(
        "SELECT id FROM part_stocks WHERE spare_part_id = ? AND site_id = ?",
        (spare_part_id, site_id),
    ).fetchone()
    if row is None:
        return None
    return load(conn, "part_stock", int(row["id"]))


def _movement(
    conn: sqlite3.Connection,
    actor: str,
    stock: Record,
    kind: str,
    quantity: int,
    recorded_at: datetime,
    maintenance_job_id: int | None = None,
    reason: str | None = None,
) -> None:
    insert(
        conn,
        "part_movement",
        actor,
        part_stock_id=as_int(stock, "id"),
        maintenance_job_id=maintenance_job_id,
        kind=kind,
        quantity=quantity,
        recorded_at=format_ts(recorded_at),
        reason=reason,
    )


def receive_parts(
    conn: sqlite3.Connection,
    *,
    actor: str,
    spare_part_id: int,
    site_id: int,
    quantity: int,
    recorded_at: datetime,
    bin_label: str | None = None,
) -> Record:
    """Receive stock at a site, creating the stock row on first receipt."""
    if quantity <= 0:
        raise ValidationError("receipt quantity must be positive", code="bad_quantity")
    with transaction(conn):
        part = load(conn, "spare_part", spare_part_id)
        require_status(part, "spare_part", ("active",), "receive")
        receiving_site = load(conn, "site", site_id)
        require_status(
            receiving_site, "site", ("planned", "active", "maintenance"), "receive parts at"
        )
        stock = _stock_row(conn, spare_part_id, site_id)
        if stock is None:
            stock = insert(
                conn,
                "part_stock",
                actor,
                spare_part_id=spare_part_id,
                site_id=site_id,
                on_hand=0,
                reserved=0,
                bin_label=bin_label,
            )
        stock_after_receipt = apply(
            conn,
            "part_stock",
            as_int(stock, "id"),
            actor,
            on_hand=as_int(stock, "on_hand") + quantity,
            bin_label=bin_label or stock["bin_label"],
        )
        _movement(conn, actor, stock_after_receipt, "receipt", quantity, recorded_at)
        return stock_after_receipt


def _available(stock: Record) -> int:
    return as_int(stock, "on_hand") - as_int(stock, "reserved")


def reserve_parts(
    conn: sqlite3.Connection,
    *,
    actor: str,
    part_stock_id: int,
    quantity: int,
    recorded_at: datetime,
    maintenance_job_id: int | None = None,
) -> Record:
    """Reserve available stock, optionally for a maintenance job."""
    if quantity <= 0:
        raise ValidationError("reserve quantity must be positive", code="bad_quantity")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        if maintenance_job_id is not None:
            job = load(conn, "maintenance_job", maintenance_job_id)
            require_status(
                job, "maintenance_job", ("scheduled", "in_progress"), "reserve parts for"
            )
        if quantity > _available(stock):
            raise ConflictError(
                f"only {_available(stock)} available to reserve from stock {part_stock_id}",
                code="insufficient_stock",
            )
        stock_after_reserve = apply(
            conn, "part_stock", part_stock_id, actor, reserved=as_int(stock, "reserved") + quantity
        )
        _movement(
            conn,
            actor,
            stock_after_reserve,
            "reserve",
            quantity,
            recorded_at,
            maintenance_job_id=maintenance_job_id,
        )
        return stock_after_reserve


def issue_parts(
    conn: sqlite3.Connection,
    *,
    actor: str,
    part_stock_id: int,
    quantity: int,
    recorded_at: datetime,
    maintenance_job_id: int | None = None,
) -> Record:
    """Issue reserved stock to a job; shelf and reserved both fall."""
    if quantity <= 0:
        raise ValidationError("issue quantity must be positive", code="bad_quantity")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        if quantity > as_int(stock, "reserved"):
            raise ConflictError(
                f"only {stock['reserved']} reserved on stock"
                f" {part_stock_id}; reserve before issuing",
                code="not_reserved",
            )
        stock_after_issue = apply(
            conn,
            "part_stock",
            part_stock_id,
            actor,
            on_hand=as_int(stock, "on_hand") - quantity,
            reserved=as_int(stock, "reserved") - quantity,
        )
        _movement(
            conn,
            actor,
            stock_after_issue,
            "issue",
            quantity,
            recorded_at,
            maintenance_job_id=maintenance_job_id,
        )
        return stock_after_issue


def return_parts(
    conn: sqlite3.Connection,
    *,
    actor: str,
    part_stock_id: int,
    quantity: int,
    recorded_at: datetime,
    reason: str,
) -> Record:
    """Return unused parts to the shelf with a stated reason."""
    if quantity <= 0:
        raise ValidationError("return quantity must be positive", code="bad_quantity")
    reason = require_text(reason, "return reason must not be blank", code="blank_reason")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        stock_after_return = apply(
            conn, "part_stock", part_stock_id, actor, on_hand=as_int(stock, "on_hand") + quantity
        )
        _movement(conn, actor, stock_after_return, "return", quantity, recorded_at, reason=reason)
        return stock_after_return


def adjust_stock(
    conn: sqlite3.Connection,
    *,
    actor: str,
    part_stock_id: int,
    delta: int,
    recorded_at: datetime,
    reason: str,
) -> Record:
    """Adjust on-hand by a signed delta after a stock count.

    The adjustment may not drive on-hand below the reserved count:
    promised parts cannot be counted away.
    """
    if delta == 0:
        raise ValidationError("adjustment delta must not be zero", code="zero_adjustment")
    reason = require_text(reason, "adjustment reason must not be blank", code="blank_reason")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        new_on_hand = as_int(stock, "on_hand") + delta
        if new_on_hand < as_int(stock, "reserved"):
            raise ConflictError(
                f"adjustment would leave {new_on_hand} on hand below {stock['reserved']} reserved",
                code="below_reserved",
            )
        stock_after_adjustment = apply(
            conn, "part_stock", part_stock_id, actor, on_hand=new_on_hand
        )
        _movement(
            conn, actor, stock_after_adjustment, "adjustment", delta, recorded_at, reason=reason
        )
        return stock_after_adjustment


def low_stock_report(conn: sqlite3.Connection, site_id: int | None = None) -> Record:
    """Stock rows at or below reorder level, scarcest first."""
    sql = (
        "SELECT ps.id AS part_stock_id, sp.sku AS sku, sp.name AS name,"
        " ps.site_id AS site_id, ps.on_hand AS on_hand,"
        " ps.reserved AS reserved, sp.reorder_level AS reorder_level,"
        " (ps.on_hand - ps.reserved) AS available"
        " FROM part_stocks ps JOIN spare_parts sp ON sp.id = ps.spare_part_id"
        " WHERE sp.status = 'active'"
        " AND (ps.on_hand - ps.reserved) <= sp.reorder_level"
    )
    params: tuple[object, ...] = ()
    if site_id is not None:
        low_stock_site = load(conn, "site", site_id)
        sql += " AND ps.site_id = ?"
        params = (as_int(low_stock_site, "id"),)
    sql += " ORDER BY available, sp.sku"
    rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
    return {"low_stock_rows": rows, "low_stock_lines": len(rows), "site_id": site_id}


def stock_value_summary(conn: sqlite3.Connection, site_id: int | None = None) -> Record:
    """Units, reserved units and stock value, optionally per site."""
    sql = (
        "SELECT COUNT(*) AS stock_lines,"
        " COALESCE(SUM(ps.on_hand), 0) AS units_on_hand,"
        " COALESCE(SUM(ps.reserved), 0) AS units_reserved,"
        " COALESCE(SUM(ps.on_hand * sp.unit_cost_cents), 0) AS value_cents"
        " FROM part_stocks ps JOIN spare_parts sp ON sp.id = ps.spare_part_id"
    )
    params: tuple[object, ...] = ()
    if site_id is not None:
        valued_site = load(conn, "site", site_id)
        sql += " WHERE ps.site_id = ?"
        params = (as_int(valued_site, "id"),)
    row = conn.execute(sql, params).fetchone()
    return {
        "site_id": site_id,
        "stock_lines": int(row["stock_lines"]),
        "units_on_hand": int(row["units_on_hand"]),
        "units_reserved": int(row["units_reserved"]),
        "units_available": int(row["units_on_hand"]) - int(row["units_reserved"]),
        "value_cents": int(row["value_cents"]),
    }


def movement_history(
    conn: sqlite3.Connection, part_stock_id: int, kind: str | None = None
) -> Record:
    """Ledger entries for one stock row, oldest first, with kind totals.

    The optional kind filter must name a real movement kind; an
    unknown kind is refused rather than returning an empty history
    that looks like nothing ever moved.
    """
    if kind is not None and kind not in MOVEMENT_KINDS:
        raise ValidationError(
            f"unknown movement kind {kind!r}; expected one of " + ", ".join(MOVEMENT_KINDS),
            code="unknown_movement_kind",
        )
    stock = load(conn, "part_stock", part_stock_id)
    sql = (
        "SELECT id, kind, quantity, recorded_at, maintenance_job_id,"
        " reason FROM part_movements WHERE part_stock_id = ?"
    )
    params: tuple[object, ...] = (part_stock_id,)
    if kind is not None:
        sql += " AND kind = ?"
        params = (part_stock_id, kind)
    sql += " ORDER BY recorded_at, id"
    rows = [dict(row) for row in conn.execute(sql, params).fetchall()]
    totals: dict[str, int] = {}
    for row in rows:
        totals[row["kind"]] = totals.get(row["kind"], 0) + int(row["quantity"])
    return {
        "part_stock_id": part_stock_id,
        "kind": kind,
        "on_hand": as_int(stock, "on_hand"),
        "reserved": as_int(stock, "reserved"),
        "movements": rows,
        "movement_count": len(rows),
        "quantity_by_kind": totals,
    }
