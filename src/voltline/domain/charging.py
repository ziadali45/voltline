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
