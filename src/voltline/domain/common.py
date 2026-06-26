"""Shared domain helpers: typed record access and status guards."""

from __future__ import annotations

import sqlite3
from collections.abc import Collection, Iterable
from datetime import date, timedelta
from typing import TypeVar, cast

from voltline.errors import NegativeAnswerError, StateError, ValidationError
from voltline.money import average_milli_or_zero, average_or_zero, round_ratio
from voltline.queries import due_ids
from voltline.specs import get_entity
from voltline.store import (
    Record,
    bulk_update,
    create_record,
    get_record,
    transaction,
    update_record,
)
from voltline.timeutil import period_bounds, require_period

# SQLite strftime('%w') numbers Sunday as 0; reports present Monday first.
WEEKDAY_ORDER = ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                 (4, "thursday"), (5, "friday"), (6, "saturday"),
                 (0, "sunday"))
WEEKDAY_NAMES = tuple(label for _number, label in WEEKDAY_ORDER)

# Band label sets shared by reports whose SQL CASE spells the same
# thresholds; the labels live here so seeding and presentation
# cannot drift apart. Status/standard label sets live with their
# entity specs (specs_*.py) and are imported from there.
CREDIT_BANDS = ("zero", "under_50", "50_to_199", "200_plus")
BALANCE_BANDS = ("settled", "under_10", "10_to_99", "100_plus")
POWER_BANDS = ("under_22kw", "22_to_49kw", "50_to_149kw", "150_plus_kw")
GRID_BANDS = ("under_200kw", "200_to_499kw", "500_to_999kw", "1000_plus_kw")
DAY_PARTS = ("night", "morning", "afternoon", "evening")
CABLE_BANDS = ("unknown", "under_5m", "5_to_9m", "10_plus_m")
DUE_BANDS = ("overdue_by_date", "due_within_14", "later", "closed",
             "no_due_date")
SCOPE_BANDS = ("admin", "write", "read_only")
TAX_BANDS = ("no_tax", "under_10pct", "10_to_24pct", "25_plus_pct")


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


def checked_period(period_start: date, period_end: date) -> list[str]:
    """Validate a report period and return its echo pair together.

    Hand-written period reports guarded the window at the top and
    rebuilt the echo at the return; deriving both from one call
    means the echoed period is the validated one by construction.
    """
    require_period(period_start, period_end)
    return period_pair(period_start, period_end)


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


def grouped_counts(rows: Iterable[sqlite3.Row],
                   key: str = "status") -> dict[str, int]:
    """Status tallies from grouped SQL rows carrying an n count."""
    return {str(row[key]): int(row["n"]) for row in rows}


def require_choice(value: str, choices: Collection[str],
                   label: str, *, code: str) -> str:
    """The value when it is a declared choice, else a typed error."""
    if value not in choices:
        raise ValidationError(f"unknown {label} {value!r}", code=code)
    return value


def rows_total(rows: Iterable[sqlite3.Row]) -> int:
    """Total count across grouped rows carrying an n count."""
    return sum(int(row["n"]) for row in rows)


def rows_share(rows: Iterable[sqlite3.Row], key: str,
               value: str) -> int:
    """Count in grouped rows whose key equals value."""
    return sum(int(row["n"]) for row in rows if row[key] == value)


def rows_sum(rows: Iterable[sqlite3.Row], column: str) -> int:
    """Sum of a measure column across grouped rows."""
    return sum(int(row[column]) for row in rows)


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


# One derived row field: (field, kind, numerator, denominator).
# Kinds: "share" permille of the numerator over the denominator's
# column total, "permille" row over row, "avg_milli"/"avg" rounded
# averages (empty slice reads zero), "diff" numerator minus
# denominator. Declaring these as data keeps every report's derived
# arithmetic in this one home instead of a copied loop per report.
Derived = tuple[str, str, str, str]

# Derived metrics dozens of reports share verbatim. Naming them
# here means a field name or denominator cannot drift between
# two reports that claim to show the same number; a report that
# needs a different denominator declares its own tuple instead.
SESSION_SHARE: Derived = ("session_share_permille", "share",
                          "sessions", "sessions")
