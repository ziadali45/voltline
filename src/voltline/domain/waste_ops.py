"""Waste operations: contracts, collections and recycling rate.

Scheduling advances the contract's next due date in the same
transaction, and the recycling rate counts only collected
weights by stream.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    as_int,
    checked_period,
    grouped_counts,
    permille_of,
    require_choice,
    require_text,
    rows_sum,
    rows_total,
    sweep_due,
)
from voltline.domain.family import (
    create_child,
    grouped_sum,
    load_in_status,
    move_record,
    refuse_when,
)
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_waste import WASTE_STREAMS
from voltline.store import Record, transaction

RECYCLED_STREAMS = ("recycling", "food", "electrical")


def create_contract(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    contractor: str,
    cadence_days: int,
    starts_on: date,
    fee_cents: int = 0,
) -> Record:
    """Create a waste contract for a site."""
    refuse_when(
        not 1 <= cadence_days <= 90,
        "cadence sits outside 1..90 days",
        code="bad_cadence",
        error=ValidationError,
    )
    refuse_when(
        fee_cents < 0, "fee must not be negative", code="bad_waste_fee", error=ValidationError
    )
    return create_child(
        conn,
        actor,
        "waste_contract",
        "site",
        site_id,
        "site_id",
        status="active",
        contractor=require_text(
            contractor, "a contract names its contractor", code="blank_contractor"
        ),
        cadence_days=cadence_days,
        fee_cents=fee_cents,
        starts_on=starts_on.isoformat(),
        next_due_on=starts_on.isoformat(),
    )


def schedule_collection(
    conn: sqlite3.Connection, contract_id: int, *, actor: str, stream: str
) -> Record:
    """Schedule the next collection and advance the due date."""
    require_choice(stream, WASTE_STREAMS, "waste stream", code="bad_waste_stream")
    with transaction(conn):
        contract = load_in_status(
            conn,
            "waste_contract",
            contract_id,
            ("active",),
            f"cannot schedule collections for waste_contract {contract_id}"
            " while it is {status} (allowed: active)",
            code="invalid_state",
        )
        due = date.fromisoformat(str(contract["next_due_on"]))
        advance = (due + timedelta(days=as_int(contract, "cadence_days"))).isoformat()
        return create_child(
            conn,
            actor,
            "waste_collection",
            "waste_contract",
            contract_id,
            "waste_contract_id",
            {"next_due_on": advance},
            status="scheduled",
            stream=stream,
            scheduled_on=due.isoformat(),
        )


def record_collection(
    conn: sqlite3.Connection, collection_id: int, *, actor: str, collected_on: date, weight_kg: int
) -> Record:
    """Record a completed collection with its weight."""
    refuse_when(
        weight_kg < 0, "weight must not be negative", code="bad_weight", error=ValidationError
    )
    return move_record(
        conn,
        "waste_collection",
        collection_id,
        actor,
        ("scheduled",),
        "collected",
        f"cannot collect waste_collection {collection_id} while it is"
        " {status} (allowed: scheduled)",
        code="invalid_state",
        collected_on=collected_on.isoformat(),
        weight_kg=weight_kg,
    )


def sweep_missed(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark scheduled collections past their day missed."""
    ids = sweep_due(
        conn,
        "waste_collection",
        actor=actor,
        date_field="scheduled_on",
        before=today,
        from_statuses=("scheduled",),
        target="missed",
    )
    return {"today": today.isoformat(), "marked_missed": len(ids)}


def waste_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Collected weights and recycling rate in a period."""
    period = checked_period(start, end)
    rows = grouped_rows(
        conn,
        "waste_collection",
        "stream",
        date_field="collected_on",
        period=period,
        sums=("weight_kg",),
        filters={"status": "collected"},
    )
    total = rows_sum(rows, "weight_kg")
    recycled = sum(grouped_sum(rows, "stream", stream, "weight_kg") for stream in RECYCLED_STREAMS)
    return {
        "period": period,
        "collection_count": rows_total(rows),
        "by_stream": grouped_counts(rows, "stream"),
        "total_kg": total,
        "recycled_kg": recycled,
        "recycling_permille": permille_of(recycled, total),
    }
