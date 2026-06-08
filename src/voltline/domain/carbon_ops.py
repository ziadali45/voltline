"""Carbon operations: dated factors, session emissions, offsets.

Emissions are computed from the factor in force on the session
date for the site's country, in grams so small sessions do not
round to nothing. Offset kilograms move purchased -> retired
inside one transaction; reversing a retirement moves them back
and records why, so the balance always reconciles.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    grouped_counts,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_choice,
    require_non_negative,
    require_text,
    require_window,
    rows_sum,
    rows_total,
)
from voltline.domain.family import (
    load_in_status,
    move_record,
    refuse_when,
    require_row,
    tally_grouped,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_carbon import FACTOR_SOURCES, PROJECT_TYPES
from voltline.store import Record, transaction


def _country(value: str) -> str:
    country = require_text(value, "a country code is required",
                           code="blank_country_code").upper()
    refuse_when(len(country) != 2 or not country.isalpha(),
                f"country code {value!r} is not two letters",
                code="bad_country_code", error=ValidationError)
    return country


def register_factor(conn: sqlite3.Connection, *, actor: str, country_code: str, source: str,
                    grams_co2e_per_kwh: int, starts_on: date, ends_on: date | None = None,
                    reference: str | None = None) -> Record:
    """Register a dated emission factor; windows never overlap."""
    country = _country(country_code)
    require_choice(source, FACTOR_SOURCES, "factor source", code="bad_factor_source")
    refuse_when(not 0 <= grams_co2e_per_kwh <= 5000,
                "grams per kWh sits outside 0..5000", code="bad_factor_grams",
                error=ValidationError)
    if ends_on is not None:
        require_window(starts_on, ends_on, "a factor cannot end before it starts",
                       code="factor_ends_before_start")
    with transaction(conn):
        refuse_if_exists(
            conn, "SELECT id FROM emission_factors WHERE country_code = ? AND source = ?"
            " AND status = 'active' AND starts_on <= ? AND (ends_on IS NULL OR ends_on >= ?)",
            (country, source, (ends_on or date(9999, 12, 31)).isoformat(),
             starts_on.isoformat()),
            f"factor {{id}} already covers {country}/{source} in this window",
            code="factor_overlap")
        return insert(conn, "emission_factor", actor, country_code=country, source=source,
                      status="active", grams_co2e_per_kwh=grams_co2e_per_kwh,
                      starts_on=starts_on.isoformat(), reference=reference,
                      ends_on=ends_on.isoformat() if ends_on else None)


def end_factor(conn: sqlite3.Connection, factor_id: int, *, actor: str, ends_on: date) -> Record:
    """End a factor window when a successor factor takes over."""
    with transaction(conn):
        factor = load_in_status(conn, "emission_factor", factor_id, ("active",),
                                f"cannot end emission_factor {factor_id} while it is"
                                " {status} (allowed: active)", code="invalid_state")
        refuse_when(ends_on.isoformat() < as_str(factor, "starts_on"),
                    "a factor cannot end before it starts",
                    code="factor_ends_before_start", error=ValidationError)
        return apply(conn, "emission_factor", factor_id, actor, status="ended",
                     ends_on=ends_on.isoformat())


def factor_for(conn: sqlite3.Connection, *, country_code: str, source: str, on: date) -> Record:
    """The factor in force for a country and source on a date."""
    country = _country(country_code)
    require_choice(source, FACTOR_SOURCES, "factor source", code="bad_factor_source")
    row = require_row(conn.execute(
        "SELECT id, grams_co2e_per_kwh, starts_on, ends_on, reference FROM emission_factors"
        " WHERE country_code = ? AND source = ? AND starts_on <= ?"
        " AND (ends_on IS NULL OR ends_on >= ?) ORDER BY starts_on DESC LIMIT 1",
        (country, source, on.isoformat(), on.isoformat())).fetchone(),
        f"no {source} factor for {country} on {on}", code="factor_not_in_force")
    return {"country_code": country, "source": source, "on": on.isoformat(),
            "factor_id": int(row["id"]), "grams_co2e_per_kwh": int(row["grams_co2e_per_kwh"]),
            "starts_on": str(row["starts_on"]), "ends_on": row["ends_on"],
            "reference": row["reference"]}


def _grams(energy_mwh: int, grams_per_kwh: int) -> int:
    return round_ratio(energy_mwh * grams_per_kwh, 1_000_000)


def session_emissions(conn: sqlite3.Connection, session_id: int, *,
                      source: str = "grid_average") -> Record:
    """Emissions of one completed session at its site's factor."""
    row = require_row(conn.execute(
        "SELECT s.status, s.energy_mwh, substr(s.started_at, 1, 10) AS day,"
        " site.country_code AS country FROM sessions s"
        " JOIN connectors c ON c.id = s.connector_id"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " JOIN sites site ON site.id = cp.site_id WHERE s.id = ?",
        (session_id,)).fetchone(),
        f"session {session_id} does not exist", code="session_not_found")
    refuse_when(row["status"] != "completed",
                f"session {session_id} is {row['status']}, not completed",
                code="session_not_completed")
    refuse_when(row["country"] is None, f"session {session_id} site has no country code",
                code="site_country_missing")
    factor = factor_for(conn, country_code=str(row["country"]), source=source,
                        on=date.fromisoformat(str(row["day"])))
    grams = _grams(int(row["energy_mwh"]), as_int(factor, "grams_co2e_per_kwh"))
    return {"session_id": session_id, "country_code": row["country"], "source": source,
            "energy_mwh": int(row["energy_mwh"]),
            "grams_co2e_per_kwh": factor["grams_co2e_per_kwh"],
            "grams_co2e": grams, "kg_co2e_milli": grams}


