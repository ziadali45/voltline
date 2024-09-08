"""Declarative split reports: one SQL shape, declared per report.

A split report groups one entity's records by a status, band,
month, weekday, age or joined label and carries a record count
plus declared measures (sums, distinct counts, counts of one
value). That shape used to be spelled out as hand-written SQL in
every report, with a generated table alias per function; the
reports now declare entity, grouping and measures as data and
this module owns the query.

Identifiers cannot be bound parameters, so every table and column
named here is checked against the entity specs before it reaches
SQL text, and output names must be plain identifiers. Every value
— band thresholds and labels, counted values, period bounds — is
a bound parameter. A declaration that names a column the entity
does not have, a join the entity cannot make, or a total that is
not a measure fails loudly instead of producing a wrong report.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import date
from typing import Literal

from voltline.domain.common import (
    DAY_PARTS,
    WEEKDAY_NAMES,
    WEEKDAY_ORDER,
    band_report,
    label_report,
)
from voltline.errors import StateError, ValidationError
from voltline.schema import ident
from voltline.spec import Entity
from voltline.specs import BY_NAME
from voltline.store import Record
from voltline.timeutil import period_bounds

# Age bands shared by every *_age_band_split: a record's age in
# whole days at the report date. One home so the bands cannot
# drift between entities.
AGE_BANDS: tuple[tuple[int, str], ...] = (
    (7, "under_7d"), (30, "7_to_29d"), (90, "30_to_89d"))
AGE_BAND_OVERFLOW = "90_plus_d"

# Day parts by local hour of a timestamp column, matching the
# DAY_PARTS labels the cross reports seed.
DAY_PART_BANDS: tuple[tuple[int, str], ...] = (
    (6, "night"), (12, "morning"), (18, "afternoon"))
DAY_PART_OVERFLOW = "evening"

# A grouping: by a column of the entity, by a column of a joined
# entity (through the entity's <joined>_id reference), by numeric
# bands over a column, or by the month/weekday/age of a date
# column. Band thresholds pair an exclusive upper bound with its
# label; the final string labels everything at or above the last
# threshold.
ColumnGroup = tuple[Literal["column"], str]
JoinedGroup = tuple[Literal["joined"], str, str]
BandGroup = tuple[Literal["band"], str, tuple[tuple[int, str], ...], str]
MonthGroup = tuple[Literal["month"], str]
WeekdayGroup = tuple[Literal["weekday"], str]
AgeGroup = tuple[Literal["age"], str]
DayPartGroup = tuple[Literal["day_part"], str]
Group = (ColumnGroup | JoinedGroup | BandGroup | MonthGroup | WeekdayGroup
         | AgeGroup | DayPartGroup)

# A measure beside the record count: a column sum, a distinct
# count of a column, or a count of rows where a column holds one
# value. The last string is the output field name.
SumMeasure = tuple[Literal["sum"], str, str]
DistinctMeasure = tuple[Literal["distinct"], str, str]
CountIfMeasure = tuple[Literal["count_if"], str, str, str]
Measure = SumMeasure | DistinctMeasure | CountIfMeasure

_OUTPUT_NAME = re.compile(r"^[a-z][a-z0-9_]*$")
_SYSTEM_COLUMNS = frozenset({"id", "created_at", "updated_at"})
_MAX_MONTHS = 120


def month_labels(start: date, end: date) -> tuple[str, ...]:
    """YYYY-MM label of every month intersecting [start, end].

    Month reports seed one row per month in the requested period,
    so the labels come from the period itself — a fixed label set
    would report the wrong months, or fail on data outside it.
    Spans over ten years are refused rather than seeding an
    unbounded row set.
    """
    if end < start:
        raise ValidationError("period end is before period start", code="bad_period")
    count = (end.year - start.year) * 12 + end.month - start.month + 1
    if count > _MAX_MONTHS:
        raise ValidationError(
            f"month report spans {count} months (maximum {_MAX_MONTHS})",
            code="bad_period")
    labels = []
    year, month = start.year, start.month
    for _ in range(count):
        labels.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return tuple(labels)


def _entity(name: str) -> Entity:
    entity = BY_NAME.get(name)
    if entity is None:
        raise StateError(f"split report names unknown entity {name!r}",
                         code="bad_report_spec")
    return entity


def _column(entity: Entity, name: str) -> str:
    if name not in _SYSTEM_COLUMNS and entity.field(name) is None:
        raise StateError(
            f"split report names column {name!r} that {entity.name} does not have",
            code="bad_report_spec")
    return ident(name)


def _output_name(name: str) -> str:
    if not _OUTPUT_NAME.match(name):
        raise StateError(f"split report output name {name!r} is not an identifier",
                         code="bad_report_spec")
    return f'"{name}"'


def _band_case(column_sql: str, bands: tuple[tuple[int, str], ...],
               overflow: str, *, age_on: str | None = None,
               ) -> tuple[str, list[object]]:
    thresholds = [bound for bound, _label in bands]
    if not bands or thresholds != sorted(set(thresholds)):
        raise StateError("split report band thresholds must strictly increase",
                         code="bad_report_spec")
    value = f"julianday(?) - julianday({column_sql})" if age_on else column_sql
    parts: list[str] = []
    params: list[object] = []
    for bound, label in bands:
        parts.append(f"WHEN {value} < ? THEN ?")
        if age_on:
            params.append(age_on)
        params.extend((bound, label))
    parts.append("ELSE ?")
    params.append(overflow)
    return f"CASE {' '.join(parts)} END", params


def _group_sql(entity: Entity, group: Group, *, period: tuple[date, date] | None,
               today: date | None,
               ) -> tuple[str, str, list[object], tuple[str, ...] | None]:
    """Group expression, join clause, parameters and seeded labels.

    Labels are None only for a free-label column/joined grouping,
    where the caller declares the seeded set or leaves the report
    unseeded; band, month, weekday and age labels derive from the
    grouping itself so declaration and seeding cannot disagree.
    """
    match group:
        case ("column", column):
            return f"r.{_column(entity, column)}", "", [], None
        case ("joined", joined_name, column):
            joined = _entity(joined_name)
            join = (f" JOIN {ident(joined.table)} j "
                    f"ON j.{ident('id')} = r.{_column(entity, f'{joined.name}_id')}")
            return f"j.{_column(joined, column)}", join, [], None
        case ("band", column, bands, overflow):
            expr, params = _band_case(f"r.{_column(entity, column)}", bands, overflow)
            labels = (*(label for _bound, label in bands), overflow)
            return expr, "", params, labels
        case ("month", column):
            if period is None:
                raise StateError("month split report needs a period",
                                 code="bad_report_spec")
            expr = f"strftime('%Y-%m', r.{_column(entity, column)})"
            return expr, "", [], month_labels(period[0], period[1])
        case ("weekday", column):
            cases = " ".join("WHEN ? THEN ?" for _number, _label in WEEKDAY_ORDER)
            weekday_params: list[object] = []
            for number, label in WEEKDAY_ORDER:
                weekday_params.extend((str(number), label))
            expr = f"CASE strftime('%w', r.{_column(entity, column)}) {cases} END"
            return expr, "", weekday_params, WEEKDAY_NAMES
        case ("day_part", column):
            hour = f"CAST(strftime('%H', r.{_column(entity, column)}) AS INTEGER)"
            expr, day_params = _band_case(hour, DAY_PART_BANDS, DAY_PART_OVERFLOW)
            return expr, "", day_params, DAY_PARTS
        case ("age", column):
            if today is None:
                raise StateError("age split report needs a report date",
                                 code="bad_report_spec")
            expr, age_params = _band_case(
                f"r.{_column(entity, column)}", AGE_BANDS, AGE_BAND_OVERFLOW,
                age_on=today.isoformat())
            labels = (*(label for _bound, label in AGE_BANDS), AGE_BAND_OVERFLOW)
            return expr, "", age_params, labels
        case _:
            raise StateError(f"unknown split grouping {group!r}",
                             code="bad_report_spec")


def _measure_sql(entity: Entity, measure: Measure) -> tuple[str, list[object], str]:
    match measure:
        case ("count_if", column, value, name):
            sql = (f"COALESCE(SUM(r.{_column(entity, column)} = ?), 0) "
                   f"AS {_output_name(name)}")
            return sql, [value], name
        case ("sum", column, name):
            sql = (f"COALESCE(SUM(r.{_column(entity, column)}), 0) "
                   f"AS {_output_name(name)}")
            return sql, [], name
        case ("distinct", column, name):
            sql = (f"COUNT(DISTINCT r.{_column(entity, column)}) "
                   f"AS {_output_name(name)}")
            return sql, [], name
        case _:
            raise StateError(f"unknown split measure {measure!r}",
                             code="bad_report_spec")


def split_report(conn: sqlite3.Connection, entity_name: str, *, rows_key: str,
                 key: str, group: Group, measures: tuple[Measure, ...] = (),
                 labels: tuple[str, ...] | None = None,
                 totals: tuple[str, ...] = (),
                 date_column: str | None = None,
                 period: tuple[date, date] | None = None,
                 today: date | None = None) -> Record:
    """One split report from its declaration.

    Exactly one time scope applies: ``period`` filters
    ``date_column`` to the half-open period bounds, ``today``
    dates an age report and excludes records after it, and
    neither reads the whole table as a snapshot. ``labels`` seeds
    a column/joined grouping; without it the report carries only
    labels present in the data. Rows order by record count then
    label before seeding, matching the reports this replaces.
    """
    entity = _entity(entity_name)
    if period is not None and date_column is None:
        raise StateError("period split report needs a date column",
                         code="bad_report_spec")
    if period is not None and today is not None:
        raise StateError("split report takes a period or a report date, not both",
                         code="bad_report_spec")
    group_expr, join, params, derived_labels = _group_sql(
        entity, group, period=period, today=today)
    if derived_labels is not None and labels is not None:
        raise StateError("split report labels derive from its grouping; "
                         "do not declare them again", code="bad_report_spec")
    seeded = derived_labels if derived_labels is not None else labels
    if seeded is not None and (not seeded or len(set(seeded)) != len(seeded)):
        raise StateError("split report labels must be non-empty and unique",
                         code="bad_report_spec")
    select = [f"{group_expr} AS {_output_name(key)}",
              f"COUNT(*) AS {_output_name('records')}"]
    measure_names = ["records"]
    for measure in measures:
        measure_sql, measure_params, name = _measure_sql(entity, measure)
        select.append(measure_sql)
        params.extend(measure_params)
        measure_names.append(name)
    if len(set(measure_names)) != len(measure_names):
        raise StateError("split report measure names must be unique",
                         code="bad_report_spec")
    unknown_totals = [name for name in totals if name not in measure_names]
    if unknown_totals:
        raise StateError(f"split report totals {unknown_totals} are not measures",
                         code="bad_report_spec")
    where = ""
    if period is not None and date_column is not None:
        column = f"r.{_column(entity, date_column)}"
        where = f" WHERE {column} >= ? AND {column} < ?"
        params.extend(period_bounds(period[0], period[1]))
    elif today is not None:
        if group[0] != "age":
            raise StateError("report date only scopes an age split report",
                             code="bad_report_spec")
        where = f" WHERE r.{_column(entity, group[1])} <= ?"
        params.append(today.isoformat())
    sql = (f"SELECT {', '.join(select)} FROM {ident(entity.table)} r{join}{where} "
           f"GROUP BY {_output_name(key)} "
           f"ORDER BY {_output_name('records')} DESC, {_output_name(key)}")
    if seeded is None:
        return label_report(conn, sql, tuple(params), rows_key=rows_key,
                            strs=(key,), ints=tuple(measure_names),
                            totals=totals, period=period, today=today)
    return band_report(conn, sql, tuple(params), rows_key=rows_key, key=key,
                       labels=seeded, ints=tuple(measure_names),
                       totals=totals, period=period, today=today)
