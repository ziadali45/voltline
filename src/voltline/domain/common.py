"""Shared domain helpers: typed record access and status guards."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from datetime import date
from typing import cast

from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.specs import get_entity
from voltline.store import Record, create_record, get_record, update_record

# SQLite strftime('%w') numbers Sunday as 0; reports present Monday first.
WEEKDAY_ORDER = ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                 (4, "thursday"), (5, "friday"), (6, "saturday"),
                 (0, "sunday"))
WEEKDAY_NAMES = tuple(label for _number, label in WEEKDAY_ORDER)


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


def _seeded_rows(source: Iterable[sqlite3.Row], *, key: str,
                 order: Iterable[tuple[str | int, str | int]],
                 ints: tuple[str, ...],
                 texts: tuple[str, ...] = ()) -> list[Record]:
    """Aggregate rows in a declared label order, absent labels zeroed.

    Band, weekday and hour reports all seed their full label set so
    an empty slice reads as zero instead of vanishing; this is that
    seeding in one home. Derived shares and averages stay with the
    caller, computed uniformly over the returned rows so zero rows
    carry the same derived fields as populated ones. A source label
    outside the declared order, or two source rows for one label,
    means the query and the declaration disagree: that fails loudly
    instead of silently dropping or overwriting a slice.
    """
    pairs = list(order)
    declared = {lookup for lookup, _display in pairs}
    found: dict[str | int, sqlite3.Row] = {}
    for row in source:
        lookup: str | int = row[key]
        if lookup not in declared:
            raise StateError(
                f"report row label {lookup!r} is not a declared {key}",
                code="undeclared_report_label")
        if lookup in found:
            raise StateError(
                f"report has two rows for {key} {lookup!r}",
                code="duplicate_report_label")
        found[lookup] = row
    rows: list[Record] = []
    for lookup, display in pairs:
        found_row = found.get(lookup)
        if found_row is None:
            seeded: Record = {key: display}
            seeded.update(dict.fromkeys(ints, 0))
            seeded.update(dict.fromkeys(texts))
            rows.append(seeded)
        else:
            entry = typed_row(found_row, ints=ints)
            entry[key] = display
            for name in texts:
                value = found_row[name]
                entry[name] = None if value is None else str(value)
            rows.append(entry)
    return rows


def band_rows(source: Iterable[sqlite3.Row], *, key: str,
              labels: tuple[str, ...], ints: tuple[str, ...],
              texts: tuple[str, ...] = ()) -> list[Record]:
    """Rows for a declared band/status label set, in label order.

    ``texts`` names nullable text columns carried through as-is
    (None on seeded zero rows), for earliest/latest stamps a band
    reports beside its counts.
    """
    return _seeded_rows(source, key=key, ints=ints, texts=texts,
                        order=((label, label) for label in labels))


def weekday_rows(source: Iterable[sqlite3.Row], *,
                 ints: tuple[str, ...],
                 texts: tuple[str, ...] = ()) -> list[Record]:
    """Rows keyed by SQLite %w weekday number, presented Monday first."""
    return _seeded_rows(source, key="weekday", ints=ints, texts=texts,
                        order=WEEKDAY_ORDER)


def hour_rows(source: Iterable[sqlite3.Row], *, key: str,
              ints: tuple[str, ...],
              texts: tuple[str, ...] = ()) -> list[Record]:
    """Rows for every hour 0-23 under ``key``, absent hours zeroed."""
    return _seeded_rows(source, key=key, ints=ints, texts=texts,
                        order=((hour, hour) for hour in range(24)))


def label_rows(source: Iterable[sqlite3.Row], *, ints: tuple[str, ...],
               strs: tuple[str, ...]) -> list[Record]:
    """Free-label aggregate rows (vendor, city, model) as typed records.

    Unlike band rows there is no declared label set to seed: the
    labels are whatever the data holds, in the query's order.
    """
    return [typed_row(row, ints=ints, strs=strs) for row in source]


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



def bump(record: Record, field: str, amount: int = 1) -> None:
    """Add amount to an integer record field in place.

    Aggregation loops seed zeroed entries then bump counters and
    money totals; this is that read-add-write in one home instead
    of an as_int round-trip spelled out at every site.
    """
    record[field] = as_int(record, field) + amount


def totals_of(entries: Iterable[Record], fields: tuple[str, ...]) -> Record:
    """Column totals over report entries, keyed by field name.

    Return dicts spell their totals as one sum per field; this is
    that block in one home, splatted into the report mapping.
    """
    rows = list(entries)
    return {field: sum(as_int(row, field) for row in rows) for field in fields}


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
