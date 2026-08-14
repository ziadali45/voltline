"""Shared register/event/report engine for operational families.

Most operational families share one shape: a record registered
under a parent (a site, a charge point, a customer), child events
recorded against it that move the parent's status or dates, and a
period report pairing the parent's status mix with the child
events in the window. Each family keeps its typed signatures,
choice/text validation and field meanings; the transaction
boundary, parent load, child insert, parent update and grouped
report arithmetic live here once, so they cannot drift between
families.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import TypeVar

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    horizon_after,
    horizon_window,
    insert_fields,
    load,
    period_pair,
    permille_of,
    rows_share,
    rows_sum,
    rows_total,
    status_message,
)
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.queries import due_rows, find_row, grouped_rows
from voltline.specs import get_entity
from voltline.store import Record, transaction


def create_child(conn: sqlite3.Connection, actor: str, entity: str,
                 parent_entity: str, parent_id: int, parent_field: str,
                 parent_updates: dict[str, object] | None = None,
                 **values: object) -> Record:
    """Create ``entity`` under a loaded parent, in one transaction.

    The parent must exist (a missing parent is a typed refusal,
    never an orphan row); ``parent_field`` is set from the loaded
    parent, not trusted from the caller. ``parent_updates`` are
    applied to the parent in the same transaction after the child
    insert, so an event and the status/date move it causes commit
    or roll back together.
    """
    with transaction(conn):
        parent = load(conn, parent_entity, parent_id)
        fields: dict[str, object] = {parent_field: as_int(parent, "id")}
        fields.update(values)
        child = insert_fields(conn, entity, actor, fields)
        if parent_updates:
            apply(conn, parent_entity, parent_id, actor, **parent_updates)
        return child


def family_report(conn: sqlite3.Connection, start: date, end: date,
                  parent_entity: str, child_entity: str, *,
                  child_group: str, child_date: str, count_key: str,
                  good_status: str, permille_key: str,
                  child_count_key: str | None = None,
                  child_sums: tuple[tuple[str, str], ...] = (),
                  child_share: tuple[str, str] | None = None,
                  parent_sums: tuple[tuple[str, str], ...] = ()) -> Record:
    """Parent status mix beside child events in a period.

    Parents are tallied by status over all time (the estate as it
    stands); children are tallied by ``child_group`` inside the
    validated period on ``child_date``. ``child_sums`` names
    (output key, column) money/quantity totals over the period's
    children; ``parent_sums`` totals estate columns (bays covered,
    kerb length); ``child_share`` names one (output key, group value)
    count, e.g. failures among examinations. An empty estate reads
    zero permille rather than dividing by zero.
    """
    period = checked_period(start, end)
    parents = grouped_rows(conn, parent_entity, "status",
                           sums=tuple(column for _key, column in parent_sums))
    children = grouped_rows(
        conn, child_entity, child_group, date_field=child_date,
        period=period, sums=tuple(column for _key, column in child_sums))
    total = rows_total(parents)
    report: Record = {
        "period": period, count_key: total,
        permille_key: permille_of(
            rows_share(parents, "status", good_status), total),
    }
    if child_count_key is not None:
        report[child_count_key] = rows_total(children)
    for key, column in parent_sums:
        report[key] = rows_sum(parents, column)
    for key, column in child_sums:
        report[key] = rows_sum(children, column)
    if child_share is not None:
        share_key, share_value = child_share
        report[share_key] = rows_share(children, child_group, share_value)
    return report


def tally_grouped(rows: Iterable[sqlite3.Row], key: str) -> dict[str, int]:
    """Accumulated counts by ``key`` over grouped rows carrying n.

    Unlike a plain dict build, rows sharing a key (a report grouped
    by status and severity, tallied by status alone) add up instead
    of overwriting each other.
    """
    tally: dict[str, int] = {}
    for row in rows:
        label = str(row[key])
        tally[label] = tally.get(label, 0) + int(row["n"])
    return tally


def _guarded_status(record: Record, statuses: tuple[str, ...], message: str,
                    code: str, *, forbidden: bool) -> str:
    status = str(record["status"])
    if (status in statuses) == forbidden:
        raise StateError(message.format(status=status, id=record["id"]), code=code)
    return status


def guard_status(record: Record, allowed: tuple[str, ...], message: str, *, code: str) -> str:
    """The record's status when allowed, else the family's refusal.

    ``message`` may carry ``{status}`` and ``{id}``; the wording and
    stable code stay with the family, the check lives here so a
    lifecycle guard cannot drift into a silent pass.
    """
    return _guarded_status(record, allowed, message, code, forbidden=False)


def refuse_status(record: Record, forbidden: tuple[str, ...], message: str, *, code: str) -> str:
    """The record's status unless it is a closed/forbidden one."""
    return _guarded_status(record, forbidden, message, code, forbidden=True)


