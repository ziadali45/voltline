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
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.specs_depot import BAY_KINDS, MOVEMENT_KINDS, WASH_KINDS
from voltline.store import Record, transaction

WASH_PRICES = {"exterior": 800, "interior": 1_200, "full": 1_800}


def register_bay(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, bay_code: str, kind: str) -> Record:
    """Register a depot bay."""
    if kind not in BAY_KINDS:
        raise ValidationError(f"unknown bay kind {kind!r}",
                              code="bad_bay_kind")
    named_bay = require_text(bay_code, "a bay needs its code",
                             code="blank_bay_code")
    with transaction(conn):
        site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM depot_bays WHERE site_id = ?"
            " AND bay_code = ?", (site_id, named_bay)).fetchone()
        if clash is not None:
            raise StateError("bay code already used at this site",
                             code="bay_code_taken")
        return insert(conn, "depot_bay", actor,
                      site_id=as_int(site, "id"), bay_code=named_bay,
                      kind=kind, status="free")


def occupy_bay(conn: sqlite3.Connection, bay_id: int, *,
               actor: str) -> Record:
    """Mark a free bay occupied."""
    with transaction(conn):
        bay = load(conn, "depot_bay", bay_id)
        require_status(bay, "depot_bay", ("free",), "occupy")
        return apply(conn, "depot_bay", bay_id, actor,
                     status="occupied")


def free_bay(conn: sqlite3.Connection, bay_id: int, *,
             actor: str) -> Record:
    """Mark an occupied bay free."""
    with transaction(conn):
        bay = load(conn, "depot_bay", bay_id)
        require_status(bay, "depot_bay", ("occupied",), "free")
        return apply(conn, "depot_bay", bay_id, actor, status="free")


def log_movement(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, registration: str, kind: str,
                 moved_on: date, odometer_km: int) -> Record:
    """Log a vehicle movement with odometer reading."""
    if kind not in MOVEMENT_KINDS:
        raise ValidationError(f"unknown movement kind {kind!r}",
                              code="bad_movement_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "vehicle_movement", actor,
                      site_id=as_int(site, "id"),
                      registration=require_text(
                          registration, "a movement names its vehicle",
                          code="blank_registration"),
                      kind=kind, moved_on=moved_on.isoformat(),
                      odometer_km=odometer_km)


def book_wash(conn: sqlite3.Connection, *, actor: str,
              registration: str, kind: str, booked_on: date) -> Record:
    """Book a vehicle wash at the kind price."""
    if kind not in WASH_KINDS:
        raise ValidationError(f"unknown wash kind {kind!r}",
                              code="bad_wash_kind")
    with transaction(conn):
        return insert(conn, "vehicle_wash", actor,
                      registration=require_text(
                          registration, "a wash names its vehicle",
                          code="blank_registration"),
                      kind=kind, status="booked",
                      booked_on=booked_on.isoformat(),
                      cost_cents=WASH_PRICES[kind])


def complete_wash(conn: sqlite3.Connection, wash_id: int, *,
                  actor: str) -> Record:
    """Mark a booked wash done."""
    with transaction(conn):
        wash = load(conn, "vehicle_wash", wash_id)
        require_status(wash, "vehicle_wash", ("booked",), "complete")
        return apply(conn, "vehicle_wash", wash_id, actor,
                     status="done")


def log_fuel(conn: sqlite3.Connection, *, actor: str,
             registration: str, litres: int, cost_cents: int,
             fuelled_on: date) -> Record:
    """Log a fuel purchase."""
    if litres < 1:
        raise ValidationError("fuel litres must be positive",
                              code="bad_fuel_litres")
    with transaction(conn):
        return insert(conn, "fuel_log", actor,
                      registration=require_text(
                          registration, "fuel names its vehicle",
                          code="blank_registration"),
                      litres=litres, cost_cents=cost_cents,
                      fuelled_on=fuelled_on.isoformat())


def depot_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Movements, washes and fuel cost in a period."""
    depot_period = checked_period(start, end)
    movements = conn.execute(
        "SELECT kind, COUNT(*) AS n FROM vehicle_movements"
        " WHERE moved_on >= ? AND moved_on <= ? GROUP BY kind",
        (depot_period[0], depot_period[1])).fetchall()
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
    bays = conn.execute(
        "SELECT status, COUNT(*) AS n FROM depot_bays"
        " GROUP BY status").fetchall()
    total_bays = sum(int(row["n"]) for row in bays)
    occupied = sum(int(row["n"]) for row in bays
                   if row["status"] == "occupied")
    return {"period": depot_period,
            "movement_count": sum(int(row["n"]) for row in movements),
            "wash_count": sum(int(row["n"]) for row in washes),
            "wash_cents": sum(int(row["cents"]) for row in washes
                              if row["status"] == "done"),
            "fuel_litres": int(fuel["litres"]),
            "fuel_cents_per_litre": round_ratio(
                int(fuel["cents"]), int(fuel["litres"]))
            if int(fuel["litres"]) else 0,
            "bay_occupancy_permille": permille_of(occupied,
                                                  total_bays)}
