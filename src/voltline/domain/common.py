"""Shared domain helpers: typed record access and status guards."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date
from typing import cast

from voltline.errors import StateError, ValidationError
from voltline.money import average_milli, round_ratio
from voltline.specs import get_entity
from voltline.store import Record, create_record, get_record, update_record


def typed_row(row: sqlite3.Row, *, ints: tuple[str, ...] = (),
              strs: tuple[str, ...] = ()) -> Record:
    """One aggregate SQL row as a record with declared field types.

    Reports name the integer and text columns they selected instead
    of repeating int()/str() casts per field; computed shares and
    averages are added by the caller on the returned record.
    """
    typed: Record = {name: int(row[name]) for name in ints}
    typed.update({name: str(row[name]) for name in strs})
    return typed


def period_pair(period_start: date, period_end: date) -> list[str]:
    """The [start, end] ISO pair every period report echoes back."""
    return [period_start.isoformat(), period_end.isoformat()]


def count_by(values: Iterable[object],
             labels: tuple[str, ...] = ()) -> dict[str, int]:
    """Count values by label, seeding known labels at zero.

    Reports use this for tier/status tallies so a label with no rows
    still appears instead of vanishing from the breakdown.
    """
    tally = dict.fromkeys(labels, 0)
    for value in values:
        label = str(value)
        tally[label] = tally.get(label, 0) + 1
    return tally


def permille_of(part: int, total: int) -> int:
    """Part as permille of total, zero when there is no total.

    Reports use this for shares so an empty period reads 0 rather
    than dividing by zero or inventing a denominator.
    """
    return round_ratio(part * 1000, total) if total else 0


def hourly_buckets(found: dict[int, Record]) -> tuple[list[Record], Record]:
    """All 24 start-hour buckets from grouped completed-session rows.

    ``found`` maps hour to a row carrying sessions, energy_mwh,
    revenue_cents and idle_minutes. Empty hours read as explicit
    zeros; each bucket gains its energy share and average amount.
    Returns the buckets and a totals record (sessions, energy,
    revenue, peak hour and its energy; peak is None on an empty
    period). Site peak profile and network hourly profile share
    this one transform instead of each re-deriving it.
    """
    total_energy = sum(as_int(row, "energy_mwh") for row in found.values())
    buckets: list[Record] = []
    for hour in range(24):
        source = found.get(hour, {})
        bucket_sessions = as_int(source, "sessions") if source else 0
        bucket_energy = as_int(source, "energy_mwh") if source else 0
        bucket_revenue = as_int(source, "revenue_cents") if source else 0
        buckets.append({
            "hour": hour, "sessions": bucket_sessions,
            "energy_mwh": bucket_energy, "revenue_cents": bucket_revenue,
            "idle_minutes": as_int(source, "idle_minutes") if source else 0,
            "energy_share_permille": permille_of(bucket_energy, total_energy),
            "average_amount_milli_cents": average_milli(
                bucket_revenue, bucket_sessions) if bucket_sessions else 0})
    peak = max(buckets, key=lambda row: (as_int(row, "energy_mwh"),
                                         -as_int(row, "hour")))
    totals: Record = {
        "sessions": sum(as_int(row, "sessions") for row in buckets),
        "energy_mwh": total_energy,
        "revenue_cents": sum(as_int(row, "revenue_cents") for row in buckets),
        "peak_hour": as_int(peak, "hour") if total_energy else None,
        "peak_energy_mwh": as_int(peak, "energy_mwh")}
    return buckets, totals


def validate_limit(limit: int, maximum: int = 1000) -> None:
    """Refuse a list limit outside 1..maximum instead of clamping it."""
    if not 1 <= limit <= maximum:
        raise ValidationError(
            f"limit must be between 1 and {maximum}", code="bad_limit")


def require_positive_cents(amount_cents: int, label: str = "amount") -> None:
    """Refuse a non-positive money amount instead of clamping it."""
    if amount_cents <= 0:
        raise ValidationError(f"{label} must be positive", code="bad_amount")


def load(conn: sqlite3.Connection, entity_name: str, record_id: int) -> Record:
    return get_record(conn, get_entity(entity_name), record_id)


def _typed(record: Record, name: str, kind: type, label: str) -> object:
    value = record[name]
    if isinstance(value, bool) or not isinstance(value, kind):
        raise StateError(f"record field {name} is not {label}: {value!r}",
                         code="bad_record")
    return value


def as_int(record: Record, name: str) -> int:
    return cast(int, _typed(record, name, int, "an integer"))


def as_opt_int(record: Record, name: str) -> int | None:
    return None if record.get(name) is None else as_int(record, name)


def as_str(record: Record, name: str) -> str:
    return cast(str, _typed(record, name, str, "text"))


def as_opt_str(record: Record, name: str) -> str | None:
    return None if record.get(name) is None else as_str(record, name)


def require_status(record: Record, entity_name: str, allowed: tuple[str, ...], verb: str) -> str:
    status = as_str(record, "status")
    if status not in allowed:
        raise StateError(
            f"cannot {verb} {entity_name} {record['id']} while it is {status}"
            f" (allowed: {', '.join(allowed)})"
        )
    return status


def apply(
    conn: sqlite3.Connection, entity_name: str, record_id: int, actor: str,
    **values: object,
) -> Record:
    """Update a record by entity name with computed field values.

    The domain layer is the one writer allowed to set protected
    fields (amounts, balances, operation timestamps): generic CLI
    writes and JSON import still refuse them in validation. Callers
    pass values they computed, never a user-supplied mapping.
    """
    return update_record(
        conn, get_entity(entity_name), record_id, values,
        actor=actor, allow_protected=True,
    )


def insert(
    conn: sqlite3.Connection, entity_name: str, actor: str,
    *, hidden: bool = False, **values: object,
) -> Record:
    """Create a record by entity name, mirroring :func:`apply`.

    ``hidden`` additionally permits hidden fields (the API-key hash);
    it exists for that one caller and stays explicit at the call site.
    """
    return create_record(
        conn, get_entity(entity_name), values,
        actor=actor, allow_protected=True, allow_hidden=hidden,
    )