SESSION_AMOUNT_AVERAGE: Derived = ("average_amount_milli_cents", "avg_milli",
                                   "amount_cents", "sessions")
SESSION_ENERGY_AVERAGE: Derived = ("average_energy_milli_mwh", "avg_milli",
                                   "energy_mwh", "sessions")
SESSIONS_PER_CUSTOMER: Derived = ("sessions_per_customer_milli", "avg_milli",
                                  "sessions", "customers")
NO_SHOW_RATE: Derived = ("no_show_permille", "permille",
                         "no_show", "reservations")
RESERVATION_COMPLETION: Derived = ("completion_permille", "permille",
                                   "completed", "reservations")
COLLECTION_RATE: Derived = ("collection_permille", "permille",
                            "paid_cents", "total_cents")
SEVERE_FAULT_RATE: Derived = ("severe_permille", "permille",
                              "severe", "faults")
OPEN_FAULT_RATE: Derived = ("open_permille", "permille",
                            "open_faults", "faults")
NOTIFICATION_SENT_RATE: Derived = ("sent_permille", "permille",
                                   "sent", "notifications")
NOTIFICATION_FAILURE_RATE: Derived = ("failure_permille", "permille",
                                      "failed", "notifications")


def _derive(rows: list[Record], derived: tuple[Derived, ...]) -> None:
    column_totals = {
        denominator: sum(as_int(row, denominator) for row in rows)
        for _field, kind, _num, denominator in derived if kind == "share"
    }
    for row in rows:
        for field, kind, numerator, denominator in derived:
            top = as_int(row, numerator)
            bottom = as_int(row, denominator)
            if kind == "share":
                row[field] = permille_of(top, column_totals[denominator])
            elif kind == "permille":
                row[field] = permille_of(top, bottom)
            elif kind == "avg_milli":
                row[field] = average_milli_or_zero(top, bottom)
            elif kind == "avg":
                row[field] = average_or_zero(top, bottom)
            elif kind == "diff":
                row[field] = top - bottom
            else:
                raise StateError(f"unknown derived kind {kind!r}",
                                 code="unknown_derived_kind")


def _finish(rows: list[Record], *, rows_key: str,
            derived: tuple[Derived, ...], totals: tuple[str, ...],
            period: tuple[date, date] | None,
            today: date | None,
            drop: tuple[str, ...] = ()) -> Record:
    _derive(rows, derived)
    # Intermediate aggregates (a total only an average needed) are
    # declared in drop so they derive, then leave the row.
    for row in rows:
        for field in drop:
            del row[field]
    report: Record = {}
    if period is not None:
        report["period"] = period_pair(period[0], period[1])
    if today is not None:
        report["today"] = today.isoformat()
    report[rows_key] = rows
    report.update(totals_of(rows, totals))
    return report


def band_report(conn: sqlite3.Connection, sql: str,
                params: tuple[object, ...] = (), *, rows_key: str,
                key: str, labels: tuple[str, ...],
                ints: tuple[str, ...], texts: tuple[str, ...] = (),
                derived: tuple[Derived, ...] = (), totals: tuple[str, ...] = (),
                period: tuple[date, date] | None = None, today: date | None = None,
                drop: tuple[str, ...] = ()) -> Record:
    """One band/status report: query, seed labels, derive, total.

    The SQL stays with the report that owns its meaning; everything
    after the query — zero-seeded rows in label order, derived
    shares/averages over seeded rows, column totals, the period or
    today echo — is this one home.
    """
    source = conn.execute(sql, params).fetchall()
    rows = band_rows(source, key=key, labels=labels, ints=ints,
                     texts=texts)
    return _finish(rows, rows_key=rows_key, derived=derived,
                   totals=totals, period=period, today=today, drop=drop)


def label_report(conn: sqlite3.Connection, sql: str,
                 params: tuple[object, ...] = (), *, rows_key: str,
                 ints: tuple[str, ...], strs: tuple[str, ...],
                 derived: tuple[Derived, ...] = (), totals: tuple[str, ...] = (),
                 period: tuple[date, date] | None = None, today: date | None = None,
                 drop: tuple[str, ...] = ()) -> Record:
    """One free-label report: query, type rows, derive, total."""
    source = conn.execute(sql, params).fetchall()
    rows = label_rows(source, ints=ints, strs=strs)
    return _finish(rows, rows_key=rows_key, derived=derived,
                   totals=totals, period=period, today=today, drop=drop)


