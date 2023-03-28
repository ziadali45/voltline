"""Charging session lifecycle: start, meter, stop, cancel.

Starting a session checks the whole chain in one immediate transaction:
site active, charge point online, connector available, customer active
and within credit, vehicle belonging to the customer and plug-compatible,
tariff active, and the site load cap (grid or active load event) not
exceeded by adding this connector. Stopping prices the session exactly
and moves the customer balance in the same transaction.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from voltline.domain.common import as_int, as_opt_int, as_str, load, require_status
from voltline.domain.loadmgmt import assert_capacity_for
from voltline.domain.pricing import quote
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, create_record, transaction, update_record
from voltline.timeutil import format_ts, now_utc, parse_ts


def _check_customer(conn: sqlite3.Connection, customer_id: int) -> Record:
    customer = load(conn, "customer", customer_id)
    require_status(customer, "customer", ("active",), "charge")
    limit = as_int(customer, "credit_limit_cents")
    balance = as_int(customer, "balance_cents")
    if limit > 0 and balance >= limit:
        raise ConflictError(
            f"customer {customer_id} balance {balance} reached credit limit {limit}",
            code="credit_limit",
        )
    return customer


def _check_vehicle(
    conn: sqlite3.Connection, vehicle_id: int, customer_id: int | None, standard: str
) -> Record:
    vehicle = load(conn, "vehicle", vehicle_id)
    if customer_id is not None and as_int(vehicle, "customer_id") != customer_id:
        raise ConflictError(
            f"vehicle {vehicle_id} does not belong to customer {customer_id}",
            code="vehicle_owner",
        )
    vehicle_standard = vehicle.get("connector_standard")
    if vehicle_standard is not None and vehicle_standard != standard:
        raise ConflictError(
            f"vehicle plug {vehicle_standard} does not fit connector standard {standard}",
            code="plug_mismatch",
        )
    return vehicle


def start_session(
    conn: sqlite3.Connection,
    *,
    actor: str,
    connector_id: int,
    tariff_id: int,
    start_meter_mwh: int,
    customer_id: int | None = None,
    vehicle_id: int | None = None,
    roaming_partner_id: int | None = None,
    reservation_id: int | None = None,
    external_id: str | None = None,
    started_at: datetime | None = None,
) -> Record:
    if customer_id is None and roaming_partner_id is None:
        raise ValidationError(
            "a session needs a customer or a roaming partner", code="missing_payer"
        )
    if start_meter_mwh < 0:
        raise ValidationError("start meter must not be negative", code="negative_meter")
    moment = started_at or now_utc()
    with transaction(conn):
        connector = load(conn, "connector", connector_id)
        require_status(connector, "connector", ("available", "reserved"), "start a session on")
        charge_point = load(conn, "charge_point", as_int(connector, "charge_point_id"))
        require_status(charge_point, "charge_point", ("online",), "charge on")
        site = load(conn, "site", as_int(charge_point, "site_id"))
        require_status(site, "site", ("active",), "charge at")
        tariff = load(conn, "tariff", tariff_id)
        require_status(tariff, "tariff", ("active",), "price with")
        if customer_id is not None:
            _check_customer(conn, customer_id)
        if vehicle_id is not None:
            _check_vehicle(conn, vehicle_id, customer_id, as_str(connector, "standard"))
        if roaming_partner_id is not None:
            partner = load(conn, "roaming_partner", roaming_partner_id)
            require_status(partner, "roaming_partner", ("active",), "roam with")
        assert_capacity_for(conn, site, connector, moment)
        session = create_record(
            conn,
            get_entity("session"),
            {
                "connector_id": connector_id,
                "customer_id": customer_id,
                "vehicle_id": vehicle_id,
                "tariff_id": tariff_id,
                "roaming_partner_id": roaming_partner_id,
                "reservation_id": reservation_id,
                "status": "active",
                "started_at": format_ts(moment),
                "start_meter_mwh": start_meter_mwh,
                "external_id": external_id,
            },
            actor=actor,
            allow_protected=True,
        )
        update_record(
            conn, get_entity("connector"), connector_id,
            {"status": "charging"}, actor=actor,
        )
    return session


def record_meter_reading(
    conn: sqlite3.Connection,
    session_id: int,
    *,
    actor: str,
    meter_mwh: int,
    power_kw_milli: int | None = None,
    recorded_at: datetime | None = None,
) -> Record:
    """Append a meter sample; readings must not run backwards."""
    moment = recorded_at or now_utc()
    with transaction(conn):
        session = load(conn, "session", session_id)
        require_status(session, "session", ("active",), "meter")
        if meter_mwh < as_int(session, "start_meter_mwh"):
            raise ValidationError(
                "meter reading is below the session start meter", code="meter_backwards"
            )
        last = conn.execute(
            "SELECT MAX(meter_mwh) AS peak FROM meter_readings WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if last is not None and last["peak"] is not None and meter_mwh < int(last["peak"]):
            raise ValidationError(
                "meter reading is below the previous reading", code="meter_backwards"
            )
        return create_record(
            conn,
            get_entity("meter_reading"),
            {
                "session_id": session_id,
                "recorded_at": format_ts(moment),
                "meter_mwh": meter_mwh,
                "power_kw_milli": power_kw_milli,
            },
            actor=actor,
        )


def stop_session(
    conn: sqlite3.Connection,
    session_id: int,
    *,
    actor: str,
    end_meter_mwh: int,
    idle_minutes: int = 0,
    ended_at: datetime | None = None,
) -> Record:
    """Complete a session: price it, free the connector, move the balance."""
    moment = ended_at or now_utc()
    with transaction(conn):
        session = load(conn, "session", session_id)
        require_status(session, "session", ("active",), "stop")
        started = parse_ts(as_str(session, "started_at"))
        if moment < started:
            raise ValidationError("session cannot end before it starts", code="bad_window")
        start_meter = as_int(session, "start_meter_mwh")
        if end_meter_mwh < start_meter:
            raise ValidationError(
                "end meter is below the start meter", code="meter_backwards"
            )
        energy_mwh = end_meter_mwh - start_meter
        price = quote(
            conn,
            as_int(session, "tariff_id"),
            energy_mwh=energy_mwh,
            idle_minutes=idle_minutes,
            started_at=started,
        )
        updated = update_record(
            conn,
            get_entity("session"),
            session_id,
            {
                "status": "completed",
                "ended_at": format_ts(moment),
                "end_meter_mwh": end_meter_mwh,
                "energy_mwh": energy_mwh,
                "amount_cents": price.total_cents,
                "tax_cents": price.tax_cents,
                "idle_minutes": idle_minutes,
            },
            actor=actor,
            allow_protected=True,
        )
        update_record(
            conn, get_entity("connector"), as_int(session, "connector_id"),
            {"status": "available"}, actor=actor,
        )
        customer_id = as_opt_int(session, "customer_id")
        if customer_id is not None and price.total_cents:
            customer = load(conn, "customer", customer_id)
            update_record(
                conn,
                get_entity("customer"),
                customer_id,
                {"balance_cents": as_int(customer, "balance_cents") + price.total_cents},
                actor=actor,
                allow_protected=True,
            )
        reservation_id = as_opt_int(session, "reservation_id")
        if reservation_id is not None:
            update_record(
                conn, get_entity("reservation"), reservation_id,
                {"status": "completed"}, actor=actor,
            )
    return {**updated, "price": price.as_dict()}


def cancel_session(conn: sqlite3.Connection, session_id: int, *, actor: str) -> Record:
    """Cancel an active session with no energy delivered and no charge."""
    with transaction(conn):
        session = load(conn, "session", session_id)
        require_status(session, "session", ("active",), "cancel")
        updated = update_record(
            conn,
            get_entity("session"),
            session_id,
            {"status": "cancelled", "ended_at": format_ts(now_utc())},
            actor=actor,
            allow_protected=True,
        )
        update_record(
            conn, get_entity("connector"), as_int(session, "connector_id"),
            {"status": "available"}, actor=actor,
        )
    return updated


def fault_session(conn: sqlite3.Connection, session_id: int, *, actor: str) -> Record:
    """Mark an active session faulted and take its connector out of service."""
    with transaction(conn):
        session = load(conn, "session", session_id)
        require_status(session, "session", ("active",), "fault")
        updated = update_record(
            conn,
            get_entity("session"),
            session_id,
            {"status": "faulted", "ended_at": format_ts(now_utc())},
            actor=actor,
            allow_protected=True,
        )
        update_record(
            conn, get_entity("connector"), as_int(session, "connector_id"),
            {"status": "faulted"}, actor=actor,
        )
    return updated


def session_energy_so_far(conn: sqlite3.Connection, session_id: int) -> Record:
    """Energy from the latest meter reading, or zero before the first."""
    session = load(conn, "session", session_id)
    row = conn.execute(
        "SELECT MAX(meter_mwh) AS peak, COUNT(*) AS n FROM meter_readings"
        " WHERE session_id = ?",
        (session_id,),
    ).fetchone()
    peak = int(row["peak"]) if row is not None and row["peak"] is not None else None
    start = as_int(session, "start_meter_mwh")
    return {
        "session_id": session_id,
        "status": session["status"],
        "readings": int(row["n"]) if row is not None else 0,
        "energy_mwh": max(0, peak - start) if peak is not None else as_int(session, "energy_mwh"),
    }
