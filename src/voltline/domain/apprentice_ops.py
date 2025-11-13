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
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_apprentice import MODULE_RESULTS
from voltline.store import Record, transaction

MODULES_TO_QUALIFY = 6


def enrol_apprentice(conn: sqlite3.Connection, *, actor: str,
                     name: str, cohort: str,
                     started_on: date) -> Record:
    """Enrol an apprentice in a cohort."""
    with transaction(conn):
        return insert(conn, "apprentice", actor,
                      name=require_text(
                          name, "an apprentice needs a name",
                          code="blank_apprentice_name"),
                      cohort=require_text(
                          cohort, "an apprentice joins a cohort",
                          code="blank_cohort"),
                      status="enrolled",
                      started_on=started_on.isoformat())


def start_placement(conn: sqlite3.Connection, *, actor: str,
                    apprentice_id: int, site_id: int,
                    starts_on: date, ends_on: date) -> Record:
    """Place an apprentice at a site."""
    if ends_on < starts_on:
        raise ValidationError("placement ends before it starts",
                              code="bad_placement_window")
    with transaction(conn):
        apprentice = load(conn, "apprentice", apprentice_id)
        require_status(apprentice, "apprentice",
                       ("enrolled", "placed"), "place")
        site = load(conn, "site", site_id)
        placement = insert(conn, "placement", actor,
                           apprentice_id=apprentice_id,
                           site_id=as_int(site, "id"),
                           status="active",
                           starts_on=starts_on.isoformat(),
                           ends_on=ends_on.isoformat())
        apply(conn, "apprentice", apprentice_id, actor,
              status="placed")
        return placement


def assess_module(conn: sqlite3.Connection, *, actor: str,
                  apprentice_id: int, module: str, result: str,
                  score: int, assessed_on: date) -> Record:
    """Assess a module; qualifying needs enough passes."""
    if result not in MODULE_RESULTS:
        raise ValidationError(f"unknown module result {result!r}",
                              code="bad_module_result")
    if not 0 <= score <= 100:
        raise ValidationError("score must be 0 to 100",
                              code="bad_module_score")
    with transaction(conn):
        load(conn, "apprentice", apprentice_id)
        assessment = insert(conn, "module_assessment", actor,
                            apprentice_id=apprentice_id,
                            module=require_text(
                                module, "an assessment names its module",
                                code="blank_module"),
                            result=result, score=score,
                            assessed_on=assessed_on.isoformat())
        passes = conn.execute(
            "SELECT COUNT(*) AS n FROM module_assessments"
            " WHERE apprentice_id = ? AND result != 'fail'",
            (apprentice_id,)).fetchone()
        if int(passes["n"]) >= MODULES_TO_QUALIFY:
            apply(conn, "apprentice", apprentice_id, actor,
                  status="qualified",
                  qualified_on=assessed_on.isoformat())
        return assessment


def apprentice_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Cohorts, placements and module results in a period."""
    cohort_period = checked_period(start, end)
    apprentices = conn.execute(
        "SELECT status, COUNT(*) AS n FROM apprentices"
        " WHERE started_on >= ? AND started_on <= ? GROUP BY status",
        (cohort_period[0], cohort_period[1])).fetchall()
    modules = conn.execute(
        "SELECT result, COUNT(*) AS n, SUM(score) AS score"
        " FROM module_assessments WHERE assessed_on >= ?"
        " AND assessed_on <= ? GROUP BY result",
        (cohort_period[0], cohort_period[1])).fetchall()
    assessed = sum(int(row["n"]) for row in modules)
    passed = sum(int(row["n"]) for row in modules
                 if row["result"] != "fail")
    return {"period": cohort_period,
            "apprentice_count": sum(int(row["n"])
                                    for row in apprentices),
            "qualified_count": sum(int(row["n"])
                                   for row in apprentices
                                   if row["status"] == "qualified"),
            "module_count": assessed,
            "pass_permille": permille_of(passed, assessed),
            "mean_score": round_ratio(
                sum(int(row["score"]) for row in modules),
                assessed) if assessed else 0}
