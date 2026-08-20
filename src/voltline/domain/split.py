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
from collections.abc import Callable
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
AGE_BANDS: tuple[tuple[int, str], ...] = ((7, "under_7d"), (30, "7_to_29d"), (90, "30_to_89d"))
AGE_BAND_OVERFLOW = "90_plus_d"

# Day parts by local hour of a timestamp column, matching the
# DAY_PARTS labels the cross reports seed.
DAY_PART_BANDS: tuple[tuple[int, str], ...] = ((6, "night"), (12, "morning"), (18, "afternoon"))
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
Group = ColumnGroup | JoinedGroup | BandGroup | MonthGroup | WeekdayGroup | AgeGroup | DayPartGroup

# A measure beside the record count: a column sum, a distinct
# count of a column, or a count of rows where a column holds one
# value. The last string is the output field name.
SumMeasure = tuple[Literal["sum"], str, str]
DistinctMeasure = tuple[Literal["distinct"], str, str]
CountIfMeasure = tuple[Literal["count_if"], str, str, str]
Measure = SumMeasure | DistinctMeasure | CountIfMeasure

# Per-entity report defaults: the date column period splits
# filter on, and the measures every split of the entity carries
# beside the record count. Declaring them once here is what lets
# each split function state only its grouping; a count_if measure
# on the grouping column itself is dropped at run time, since
# per-row it can only repeat the record count or zero.
_ENTITY_REPORTS: dict[str, tuple[str | None, tuple[Measure, ...]]] = {
    "api_key": (
        "expires_at",
        (
            ("distinct", "customer_id", "distinct_customers"),
            ("count_if", "status", "active", "active_records"),
            ("count_if", "status", "revoked", "revoked_records"),
        ),
    ),
    "charge_point": (
        "installed_on",
        (
            ("sum", "max_power_kw", "total_max_power_kw"),
            ("distinct", "site_id", "distinct_sites"),
            ("count_if", "status", "online", "online_records"),
            ("count_if", "status", "offline", "offline_records"),
        ),
    ),
    "connector": (
        None,
        (
            ("sum", "max_power_kw", "total_max_power_kw"),
            ("distinct", "charge_point_id", "distinct_charge_points"),
            ("count_if", "status", "available", "available_records"),
            ("count_if", "status", "charging", "charging_records"),
        ),
    ),
    "credit_note": (
        "issued_on",
        (
            ("sum", "amount_cents", "total_amount_cents"),
            ("distinct", "invoice_id", "distinct_invoices"),
            ("count_if", "status", "draft", "draft_records"),
            ("count_if", "status", "issued", "issued_records"),
        ),
    ),
    "customer": (
        "joined_on",
        (
            ("sum", "credit_limit_cents", "total_credit_limit_cents"),
            ("count_if", "status", "active", "active_records"),
            ("count_if", "status", "suspended", "suspended_records"),
        ),
    ),
    "fault": (
        "reported_at",
        (
            ("distinct", "charge_point_id", "distinct_charge_points"),
            ("count_if", "status", "open", "open_records"),
            ("count_if", "status", "acknowledged", "acknowledged_records"),
        ),
    ),
    "firmware_campaign": (
        "scheduled_for",
        (
            ("count_if", "status", "draft", "draft_records"),
            ("count_if", "status", "rolling", "rolling_records"),
        ),
    ),
    "inspection": (
        "scheduled_for",
        (
            ("distinct", "charge_point_id", "distinct_charge_points"),
            ("count_if", "status", "scheduled", "scheduled_records"),
            ("count_if", "status", "in_progress", "in_progress_records"),
        ),
    ),
    "invoice": (
        "period_start",
        (
            ("sum", "tax_bps", "total_tax_bps"),
            ("distinct", "customer_id", "distinct_customers"),
            ("count_if", "status", "draft", "draft_records"),
            ("count_if", "status", "issued", "issued_records"),
        ),
    ),
    "load_event": (
        "starts_at",
        (
            ("sum", "cap_kw", "total_cap_kw"),
            ("distinct", "site_id", "distinct_sites"),
            ("count_if", "status", "scheduled", "scheduled_records"),
            ("count_if", "status", "active", "active_records"),
        ),
    ),
    "maintenance_job": (
        "scheduled_for",
        (
            ("sum", "estimated_cost_cents", "total_estimated_cost_cents"),
            ("distinct", "charge_point_id", "distinct_charge_points"),
            ("count_if", "status", "scheduled", "scheduled_records"),
            ("count_if", "status", "in_progress", "in_progress_records"),
        ),
    ),
    "meter_reading": (
        "recorded_at",
        (
            ("sum", "meter_mwh", "total_meter_mwh"),
            ("distinct", "session_id", "distinct_sessions"),
        ),
    ),
    "notification": (
        None,
        (
            ("distinct", "customer_id", "distinct_customers"),
            ("count_if", "status", "queued", "queued_records"),
            ("count_if", "status", "sent", "sent_records"),
        ),
    ),
    "payment": (
        "received_at",
        (
            ("sum", "amount_cents", "total_amount_cents"),
            ("distinct", "customer_id", "distinct_customers"),
            ("count_if", "status", "pending", "pending_records"),
            ("count_if", "status", "completed", "completed_records"),
        ),
    ),
    "refund": (
        "requested_at",
        (
            ("sum", "amount_cents", "total_amount_cents"),
            ("distinct", "payment_id", "distinct_payments"),
            ("count_if", "status", "requested", "requested_records"),
            ("count_if", "status", "approved", "approved_records"),
        ),
    ),
    "renewable_certificate": (
        "period_start",
        (
            ("sum", "energy_mwh", "total_energy_mwh"),
            ("distinct", "site_id", "distinct_sites"),
            ("count_if", "status", "issued", "issued_records"),
            ("count_if", "status", "retired", "retired_records"),
        ),
    ),
    "reservation": (
        "starts_at",
        (
            ("sum", "hold_fee_cents", "total_hold_fee_cents"),
            ("distinct", "connector_id", "distinct_connectors"),
            ("count_if", "status", "booked", "booked_records"),
            ("count_if", "status", "checked_in", "checked_in_records"),
        ),
    ),
    "roaming_partner": (
        None,
        (
            ("sum", "commission_bps", "total_commission_bps"),
            ("count_if", "status", "active", "active_records"),
            ("count_if", "status", "suspended", "suspended_records"),
        ),
    ),
    "service_contract": (
        "starts_on",
        (
            ("sum", "monthly_fee_cents", "total_monthly_fee_cents"),
            ("distinct", "site_id", "distinct_sites"),
            ("count_if", "status", "draft", "draft_records"),
            ("count_if", "status", "active", "active_records"),
        ),
    ),
    "settlement": (
        "period_start",
        (
            ("distinct", "roaming_partner_id", "distinct_roaming_partners"),
            ("count_if", "status", "draft", "draft_records"),
            ("count_if", "status", "issued", "issued_records"),
        ),
    ),
    "site": (
        None,
        (
            ("sum", "grid_capacity_kw", "total_grid_capacity_kw"),
            ("count_if", "status", "planned", "planned_records"),
            ("count_if", "status", "active", "active_records"),
        ),
    ),
    "storage_dispatch": (
        "starts_at",
        (
            ("sum", "planned_energy_mwh", "total_planned_energy_mwh"),
            ("distinct", "storage_unit_id", "distinct_storage_units"),
            ("count_if", "status", "scheduled", "scheduled_records"),
            ("count_if", "status", "running", "running_records"),
        ),
    ),
    "storage_unit": (
        "installed_on",
        (
            ("sum", "capacity_kwh", "total_capacity_kwh"),
            ("distinct", "site_id", "distinct_sites"),
            ("count_if", "status", "commissioning", "commissioning_records"),
            ("count_if", "status", "online", "online_records"),
        ),
    ),
    "tariff": (
        None,
        (
            ("sum", "energy_rate_cents_per_kwh", "total_energy_rate_cents_per_kwh"),
            ("count_if", "status", "draft", "draft_records"),
            ("count_if", "status", "active", "active_records"),
        ),
    ),
    "tariff_band": (
        None,
        (
            ("sum", "rate_cents_per_kwh", "total_rate_cents_per_kwh"),
            ("distinct", "tariff_id", "distinct_tariffs"),
        ),
    ),
    "vehicle": (
        None,
        (
            ("sum", "battery_capacity_kwh", "total_battery_capacity_kwh"),
            ("distinct", "customer_id", "distinct_customers"),
        ),
    ),
    "warranty_claim": (
        "claimed_on",
        (
            ("sum", "amount_cents", "total_amount_cents"),
            ("distinct", "charge_point_id", "distinct_charge_points"),
            ("count_if", "status", "filed", "filed_records"),
            ("count_if", "status", "under_review", "under_review_records"),
        ),
    ),
}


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
            f"month report spans {count} months (maximum {_MAX_MONTHS})", code="bad_period"
        )
    labels = []
    year, month = start.year, start.month
    for _ in range(count):
        labels.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            year, month = year + 1, 1
    return tuple(labels)


