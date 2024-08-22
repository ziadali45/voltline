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
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


def register_spare_part(
    conn: sqlite3.Connection, *, actor: str, sku: str, name: str,
    category: str, unit_cost_cents: int, reorder_level: int,
    supplier: str | None = None,
) -> Record:
    """Register a catalogue part with its cost and reorder level."""
    if unit_cost_cents < 0 or reorder_level < 0:
        raise ValidationError("unit cost and reorder level must not be"
                              " negative", code="negative_part_value")
    if not sku.strip():
        raise ValidationError("part sku must not be blank", code="blank_sku")
    with transaction(conn):
        return insert(conn, "spare_part", actor, sku=sku.strip(), name=name,
            category=category, status="active",
            unit_cost_cents=unit_cost_cents, reorder_level=reorder_level,
            supplier=supplier)


def discontinue_spare_part(conn: sqlite3.Connection, part_id: int,
                           *, actor: str) -> Record:
    """Discontinue a part once no site still holds reserved stock."""
    with transaction(conn):
        part = load(conn, "spare_part", part_id)
        require_status(part, "spare_part", ("active",), "discontinue")
        row = conn.execute(
            "SELECT COALESCE(SUM(reserved), 0) AS n FROM part_stocks"
            " WHERE spare_part_id = ?", (part_id,)).fetchone()
        if int(row["n"]):
            raise ConflictError(
                f"spare part {part_id} still has {int(row['n'])} reserved",
                code="part_reserved")
        return apply(conn, "spare_part", part_id, actor,
                     status="discontinued")


def _stock_row(conn: sqlite3.Connection, spare_part_id: int,
               site_id: int) -> Record | None:
    row = conn.execute(
        "SELECT id FROM part_stocks WHERE spare_part_id = ? AND site_id = ?",
        (spare_part_id, site_id)).fetchone()
    if row is None:
        return None
    return load(conn, "part_stock", int(row["id"]))


def _movement(conn: sqlite3.Connection, actor: str, stock: Record,
              kind: str, quantity: int, recorded_at: datetime,
              maintenance_job_id: int | None = None,
              reason: str | None = None) -> None:
    insert(conn, "part_movement", actor, part_stock_id=as_int(stock, "id"),
           maintenance_job_id=maintenance_job_id, kind=kind,
           quantity=quantity, recorded_at=format_ts(recorded_at),
           reason=reason)


def receive_parts(
    conn: sqlite3.Connection, *, actor: str, spare_part_id: int,
    site_id: int, quantity: int, recorded_at: datetime,
    bin_label: str | None = None,
) -> Record:
    """Receive stock at a site, creating the stock row on first receipt."""
    if quantity <= 0:
        raise ValidationError("receipt quantity must be positive",
                              code="bad_quantity")
    with transaction(conn):
        part = load(conn, "spare_part", spare_part_id)
        require_status(part, "spare_part", ("active",), "receive")
        site = load(conn, "site", site_id)
        require_status(site, "site", ("planned", "active", "maintenance"),
                       "receive parts at")
        stock = _stock_row(conn, spare_part_id, site_id)
        if stock is None:
            stock = insert(conn, "part_stock", actor,
                spare_part_id=spare_part_id, site_id=site_id, on_hand=0,
                reserved=0, bin_label=bin_label)
        updated = apply(conn, "part_stock", as_int(stock, "id"), actor,
            on_hand=as_int(stock, "on_hand") + quantity,
            bin_label=bin_label or stock["bin_label"])
        _movement(conn, actor, updated, "receipt", quantity, recorded_at)
        return updated


def _available(stock: Record) -> int:
    return as_int(stock, "on_hand") - as_int(stock, "reserved")


def reserve_parts(
    conn: sqlite3.Connection, *, actor: str, part_stock_id: int,
    quantity: int, recorded_at: datetime,
    maintenance_job_id: int | None = None,
) -> Record:
    """Reserve available stock, optionally for a maintenance job."""
    if quantity <= 0:
        raise ValidationError("reserve quantity must be positive",
                              code="bad_quantity")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        if maintenance_job_id is not None:
            job = load(conn, "maintenance_job", maintenance_job_id)
            require_status(job, "maintenance_job",
                           ("scheduled", "in_progress"), "reserve parts for")
        if quantity > _available(stock):
            raise ConflictError(
                f"only {_available(stock)} available to reserve"
                f" from stock {part_stock_id}", code="insufficient_stock")
        updated = apply(conn, "part_stock", part_stock_id, actor,
            reserved=as_int(stock, "reserved") + quantity)
        _movement(conn, actor, updated, "reserve", quantity, recorded_at,
                  maintenance_job_id=maintenance_job_id)
        return updated


def issue_parts(
    conn: sqlite3.Connection, *, actor: str, part_stock_id: int,
    quantity: int, recorded_at: datetime,
    maintenance_job_id: int | None = None,
) -> Record:
    """Issue reserved stock to a job; shelf and reserved both fall."""
    if quantity <= 0:
        raise ValidationError("issue quantity must be positive",
                              code="bad_quantity")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        if quantity > as_int(stock, "reserved"):
            raise ConflictError(
                f"only {stock['reserved']} reserved on stock"
                f" {part_stock_id}; reserve before issuing",
                code="not_reserved")
        updated = apply(conn, "part_stock", part_stock_id, actor,
            on_hand=as_int(stock, "on_hand") - quantity,
            reserved=as_int(stock, "reserved") - quantity)
        _movement(conn, actor, updated, "issue", quantity, recorded_at,
                  maintenance_job_id=maintenance_job_id)
        return updated


def return_parts(
    conn: sqlite3.Connection, *, actor: str, part_stock_id: int,
    quantity: int, recorded_at: datetime, reason: str,
) -> Record:
    """Return unused parts to the shelf with a stated reason."""
    if quantity <= 0:
        raise ValidationError("return quantity must be positive",
                              code="bad_quantity")
    if not reason.strip():
        raise ValidationError("return reason must not be blank",
                              code="blank_reason")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        updated = apply(conn, "part_stock", part_stock_id, actor,
            on_hand=as_int(stock, "on_hand") + quantity)
        _movement(conn, actor, updated, "return", quantity, recorded_at,
                  reason=reason)
        return updated


def adjust_stock(
    conn: sqlite3.Connection, *, actor: str, part_stock_id: int,
    delta: int, recorded_at: datetime, reason: str,
) -> Record:
    """Adjust on-hand by a signed delta after a stock count.

    The adjustment may not drive on-hand below the reserved count:
    promised parts cannot be counted away.
    """
    if delta == 0:
        raise ValidationError("adjustment delta must not be zero",
                              code="zero_adjustment")
    if not reason.strip():
        raise ValidationError("adjustment reason must not be blank",
                              code="blank_reason")
    with transaction(conn):
        stock = load(conn, "part_stock", part_stock_id)
        new_on_hand = as_int(stock, "on_hand") + delta
        if new_on_hand < as_int(stock, "reserved"):
            raise ConflictError(
                f"adjustment would leave {new_on_hand} on hand below"
                f" {stock['reserved']} reserved", code="below_reserved")
        updated = apply(conn, "part_stock", part_stock_id, actor,
                        on_hand=new_on_hand)
        _movement(conn, actor, updated, "adjustment", delta, recorded_at,
                  reason=reason)
        return updated