def period_bands(conn: sqlite3.Connection, sql: str, start: date,
                       end: date, *, rows_key: str, key: str,
                       labels: tuple[str, ...], ints: tuple[str, ...],
                       texts: tuple[str, ...] = (),
                       derived: tuple[Derived, ...] = (), totals: tuple[str, ...] = (),
                       drop: tuple[str, ...] = ()) -> Record:
    """A band report over a period: bounds bound, period echoed.

    Period reports spelled ``period_bounds(start, end)`` for the
    query and ``period=(start, end)`` for the echo at every call
    site; the two must agree, so they are derived from the same
    start/end pair here instead of restated per report.
    """
    return band_report(conn, sql, period_bounds(start, end), rows_key=rows_key,
                       key=key, labels=labels, ints=ints, texts=texts,
                       derived=derived, totals=totals, period=(start, end),
                       drop=drop)


def period_labels(conn: sqlite3.Connection, sql: str, start: date,
                        end: date, *, rows_key: str, ints: tuple[str, ...],
                        strs: tuple[str, ...],
                        derived: tuple[Derived, ...] = (), totals: tuple[str, ...] = (),
                        drop: tuple[str, ...] = ()) -> Record:
    """A free-label report over a period; see period_bands."""
    return label_report(conn, sql, period_bounds(start, end), rows_key=rows_key,
                        ints=ints, strs=strs, derived=derived, totals=totals,
                        period=(start, end), drop=drop)


def validate_limit(limit: int, maximum: int = 1000) -> None:
    """Refuse a list limit outside 1..maximum instead of clamping it."""
    if not 1 <= limit <= maximum:
        raise ValidationError(
            f"limit must be between 1 and {maximum}", code="bad_limit")


_DateLike = TypeVar("_DateLike", bound=date)


def horizon_after(start: _DateLike, within_days: int) -> _DateLike:
    """The date ``within_days`` after ``start``, refusing negatives.

    Due-soon listings all guard the window then add it; doing both
    here keeps the refusal identical wherever a horizon is asked.
    """
    if within_days < 0:
        raise ValidationError("within_days must not be negative",
                              code="bad_within_days")
    return start + timedelta(days=within_days)


def horizon_window(today: date, within_days: int) -> dict[str, object]:
    """The echo every due-soon listing opens with: day and window."""
    return {"today": today.isoformat(), "within_days": within_days}


def require_text(value: str, message: str, *, code: str) -> str:
    """The stripped text, refusing blank input with a typed error.

    Domain verbs that record a reason, summary or identifier all
    guard it the same way; returning the stripped value means the
    stored text is the validated text, not a second strip at the
    insert site that could drift from the guard.
    """
    stripped = value.strip()
    if not stripped:
        raise ValidationError(message, code=code)
    return stripped


def refuse_if_exists(conn: sqlite3.Connection, sql: str,
                     params: tuple[object, ...], message: str, *,
                     code: str,
                     error: type[NegativeAnswerError] = StateError) -> None:
    """Refuse when a uniqueness/overlap probe finds a row.

    ``message`` may carry ``{id}`` for the offending row, so
    the refusal names what it collided with. The probe SQL is
    a literal at each call site with bound parameters; only
    the fetch-and-refuse shape is shared.
    """
    row = conn.execute(sql, params).fetchone()
    if row is not None:
        raise error(message.format(id=int(row["id"])), code=code)


def require_positive_cents(amount_cents: int, label: str = "amount") -> None:
    """Refuse a non-positive money amount instead of clamping it."""
    if amount_cents <= 0:
        raise ValidationError(f"{label} must be positive", code="bad_amount")


def require_non_negative(value: int, message: str, *, code: str) -> int:
    """The value when not negative, else the family's typed refusal."""
    if value < 0:
        raise ValidationError(message, code=code)
    return value


