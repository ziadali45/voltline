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
from collections.abc import Iterable
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert_fields,
    load,
    permille_of,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.queries import grouped_rows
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
                  child_count_key: str,
                  child_sums: tuple[tuple[str, str], ...] = (),
                  child_share: tuple[str, str] | None = None) -> Record:
    """Parent status mix beside child events in a period.

    Parents are tallied by status over all time (the estate as it
    stands); children are tallied by ``child_group`` inside the
    validated period on ``child_date``. ``child_sums`` names
    (output key, column) money/quantity totals over the period's
    children; ``child_share`` names one (output key, group value)
    count, e.g. failures among examinations. An empty estate reads
    zero permille rather than dividing by zero.
    """
    period = checked_period(start, end)
    parents = grouped_rows(conn, parent_entity, "status")
    children = grouped_rows(
        conn, child_entity, child_group, date_field=child_date,
        period=period, sums=tuple(column for _key, column in child_sums))
    total = rows_total(parents)
    report: Record = {
        "period": period, count_key: total,
        permille_key: permille_of(
            rows_share(parents, "status", good_status), total),
        child_count_key: rows_total(children),
    }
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