def load_in_status(conn: sqlite3.Connection, entity: str, record_id: int,
                   allowed: tuple[str, ...], message: str = "", *,
                   code: str = "invalid_state", verb: str = "") -> Record:
    """Load a record and guard its status in one step; see guard_status.

    With ``verb`` the canonical status message is derived from the
    entity, id and allowed tuple already in the call; an explicit
    ``message`` remains for refusals whose wording differs.
    """
    record = load(conn, entity, record_id)
    guard_status(record, allowed,
                 message or status_message(verb, entity, record_id, allowed),
                 code=code)
    return record


def load_not_status(conn: sqlite3.Connection, entity: str, record_id: int,
                    forbidden: tuple[str, ...], message: str, *, code: str) -> Record:
    """Load a record refusing closed statuses; see refuse_status."""
    record = load(conn, entity, record_id)
    refuse_status(record, forbidden, message, code=code)
    return record


def refuse_when(condition: bool, message: str, *, code: str,
                error: type[VoltlineError] = StateError) -> None:
    """Refuse with the family's wording/code when ``condition`` holds.

    Budget ceilings, outstanding gates and spent-money checks all
    share this shape; the condition and message stay with the
    family, the typed refusal lives here.
    """
    if condition:
        raise error(message, code=code)


def refuse_invalid(condition: bool, message: str, *, code: str) -> None:
    """Refuse unusable input: ``refuse_when`` as a ValidationError.

    Date-order, amount and window guards are input faults (exit 2),
    not state conflicts; naming that once stops every family
    spelling out the error class beside its code.
    """
    refuse_when(condition, message, code=code, error=ValidationError)


_RowT = TypeVar("_RowT")


def require_row(row: _RowT | None, message: str, *, code: str) -> _RowT:
    """The probed row, refusing when the probe found nothing."""
    if row is None:
        raise StateError(message, code=code)
    return row


def move_record(conn: sqlite3.Connection, entity: str, record_id: int,
                actor: str, allowed: tuple[str, ...], target: str,
                message: str = "", *, code: str = "invalid_state",
                verb: str = "", **values: object) -> Record:
    """Move one record to ``target`` under the family's status guard.

    Load, guard and write share one transaction; ``values`` carry
    the stamps the move records beside the new status.
    """
    with transaction(conn):
        load_in_status(conn, entity, record_id, allowed, message,
                       code=code, verb=verb)
        return apply(conn, entity, record_id, actor, status=target, **values)