def require_score(score: int, message: str, *, code: str) -> int:
    """A 0..100 score, refusing outside instead of clamping it."""
    if not 0 <= score <= 100:
        raise ValidationError(message, code=code)
    return score


def require_window(starts_on: date, ends_on: date, message: str,
                   *, code: str, strict: bool = False) -> None:
    """Refuse a window ending before it starts (or on it, if strict)."""
    if ends_on < starts_on or (strict and ends_on == starts_on):
        raise ValidationError(message, code=code)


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


def status_message(verb: str, entity_name: str, record_id: object,
                   allowed: tuple[str, ...]) -> str:
    """The canonical status-refusal wording, ``{status}`` unfilled.

    Every family refusal reads ``cannot <verb> <entity> <id> while
    it is <status> (allowed: ...)``; the verb phrase is the only
    part a call site owns, so the template lives here once and the
    guard that knows the actual status fills it in.
    """
    return (f"cannot {verb} {entity_name} {record_id} while it is"
            f" {{status}} (allowed: {', '.join(allowed)})")


def require_status(record: Record, entity_name: str, allowed: tuple[str, ...], verb: str) -> str:
    status = as_str(record, "status")
    if status not in allowed:
        raise StateError(
            status_message(verb, entity_name, record["id"], allowed).format(status=status)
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


def apply_many(conn: sqlite3.Connection, entity_name: str,
               record_ids: list[int], actor: str,
               **values: object) -> list[int]:
    """Apply one update to many records set-wise (see bulk_update)."""
    return bulk_update(conn, get_entity(entity_name), record_ids,
                       values, actor=actor, allow_protected=True)


def insert(
    conn: sqlite3.Connection, entity_name: str, actor: str,
    *, hidden: bool = False, **values: object,
) -> Record:
    """Create a record by entity name, mirroring :func:`apply`.

    ``hidden`` additionally permits hidden fields (the API-key hash);
    it exists for that one caller and stays explicit at the call site.
    """
    return insert_fields(conn, entity_name, actor, values, hidden=hidden)


def insert_fields(
    conn: sqlite3.Connection, entity_name: str, actor: str,
    values: dict[str, object], *, hidden: bool = False,
) -> Record:
    """Create a record from a built field mapping; see :func:`insert`.

    Callers that assemble fields programmatically (the family
    engine sets the parent reference itself) pass the mapping
    whole instead of splatting it past the ``hidden`` flag.
    """
    return create_record(
        conn, get_entity(entity_name), values,
        actor=actor, allow_protected=True, allow_hidden=hidden,
    )


def transition(conn: sqlite3.Connection, entity_name: str, record_id: int, *,
               actor: str, allowed: tuple[str, ...], target: str, verb: str,
               **values: object) -> Record:
    """Move one record to ``target`` if its status allows ``verb``.

    The load-check-apply shape every lifecycle verb spelled out, in
    one home: the status guard and the write share one transaction,
    and ``values`` carry the stamps/amounts the transition records
    beside the new status. Callers with side effects wrap this in
    their own transaction (nested calls join it) so the whole move
    still commits or rolls back together.
    """
    with transaction(conn):
        current = load(conn, entity_name, record_id)
        require_status(current, entity_name, allowed, verb)
        return apply(conn, entity_name, record_id, actor, status=target, **values)


def sweep_due(conn: sqlite3.Connection, entity_name: str, *, actor: str,
              date_field: str, before: date,
              from_statuses: tuple[str, ...], target: str) -> list[int]:
    """Move every record past its date to ``target``; returns ids.

    Date sweeps share this shape: select ids whose date field is
    before the anchor in one query, then move them set-wise with
    one update and batched audit rows in one transaction.
    """
    entity = get_entity(entity_name)
    if entity.field(date_field) is None:
        raise ValidationError(f"{entity_name} has no {date_field}",
                              code="bad_sweep_field")
    with transaction(conn):
        ids = due_ids(conn, entity, date_field=date_field,
                      before=before.isoformat(),
                      from_statuses=from_statuses)
        return bulk_update(conn, entity, ids, {"status": target},
                           actor=actor, allow_protected=True)
