"""Apprentice operations: enrolment, placements, modules."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_sum,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    load_in_status,
    period_trend,
    refuse_invalid,
)
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_apprentice import MODULE_RESULTS
from voltline.store import Record, transaction

MODULES_TO_QUALIFY = 6


def enrol_apprentice(
    conn: sqlite3.Connection, *, actor: str, name: str, cohort: str, started_on: date
) -> Record:
    """Enrol an apprentice in a cohort."""
    with transaction(conn):
        return insert(
            conn,
            "apprentice",
            actor,
            name=require_text(name, "an apprentice needs a name", code="blank_apprentice_name"),
            cohort=require_text(cohort, "an apprentice joins a cohort", code="blank_cohort"),
            status="enrolled",
            started_on=started_on.isoformat(),
        )


def start_placement(
    conn: sqlite3.Connection,
    *,
    actor: str,
    apprentice_id: int,
    site_id: int,
    starts_on: date,
    ends_on: date,
) -> Record:
    """Place an apprentice at a site."""
    refuse_invalid(
        ends_on < starts_on, "placement ends before it starts", code="bad_placement_window"
    )
    with transaction(conn):
        load_in_status(conn, "apprentice", apprentice_id, ("enrolled", "placed"), verb="place")
        site = load(conn, "site", site_id)
        return create_child(
            conn,
            actor,
            "placement",
            "apprentice",
            apprentice_id,
            "apprentice_id",
            {"status": "placed"},
            site_id=as_int(site, "id"),
            status="active",
            starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat(),
        )


def assess_module(
    conn: sqlite3.Connection,
    *,
    actor: str,
    apprentice_id: int,
    module: str,
    result: str,
    score: int,
    assessed_on: date,
) -> Record:
    """Assess a module; qualifying needs enough passes."""
    require_choice(result, MODULE_RESULTS, "module result", code="bad_module_result")
    refuse_invalid(not 0 <= score <= 100, "score must be 0 to 100", code="bad_module_score")
    with transaction(conn):
        assessment = create_child(
            conn,
            actor,
            "module_assessment",
            "apprentice",
            apprentice_id,
            "apprentice_id",
            module=require_text(module, "an assessment names its module", code="blank_module"),
            result=result,
            score=score,
            assessed_on=assessed_on.isoformat(),
        )
        passes = conn.execute(
            "SELECT COUNT(*) AS n FROM module_assessments"
            " WHERE apprentice_id = ? AND result != 'fail'",
            (apprentice_id,),
        ).fetchone()
        if int(passes["n"]) >= MODULES_TO_QUALIFY:
            apply(
                conn,
                "apprentice",
                apprentice_id,
                actor,
                status="qualified",
                qualified_on=assessed_on.isoformat(),
            )
        return assessment


def apprentice_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cohorts, placements and module results in a period."""
    period = checked_period(start, end)
    apprentices = grouped_rows(conn, "apprentice", "status", date_field="started_on", period=period)
    modules = grouped_rows(
        conn,
        "module_assessment",
        "result",
        date_field="assessed_on",
        period=period,
        sums=("score",),
    )
    assessed = rows_total(modules)
    passed = assessed - rows_share(modules, "result", "fail")
    return {
        "period": period,
        "apprentice_count": rows_total(apprentices),
        "qualified_count": rows_share(apprentices, "status", "qualified"),
        "module_count": assessed,
        "pass_permille": permille_of(passed, assessed),
        "mean_score": round_ratio(rows_sum(modules, "score"), assessed) if assessed else 0,
    }


def apprentice_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Apprentice trend against the previous equal period.

    The apprentice metrics for ``start``..``end`` beside the equal
    window before it, one delta per apprentice metric.
    """
    return period_trend(conn, start, end, apprentice_report)