def _bad_spec(message: str) -> StateError:
    """The one refusal shape for a malformed split declaration."""
    return StateError(message, code="bad_report_spec")


def _entity(name: str) -> Entity:
    entity = BY_NAME.get(name)
    if entity is None:
        raise _bad_spec(f"split report names unknown entity {name!r}")
    return entity


def _column(entity: Entity, name: str) -> str:
    if name not in _SYSTEM_COLUMNS and entity.field(name) is None:
        raise _bad_spec(f"split report names column {name!r} that {entity.name} does not have")
    return ident(name)


def _output_name(name: str) -> str:
    if not _OUTPUT_NAME.match(name):
        raise _bad_spec(f"split report output name {name!r} is not an identifier")
    return f'"{name}"'


def _band_case(
    column_sql: str,
    bands: tuple[tuple[int, str], ...],
    overflow: str,
    *,
    age_on: str | None = None,
) -> tuple[str, list[object]]:
    thresholds = [bound for bound, _label in bands]
    if not bands or thresholds != sorted(set(thresholds)):
        raise _bad_spec("split report band thresholds must strictly increase")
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


def _group_sql(
    entity: Entity,
    group: Group,
    *,
    period: tuple[date, date] | None,
    today: date | None,
) -> tuple[str, str, list[object], tuple[str, ...] | None]:
    """Group expression, join clause, parameters and seeded labels.

    Seeded labels derive from the grouping: an enum column seeds
    its spec choices, band/month/weekday/age seed their bands.
    Labels are None only for a free-text column/joined grouping,
    which stays unseeded unless the caller declares a set — so a
    declaration never restates what the spec already knows.
    """
    match group:
        case ("column", column):
            field = entity.field(column)
            choices = field.choices if field is not None else ()
            return f"r.{_column(entity, column)}", "", [], choices or None
        case ("joined", joined_name, column):
            joined = _entity(joined_name)
            join = (
                f" JOIN {ident(joined.table)} j "
                f"ON j.{ident('id')} = r.{_column(entity, f'{joined.name}_id')}"
            )
            joined_field = joined.field(column)
            joined_choices = joined_field.choices if joined_field else ()
            return f"j.{_column(joined, column)}", join, [], joined_choices or None
        case ("band", column, bands, overflow):
            expr, params = _band_case(f"r.{_column(entity, column)}", bands, overflow)
            labels = (*(label for _bound, label in bands), overflow)
            return expr, "", params, labels
        case ("month", column):
            if period is None:
                raise _bad_spec("month split report needs a period")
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
                raise _bad_spec("age split report needs a report date")
            expr, age_params = _band_case(
                f"r.{_column(entity, column)}",
                AGE_BANDS,
                AGE_BAND_OVERFLOW,
                age_on=today.isoformat(),
            )
            labels = (*(label for _bound, label in AGE_BANDS), AGE_BAND_OVERFLOW)
            return expr, "", age_params, labels
        case _:
            raise _bad_spec(f"unknown split grouping {group!r}")