def period_emissions(conn: sqlite3.Connection, *, country_code: str, source: str,
                     start: date, end: date) -> Record:
    """Emissions of completed sessions in a country and period.

    One factor is applied: the one in force at the period start.
    Callers spanning a factor change split the period, which keeps
    the arithmetic auditable instead of blending rates silently.
    """
    carbon_period = checked_period(start, end)
    country = _country(country_code)
    factor = factor_for(conn, country_code=country, source=source, on=start)
    row = conn.execute(
        "SELECT COUNT(*) AS sessions, COALESCE(SUM(s.energy_mwh), 0) AS energy"
        " FROM sessions s JOIN connectors c ON c.id = s.connector_id"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " JOIN sites site ON site.id = cp.site_id WHERE site.country_code = ?"
        " AND s.status = 'completed' AND substr(s.started_at, 1, 10) >= ?"
        " AND substr(s.started_at, 1, 10) <= ?",
        (country, start.isoformat(), end.isoformat())).fetchone()
    energy = int(row["energy"])
    grams = _grams(energy, as_int(factor, "grams_co2e_per_kwh"))
    return {"period": carbon_period, "country_code": country, "source": source,
            "sessions": int(row["sessions"]), "energy_mwh": energy,
            "grams_co2e_per_kwh": factor["grams_co2e_per_kwh"],
            "grams_co2e": grams, "kg_co2e": round_ratio(grams, 1000)}


def register_project(conn: sqlite3.Connection, *, actor: str, name: str, registry: str,
                     project_type: str, country_code: str, vintage_year: int,
                     price_cents_per_tonne: int = 0) -> Record:
    """Register an offset project awaiting verification."""
    name = require_text(name, "an offset project carries its name", code="blank_project_name")
    registry = require_text(registry, "a project names its registry", code="blank_registry")
    require_choice(project_type, PROJECT_TYPES, "project type", code="bad_project_type")
    require_non_negative(price_cents_per_tonne, "price per tonne must not be negative",
                         code="bad_offset_price")
    return insert(conn, "offset_project", actor, name=name, registry=registry,
                  project_type=project_type, country_code=_country(country_code),
                  vintage_year=vintage_year, status="proposed",
                  price_cents_per_tonne=price_cents_per_tonne, purchased_kg=0, retired_kg=0)


def verify_project(conn: sqlite3.Connection, project_id: int, *, actor: str,
                   verification_ref: str) -> Record:
    """Mark a proposed project verified with its audit reference."""
    reference = require_text(verification_ref, "verification carries its reference",
                             code="blank_verification_ref")
    return move_record(conn, "offset_project", project_id, actor, ("proposed",), "verified",
                       f"cannot verify offset_project {project_id} while it is"
                       " {status} (allowed: proposed)", code="invalid_state",
                       verification_ref=reference)


def set_project_status(conn: sqlite3.Connection, project_id: int, *, actor: str,
                       status: str) -> Record:
    """Suspend, reinstate or close a verified offset project."""
    refuse_when(status not in ("verified", "suspended", "closed"),
                f"cannot move a project to {status!r}", code="bad_project_status",
                error=ValidationError)
    with transaction(conn):
        project = load_in_status(conn, "offset_project", project_id,
                                 ("verified", "suspended", "closed"),
                                 f"cannot move offset_project {project_id} while it is"
                                 " {status} (allowed: verified, suspended, closed)",
                                 code="invalid_state")
        current = as_str(project, "status")
        refuse_when(current == status, f"project {project_id} is already {status}",
                    code="project_unchanged")
        refuse_when(current == "closed", f"project {project_id} is closed",
                    code="project_closed")
        return apply(conn, "offset_project", project_id, actor, status=status)


