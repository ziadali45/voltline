"""Waste operations: contracts, collections and recycling rate.

Scheduling advances the contract's next due date in the same
transaction, and the recycling rate counts only collected
weights by stream.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
    sweep_due,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

WASTE_STREAMS = ("general", "recycling", "hazardous", "food",
                 "electrical")
RECYCLED_STREAMS = ("recycling", "food", "electrical")


def create_contract(conn: sqlite3.Connection, *, actor: str,
                    site_id: int, contractor: str, cadence_days: int,
                    starts_on: date, fee_cents: int = 0) -> Record:
    """Create a waste contract for a site."""
    if not 1 <= cadence_days <= 90:
        raise ValidationError("cadence sits outside 1..90 days",
                              code="bad_cadence")
    if fee_cents < 0:
        raise ValidationError("fee must not be negative",
                              code="bad_waste_fee")
    named_contractor = require_text(
        contractor, "a contract names its contractor",
        code="blank_contractor")
    with transaction(conn):
        contract_site = load(conn, "site", site_id)
        return insert(conn, "waste_contract", actor,
                      site_id=as_int(contract_site, "id"),
                      status="active", contractor=named_contractor,
                      cadence_days=cadence_days, fee_cents=fee_cents,
                      starts_on=starts_on.isoformat(), next_due_on=starts_on.isoformat())


def schedule_collection(conn: sqlite3.Connection, contract_id: int, *,
                        actor: str, stream: str) -> Record:
    """Schedule the next collection and advance the due date."""
    if stream not in WASTE_STREAMS:
        raise ValidationError(f"unknown waste stream {stream!r}",
                              code="bad_waste_stream")
    with transaction(conn):
        contract = load(conn, "waste_contract", contract_id)
        require_status(contract, "waste_contract", ("active",),
                       "schedule collections for")
        due = date.fromisoformat(str(contract["next_due_on"]))
        collection = insert(conn, "waste_collection", actor,
                            waste_contract_id=contract_id,
                            status="scheduled", stream=stream,
                            scheduled_on=due.isoformat())
        apply(conn, "waste_contract", contract_id, actor,
              next_due_on=(due + timedelta(
                  days=as_int(contract, "cadence_days"))).isoformat())
        return collection


def record_collection(conn: sqlite3.Connection, collection_id: int, *,
                      actor: str, collected_on: date,
                      weight_kg: int) -> Record:
    """Record a completed collection with its weight."""
    if weight_kg < 0:
        raise ValidationError("weight must not be negative",
                              code="bad_weight")
    with transaction(conn):
        collection = load(conn, "waste_collection", collection_id)
        require_status(collection, "waste_collection",
                       ("scheduled",), "collect")
        return apply(conn, "waste_collection", collection_id, actor,
                     status="collected",
                     collected_on=collected_on.isoformat(),
                     weight_kg=weight_kg)


def sweep_missed(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark scheduled collections past their day missed."""
    ids = sweep_due(conn, "waste_collection", actor=actor,
                    date_field="scheduled_on", before=today,
                    from_statuses=("scheduled",), target="missed")
    return {"today": today.isoformat(), "marked_missed": len(ids)}


def waste_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Collected weights and recycling rate in a period."""
    waste_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT stream, COUNT(*) AS n, SUM(weight_kg) AS kg"
        " FROM waste_collections WHERE status = 'collected'"
        " AND collected_on >= ? AND collected_on <= ?"
        " GROUP BY stream",
        (waste_period[0], waste_period[1])).fetchall()
    total = sum(int(row["kg"]) for row in rows)
    recycled = sum(int(row["kg"]) for row in rows
                   if row["stream"] in RECYCLED_STREAMS)
    return {"period": waste_period,
            "collection_count": sum(int(row["n"]) for row in rows),
            "by_stream": {row["stream"]: int(row["n"]) for row in rows},
            "total_kg": total, "recycled_kg": recycled,
            "recycling_permille": permille_of(recycled, total)}