def _measure_sql(entity: Entity, measure: Measure) -> tuple[str, list[object], str]:
    match measure:
        case ("count_if", column, value, name):
            sql = f"COALESCE(SUM(r.{_column(entity, column)} = ?), 0) AS {_output_name(name)}"
            return sql, [value], name
        case ("sum", column, name):
            sql = f"COALESCE(SUM(r.{_column(entity, column)}), 0) AS {_output_name(name)}"
            return sql, [], name
        case ("distinct", column, name):
            sql = f"COUNT(DISTINCT r.{_column(entity, column)}) AS {_output_name(name)}"
            return sql, [], name
        case _:
            raise _bad_spec(f"unknown split measure {measure!r}")


def split_report(
    conn: sqlite3.Connection,
    entity_name: str,
    key: str,
    group: Group,
    *,
    rows_key: str | None = None,
    measures: tuple[Measure, ...] | None = None,
    labels: tuple[str, ...] | None = None,
    totals: tuple[str, ...] | None = None,
    date_column: str | None = None,
    period: tuple[date, date] | None = None,
    today: date | None = None,
) -> Record:
    """One split report from its declaration.

    The rows key defaults to ``<entity>_<key>_rows`` and enum
    groupings seed their spec choices; measures, totals and the
    period date column default from the entity registry above.
    Explicit values override every default.
    Exactly one time scope applies: ``period`` filters
    ``date_column`` to the half-open period bounds, ``today``
    dates an age report and excludes records after it, and
    neither reads the whole table as a snapshot. ``labels`` seeds
    a column/joined grouping; without it the report carries only
    labels present in the data. Rows order by record count then
    label before seeding, matching the reports this replaces.
    """
    entity = _entity(entity_name)
    default_date, default_measures = _ENTITY_REPORTS.get(entity_name, (None, ()))
    if measures is None:
        measures = tuple(
            measure
            for measure in default_measures
            if not (measure[0] == "count_if" and group[0] == "column" and measure[1] == group[1])
        )
    if totals is None:
        totals = ("records", *(measure[-1] for measure in measures if measure[0] == "sum"))
    if date_column is None:
        date_column = default_date
    if period is not None and date_column is None:
        raise _bad_spec("period split report needs a date column")
    if period is not None and today is not None:
        raise _bad_spec("split report takes a period or a report date, not both")
    if rows_key is None:
        rows_key = f"{entity_name}_{key}_rows"
    group_expr, join, params, derived_labels = _group_sql(entity, group, period=period, today=today)
    if labels is not None and derived_labels is not None and group[0] not in ("column", "joined"):
        raise _bad_spec("split report labels derive from its grouping; do not declare them again")
    seeded = labels if labels is not None else derived_labels
    if seeded is not None and (not seeded or len(set(seeded)) != len(seeded)):
        raise _bad_spec("split report labels must be non-empty and unique")
    select = [f"{group_expr} AS {_output_name(key)}", f"COUNT(*) AS {_output_name('records')}"]
    measure_names = ["records"]
    for measure in measures:
        measure_sql, measure_params, name = _measure_sql(entity, measure)
        select.append(measure_sql)
        params.extend(measure_params)
        measure_names.append(name)
    if len(set(measure_names)) != len(measure_names):
        raise _bad_spec("split report measure names must be unique")
    unknown_totals = [name for name in totals if name not in measure_names]
    if unknown_totals:
        raise _bad_spec(f"split report totals {unknown_totals} are not measures")
    where = ""
    if period is not None and date_column is not None:
        column = f"r.{_column(entity, date_column)}"
        where = f" WHERE {column} >= ? AND {column} < ?"
        params.extend(period_bounds(period[0], period[1]))
    elif today is not None:
        if group[0] != "age":
            raise _bad_spec("report date only scopes an age split report")
        where = f" WHERE r.{_column(entity, group[1])} <= ?"
        params.append(today.isoformat())
    sql = (
        f"SELECT {', '.join(select)} FROM {ident(entity.table)} r{join}{where} "
        f"GROUP BY {_output_name(key)} "
        f"ORDER BY {_output_name('records')} DESC, {_output_name(key)}"
    )
    if seeded is None:
        return label_report(
            conn,
            sql,
            tuple(params),
            rows_key=rows_key,
            strs=(key,),
            ints=tuple(measure_names),
            totals=totals,
            period=period,
            today=today,
        )
    return band_report(
        conn,
        sql,
        tuple(params),
        rows_key=rows_key,
        key=key,
        labels=seeded,
        ints=tuple(measure_names),
        totals=totals,
        period=period,
        today=today,
    )