def due_listing(conn: sqlite3.Connection, today: date, within_days: int,
                entity: str, *, statuses: tuple[str, ...], date_field: str,
                count_key: str, rows_key: str,
                extra_counts: tuple[tuple[str, str, str], ...] = (),
                priority: tuple[str, str] | None = None) -> Record:
    """Open records due within the horizon, soonest first.

    ``priority`` names one (field, value) slice sorted first (a
    blocking barrier before merely open ones); ``extra_counts``
    names (output key, field, value) tallies over the listed rows.
    The horizon guard and echo are the shared ones, so a negative
    window refuses identically everywhere.
    """
    window = horizon_window(today, within_days)
    horizon = horizon_after(today, within_days).isoformat()
    spec = get_entity(entity)
    for _key, field, _value in extra_counts:
        if spec.field(field) is None:
            raise ValidationError(f"{entity} has no field {field!r}",
                                  code="bad_filter")
    rows = due_rows(conn, entity, statuses=statuses, date_field=date_field,
                    horizon=horizon, priority=priority)
    listing: Record = {count_key: len(rows), **window}
    for key, field, value in extra_counts:
        listing[key] = sum(1 for row in rows if row[field] == value)
    listing[rows_key] = [dict(row) for row in rows]
    return listing


def require_unique(conn: sqlite3.Connection, entity: str, message: str, *,
                   code: str, **filters: object) -> None:
    """Refuse when a row already matches ``filters``.

    Tracking codes, pack codes and live-move probes all spelled
    out select-then-refuse; the probe and typed refusal live here,
    the wording and stable code stay with the family. Callers run
    it inside their transaction so probe and insert commit together.
    """
    refuse_when(find_row(conn, entity, **filters) is not None, message, code=code)


def grouped_sum(rows: Iterable[sqlite3.Row], key: str, value: str, column: str) -> int:
    """Sum ``column`` over grouped rows whose ``key`` equals ``value``.

    Revenue from done bookings, fees from completed swaps: reports
    repeatedly filtered grouped rows to one status then summed a
    measure; that arithmetic lives here once.
    """
    return sum(int(row[column]) for row in rows if row[key] == value)


def _trend_int(value: object) -> int | None:
    """The integer a report metric carries, or None for other shapes.

    Booleans are refused as metrics: a flag flipping is not a count
    moving, and ``isinstance(True, int)`` would otherwise report it
    as one.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def period_trend(conn: sqlite3.Connection, start: date, end: date,
                 report: Callable[[sqlite3.Connection, date, date], Record]) -> Record:
    """A family report beside the equal-length period before it.

    Every integer metric the report returns gains ``_current``,
    ``_previous`` and ``_delta`` siblings; nested tallies (a status
    mix) gain one delta per label, seeded from either period so a
    label that appears or vanishes still moves. The previous window
    is the same number of days ending the day before ``start``, so
    a 31-day December compares against 31 days of November, never
    a calendar month of a different length. ``metrics_up``,
    ``metrics_down`` and ``metrics_flat`` count the top-level
    integer metrics by direction; whether up is good stays with
    the family, whose metrics mix counts, costs and permilles.
    """
    period = checked_period(start, end)
    span_days = (end - start).days + 1
    previous_end = start - timedelta(days=1)
    previous_start = previous_end - timedelta(days=span_days - 1)
    current = report(conn, start, end)
    previous = report(conn, previous_start, previous_end)
    trend: Record = {
        "period": period,
        "previous_period": period_pair(previous_start, previous_end),
        "period_days": span_days,
    }
    up = down = flat = 0
    for key, value in current.items():
        if key in ("period", "previous_period"):
            continue
        metric = _trend_int(value)
        if metric is not None:
            before = _trend_int(previous.get(key)) or 0
            trend[f"{key}_current"] = metric
            trend[f"{key}_previous"] = before
            trend[f"{key}_delta"] = metric - before
            if metric > before:
                up += 1
            elif metric < before:
                down += 1
            else:
                flat += 1
            continue
        if isinstance(value, dict):
            before_map = previous.get(key)
            labels = set(value) | (set(before_map) if isinstance(before_map, dict) else set())
            for label in sorted(labels, key=str):
                now_count = _trend_int(value.get(label)) or 0
                was_count = (_trend_int(before_map.get(label)) or 0
                             if isinstance(before_map, dict) else 0)
                trend[f"{key}_{label}_delta"] = now_count - was_count
    trend["metrics_up"] = up
    trend["metrics_down"] = down
    trend["metrics_flat"] = flat
    return trend