def purchase_offsets(conn: sqlite3.Connection, project_id: int, *, actor: str,
                     kg_co2e: int) -> Record:
    """Add purchased kilograms to a verified project's balance."""
    refuse_when(kg_co2e < 1, "a purchase is at least one kilogram",
                code="bad_purchase_kg", error=ValidationError)
    with transaction(conn):
        project = load_in_status(conn, "offset_project", project_id, ("verified",),
                                 f"cannot purchase from offset_project {project_id} while it is"
                                 " {status} (allowed: verified)", code="invalid_state")
        return apply(conn, "offset_project", project_id, actor,
                     purchased_kg=as_int(project, "purchased_kg") + kg_co2e)


def retire_offsets(conn: sqlite3.Connection, project_id: int, *, actor: str,
                   period_start: date, period_end: date, kg_co2e: int, retired_on: date,
                   beneficiary: str, certificate_ref: str | None = None) -> Record:
    """Retire kilograms against a period; balance cannot go negative."""
    checked_period(period_start, period_end)
    beneficiary = require_text(beneficiary, "a retirement names its beneficiary",
                               code="blank_beneficiary")
    refuse_when(kg_co2e < 1, "a retirement is at least one kilogram",
                code="bad_retirement_kg", error=ValidationError)
    with transaction(conn):
        project = load_in_status(conn, "offset_project", project_id, ("verified",),
                                 f"cannot retire from offset_project {project_id} while it is"
                                 " {status} (allowed: verified)", code="invalid_state")
        available = as_int(project, "purchased_kg") - as_int(project, "retired_kg")
        refuse_when(kg_co2e > available,
                    f"project {project_id} has {available} kg available, not {kg_co2e}",
                    code="insufficient_offsets")
        apply(conn, "offset_project", project_id, actor,
              retired_kg=as_int(project, "retired_kg") + kg_co2e)
        return insert(conn, "offset_retirement", actor, offset_project_id=project_id,
                      status="recorded", period_start=period_start.isoformat(),
                      period_end=period_end.isoformat(), kg_co2e=kg_co2e,
                      retired_on=retired_on.isoformat(), beneficiary=beneficiary,
                      certificate_ref=certificate_ref)


def reverse_retirement(conn: sqlite3.Connection, retirement_id: int, *, actor: str,
                       reason: str) -> Record:
    """Reverse a retirement, restoring the project balance."""
    grounds = require_text(reason, "reversing a retirement states why", code="blank_reversal")
    with transaction(conn):
        retirement = load_in_status(conn, "offset_retirement", retirement_id, ("recorded",),
                                    f"cannot reverse offset_retirement {retirement_id} while"
                                    " it is {status} (allowed: recorded)", code="invalid_state")
        project_id = as_int(retirement, "offset_project_id")
        project = load(conn, "offset_project", project_id)
        apply(conn, "offset_project", project_id, actor,
              retired_kg=as_int(project, "retired_kg") - as_int(retirement, "kg_co2e"))
        return apply(conn, "offset_retirement", retirement_id, actor, status="reversed",
                     reversal_reason=grounds)


def project_summary(conn: sqlite3.Connection, project_id: int) -> Record:
    """One project: purchased, retired, available and spend."""
    project = load(conn, "offset_project", project_id)
    purchased = as_int(project, "purchased_kg")
    retired = as_int(project, "retired_kg")
    retirements = grouped_rows(conn, "offset_retirement", "status",
                               filters={"offset_project_id": project_id})
    return {"project_id": project_id, "name": as_str(project, "name"),
            "project_type": as_str(project, "project_type"),
            "status": as_str(project, "status"), "vintage_year": as_int(project, "vintage_year"),
            "purchased_kg": purchased, "retired_kg": retired,
            "available_kg": purchased - retired,
            "retired_permille": permille_of(retired, purchased) if purchased else None,
            "spend_cents": round_ratio(purchased * as_int(project, "price_cents_per_tonne"), 1000),
            "retirements_by_status": grouped_counts(retirements)}


def carbon_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Retirements and project balances for retirements in range."""
    carbon_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT r.status, p.project_type, COUNT(*) AS n, SUM(r.kg_co2e) AS kg"
        " FROM offset_retirements r JOIN offset_projects p ON p.id = r.offset_project_id"
        " WHERE r.retired_on >= ? AND r.retired_on <= ? GROUP BY r.status, p.project_type",
        (start.isoformat(), end.isoformat())).fetchall()
    projects = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(purchased_kg), 0) AS purchased,"
        " COALESCE(SUM(retired_kg), 0) AS retired FROM offset_projects").fetchone()
    recorded = [row for row in rows if row["status"] == "recorded"]
    return {"period": carbon_period, "retirements": rows_total(rows),
            "by_status": tally_grouped(rows, "status"),
            "retired_kg": rows_sum(recorded, "kg"),
            "by_project_type": {row["project_type"]: int(row["n"]) for row in recorded},
            "projects": int(projects["n"]), "purchased_kg": int(projects["purchased"]),
            "available_kg": int(projects["purchased"]) - int(projects["retired"])}