# Declaration factory: a split report is its declaration, so the
# splits_* modules bind names to declarations instead of spelling
# a wrapper function per report. A declaration states only the
# entity and its grouping; the output key, help text and time
# scope derive from those and the entity registry above, so none
# is restated per report and none can drift from the grouping.
# Age groupings report as of a date, entities with a report date
# column report over a period, and the rest are snapshots. The
# returned function's signature declares that shape and its
# docstring is the help text, exactly as the hand-written
# wrappers carried both.


def declare_report(entity_name: str, group: Group) -> Callable[..., Record]:
    """One split report function from its entity and grouping."""
    match group:
        case ("column", key_column):
            key = key_column
        case ("joined", joined_entity, joined_column):
            key = f"{joined_entity}_{joined_column}"
        case ("band", band_column, _bands, _overflow):
            key = f"{band_column}_band"
        case ("age", _age_column):
            key = "age_band"
        case ("month" | "weekday" | "day_part", _calendar_column):
            key = group[0]
        case _:
            raise _bad_spec(f"split declaration grouping {group!r} is unknown")
    dated = _ENTITY_REPORTS.get(entity_name, (None, ()))[0] is not None
    title = " ".join(word.capitalize() for word in entity_name.split("_"))
    subject = f"{title} records by {key.replace('_', ' ')}"
    report: Callable[..., Record]
    if group[0] == "age":

        def report_age(conn: sqlite3.Connection, today: date) -> Record:
            return split_report(conn, entity_name, key, group, today=today)

        report = report_age
        scope = "as of a date."
    elif dated:

        def report_period(conn: sqlite3.Connection, start: date, end: date) -> Record:
            return split_report(conn, entity_name, key, group, period=(start, end))

        report = report_period
        scope = "in a period."
    else:

        def report_snapshot(conn: sqlite3.Connection) -> Record:
            return split_report(conn, entity_name, key, group)

        report = report_snapshot
        scope = "across the estate."
    report.__doc__ = f"{subject} {scope}"
    return report
