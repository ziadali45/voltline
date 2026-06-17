"""Depot operations: bays, movements, washes, fuel."""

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
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_depot import BAY_KINDS, MOVEMENT_KINDS, WASH_KINDS
from voltline.store import Record, transaction

WASH_PRICES = {"exterior": 800, "interior": 1_200, "full": 1_800}


def register_bay(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, bay_code: str, kind: str) -> Record:
    """Register a depot bay."""
    require_choice(kind, BAY_KINDS, "bay kind", code="bad_bay_kind")
    named_bay = require_text(bay_code, "a bay needs its code",
                             code="blank_bay_code")
    with transaction(conn):
        site = load(conn, "site", site_id)
        require_unique(conn, "depot_bay", "bay code already used at this site",
                       code="bay_code_taken", site_id=site_id, bay_code=named_bay)
        return insert(conn, "depot_bay", actor,
                      site_id=as_int(site, "id"), bay_code=named_bay,
                      kind=kind, status="free")


def occupy_bay(conn: sqlite3.Connection, bay_id: int, *, actor: str) -> Record:
    """Mark a free bay occupied."""
    with transaction(conn):
        load_in_status(conn, "depot_bay", bay_id, ("free",),
                       f"cannot occupy depot_bay {bay_id} while it is" " {status} (allowed: free)",
                       code="invalid_state")
        return apply(conn, "depot_bay", bay_id, actor,
                     status="occupied")


def free_bay(conn: sqlite3.Connection, bay_id: int, *, actor: str) -> Record:
    """Mark an occupied bay free."""
    with transaction(conn):
        load_in_status(conn, "depot_bay", bay_id, ("occupied",),
                       f"cannot free depot_bay {bay_id} while it is" " {status} (allowed:"
                       " occupied)", code="invalid_state")
        return apply(conn, "depot_bay", bay_id, actor, status="free")


def log_movement(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, registration: str, kind: str,
                 moved_on: date, odometer_km: int) -> Record:
    """Log a vehicle movement with odometer reading."""
    require_choice(kind, MOVEMENT_KINDS, "movement kind", code="bad_movement_kind")
    return create_child(conn, actor, "vehicle_movement", "site", site_id, "site_id",
                        registration=require_text(registration, "a movement names its"
                        " vehicle", code="blank_registration"), kind=kind,
                        moved_on=moved_on.isoformat(), odometer_km=odometer_km)


def book_wash(conn: sqlite3.Connection, *, actor: str,
              registration: str, kind: str, booked_on: date) -> Record:
    """Book a vehicle wash at the kind price."""
    require_choice(kind, WASH_KINDS, "wash kind", code="bad_wash_kind")
    with transaction(conn):
        return insert(conn, "vehicle_wash", actor,
                      registration=require_text( registration, "a wash names its vehicle",
                          code="blank_registration"), kind=kind, status="booked",
                      booked_on=booked_on.isoformat(), cost_cents=WASH_PRICES[kind])


def complete_wash(conn: sqlite3.Connection, wash_id: int, *, actor: str) -> Record:
    """Mark a booked wash done."""
    with transaction(conn):
        load_in_status(conn, "vehicle_wash", wash_id, ("booked",),
                       f"cannot complete vehicle_wash {wash_id} while it is" " {status} (allowed:"
                       " booked)", code="invalid_state")
        return apply(conn, "vehicle_wash", wash_id, actor,
                     status="done")


def log_fuel(conn: sqlite3.Connection, *, actor: str,
             registration: str, litres: int, cost_cents: int,
             fuelled_on: date) -> Record:
    """Log a fuel purchase."""
    refuse_when(litres < 1, "fuel litres must be positive", code="bad_fuel_litres",
                error=ValidationError)
    with transaction(conn):
        return insert(conn, "fuel_log", actor,
                      registration=require_text( registration, "fuel names its vehicle",
                          code="blank_registration"), litres=litres, cost_cents=cost_cents,
                      fuelled_on=fuelled_on.isoformat())


def depot_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Movements, washes and fuel cost in a period."""
    depot_period = checked_period(start, end)
    movements = grouped_rows(conn, "vehicle_movement", "kind", date_field="moved_on",
                             period=depot_period)
    washes = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(cost_cents) AS cents"
        " FROM vehicle_washes WHERE booked_on >= ?"
        " AND booked_on <= ? GROUP BY status",
        (depot_period[0], depot_period[1])).fetchall()
    fuel = conn.execute(
        "SELECT COALESCE(SUM(litres), 0) AS litres,"
        " COALESCE(SUM(cost_cents), 0) AS cents FROM fuel_logs"
        " WHERE fuelled_on >= ? AND fuelled_on <= ?",
        (depot_period[0], depot_period[1])).fetchone()
    bays = grouped_rows(conn, "depot_bay", "status")
    total_bays = rows_total(bays)
    occupied = sum(int(row["n"]) for row in bays
                   if row["status"] == "occupied")
    return {"period": depot_period,
            "movement_count": rows_total(movements),
            "wash_count": rows_total(washes),
            "wash_cents": sum(int(row["cents"]) for row in washes
                              if row["status"] == "done"), "fuel_litres": int(fuel["litres"]),
            "fuel_cents_per_litre": round_ratio(
                int(fuel["cents"]), int(fuel["litres"]))
            if int(fuel["litres"]) else 0,
            "bay_occupancy_permille": permille_of(occupied,
                                                  total_bays)}
