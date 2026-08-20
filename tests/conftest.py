"""Shared fixtures: a fresh database and domain-seeded factories.

Test data is seeded through the same record/domain creators operators
use, never raw inserts, except where a test's whole point is a state
the domain cannot express (those call sites say why).
"""

from __future__ import annotations

import io
import itertools
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

from voltline.cli import main
from voltline.domain import (
    accounts,
    campaigns,
    charging,
    faults,
    invoicing,
    loadmgmt,
    reservations,
    roaming,
    support_ops,
)
from voltline.errors import VoltlineError
from voltline.specs import get_entity
from voltline.store import Record, connect, create_record, get_record, initialise, rid
from voltline.timeutil import UTC

ACTOR = "test-operator"
DECEMBER = (date(2026, 12, 1), date(2026, 12, 31))
_counter = itertools.count(1)


@contextmanager
def open_db(path: Path, *, initialise_db: bool = True) -> Iterator[sqlite3.Connection]:
    """One connection to a test database, closed on exit.

    The connect/initialise/close dance lived in every file-backed
    test; this is its one home. Race tests pass initialise_db=False
    so competing writers do not also run schema setup.
    """
    connection = connect(path)
    try:
        if initialise_db:
            initialise(connection)
        yield connection
    finally:
        connection.close()


@pytest.fixture()
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with open_db(tmp_path / "voltline.db") as connection:
        yield connection


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "cli.db"
    with open_db(path):
        pass
    return path


def run_cli(db_path: Path, *argv: str, actor: str | None = ACTOR) -> tuple[int, str, str]:
    args = ["--db", str(db_path)]
    if actor is not None:
        args += ["--actor", actor]
    args += list(argv)
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(args)
    return code, out.getvalue(), err.getvalue()


def run_json(db_path: Path, *argv: str, actor: str | None = ACTOR) -> tuple[int, object, str]:
    code, out, err = run_cli(db_path, "--json", *argv, actor=actor)
    payload = json.loads(out) if out.strip() else None
    return code, payload, err


def cli_ok(db_path: Path, *argv: str, actor: str | None = ACTOR) -> str:
    """Run a CLI command that must succeed; returns stdout."""
    code, out, err = run_cli(db_path, *argv, actor=actor)
    assert code == 0, err
    return out


def cli_json(db_path: Path, *argv: str, actor: str | None = ACTOR) -> dict:
    """Run a --json CLI command that must succeed; returns the object."""
    code, payload, err = run_json(db_path, *argv, actor=actor)
    assert code == 0, err
    assert isinstance(payload, dict)
    return payload


def refusal_code(call: Callable[[], object]) -> str:
    """The stable code of the typed refusal ``call`` raises.

    Refusal tests all spelled out raises-plus-code-assert; the
    capture lives here so each test states only the call and the
    code it must refuse with.
    """
    with pytest.raises(VoltlineError) as caught:
        _refused = call()
    return caught.value.code


def cli_completed_session(db_path: Path) -> None:
    """Seed one completed session through the CLI (ids 1/1/1 seeded)."""
    cli_ok(
        db_path,
        "session",
        "start",
        "--connector-id",
        "1",
        "--customer-id",
        "1",
        "--tariff-id",
        "1",
        "--start-meter-mwh",
        "1000000",
        "--at",
        "2026-12-10T10:00:00Z",
    )
    cli_ok(
        db_path,
        "session",
        "stop",
        "1",
        "--end-meter-mwh",
        "21000000",
        "--at",
        "2026-12-10T11:00:00Z",
    )


def site_register(db_path: Path, cli_network: dict[str, int], group: str, *extra: str) -> dict:
    """Register a site asset through the CLI, standard install date.

    The site-asset families all register the same way (seeded site,
    installed 2024-01-10) and differ only in their own flags, which
    the caller spells in ``extra``.
    """
    return site_cli(db_path, cli_network, group, "register", *extra, "--installed-on", "2024-01-10")


def site_cli(
    db_path: Path, cli_network: dict[str, int], group: str, verb: str, *extra: str
) -> dict:
    """One site-scoped CLI verb against the seeded site."""
    return cli_json(db_path, group, verb, "--site-id", str(cli_network["site"]), *extra)


def charge_point_register(
    db_path: Path, cli_network: dict[str, int], group: str, *extra: str
) -> dict:
    """Register a charge-point asset, standard install date."""
    return cli_json(
        db_path,
        group,
        "register",
        "--charge-point-id",
        str(cli_network["charge_point"]),
        *extra,
        "--installed-on",
        "2024-01-10",
    )


def make(conn: object, entity: str, **overrides: object) -> Record:
    """Create a record with sensible defaults; overrides win."""
    n = next(_counter)
    defaults: dict[str, dict[str, object]] = {
        "site": {
            "name": f"Site {n}",
            "code": f"SITE-{n}",
            "grid_capacity_kw": 400,
            "status": "active",
        },
        "charge_point": {
            "serial": f"CP-{n}",
            "max_power_kw": 150,
            "status": "online",
            "firmware_version": "1.0.0",
        },
        "connector": {"label": f"C{n}", "standard": "ccs", "max_power_kw": 150},
        "customer": {
            "name": f"Driver {n}",
            "email": f"driver{n}@example.com",
            "credit_limit_cents": 100_000,
        },
        "vehicle": {
            "plate": f"PLATE-{n}",
            "connector_standard": "ccs",
            "max_charge_kw": 120,
            "battery_capacity_kwh": 75,
        },
        "tariff": {
            "name": f"Tariff {n}",
            "energy_rate_cents_per_kwh": 45,
            "session_fee_cents": 50,
            "status": "active",
        },
        "roaming_partner": {"name": f"Partner {n}", "code": f"PARTNER-{n}", "commission_bps": 1000},
        "service_contract": {
            "vendor": f"Vendor {n}",
            "tier": "standard",
            "monthly_fee_cents": 25_000,
            "response_hours": 24,
            "starts_on": "2026-01-01",
            "ends_on": "2026-12-31",
            "status": "active",
        },
        "inspection": {"kind": "electrical", "scheduled_for": "2026-12-15"},
        "warranty_claim": {
            "vendor": f"Vendor {n}",
            "claimed_on": "2026-12-10",
            "amount_cents": 40_000,
        },
        "storage_unit": {
            "name": f"Battery {n}",
            "chemistry": "lfp",
            "capacity_kwh": 500,
            "max_discharge_kw": 250,
            "status": "online",
        },
        "storage_dispatch": {
            "direction": "discharge",
            "reason": "peak_shaving",
            "starts_at": "2026-12-10T17:00:00Z",
            "ends_at": "2026-12-10T19:00:00Z",
            "planned_energy_mwh": 400_000_000,
        },
        "renewable_certificate": {
            "source": "solar",
            "serial": f"CERT-{n}",
            "period_start": "2026-12-01",
            "period_end": "2026-12-31",
            "energy_mwh": 50_000_000_000,
        },
        "credit_note": {"amount_cents": 5_000, "reason": "goodwill"},
        "refund": {
            "amount_cents": 5_000,
            "method": "original",
            "requested_at": "2026-12-15T10:00:00Z",
        },
        "dunning_case": {"stage": "reminder", "opened_on": "2026-12-15", "amount_cents": 9_500},
        "fleet_account": {
            "code": f"FLEET-{n}",
            "name": f"Fleet {n}",
            "billing_mode": "monthly",
            "credit_limit_cents": 0,
        },
        "fleet_driver": {
            "driver_code": f"DRV-{n}",
            "name": f"Driver {n}",
            "licence_class": "car",
            "monthly_cap_cents": 20_000,
        },
        "fleet_assignment": {"starts_on": "2026-12-01", "odometer_start_km": 45_000},
        "fault": {"code": f"F-{n}", "severity": "low", "reported_at": "2026-12-10T09:00:00Z"},
        "maintenance_job": {"title": f"Job {n}", "scheduled_for": "2026-12-15"},
        "load_event": {
            "starts_at": "2026-12-10T17:00:00Z",
            "ends_at": "2026-12-10T19:00:00Z",
            "cap_kw": 200,
            "reason": "peak_shaving",
        },
        "notification": {"channel": "email", "template": "receipt"},
        "api_key": {"label": f"key-{n}"},
        "firmware_campaign": {"name": f"Campaign {n}", "target_version": "2.0.0"},
        "invoice": {"period_start": "2026-12-01", "period_end": "2026-12-31"},
        "payment": {"amount_cents": 950, "method": "card", "received_at": "2026-12-10T10:00:00Z"},
        "settlement": {"period_start": "2026-12-01", "period_end": "2026-12-31"},
        "reservation": {"starts_at": "2026-12-10T10:00:00Z", "ends_at": "2026-12-10T12:00:00Z"},
        "meter_reading": {"recorded_at": "2026-12-10T10:30:00Z", "meter_mwh": 11_000_000},
        "tariff_band": {
            "label": f"band-{n}",
            "start_minute": 60,
            "end_minute": 1439,
            "rate_cents_per_kwh": 30,
        },
        "access_credential": {
            "identifier": f"CRED-{n}",
            "kind": "rfid",
            "expires_on": "2027-12-31",
        },
        "access_grant": {"starts_on": "2026-12-01"},
        "access_attempt": {
            "attempted_at": "2026-12-02T09:00:00Z",
            "outcome": "granted",
            "reason": "ok",
        },
        "grid_constraint": {
            "kind": "import_cap",
            "limit_kw": 200,
            "starts_at": "2026-12-10T17:00:00Z",
            "ends_at": "2026-12-10T20:00:00Z",
            "source": "dso",
            "reference": f"GRID-{n}",
        },
        "flexibility_offer": {
            "direction": "reduce",
            "offered_kw": 100,
            "price_cents_per_kw": 30,
            "starts_at": "2026-12-10T17:00:00Z",
            "ends_at": "2026-12-10T20:00:00Z",
        },
        "curtailment_event": {
            "starts_at": "2026-12-10T17:00:00Z",
            "ends_at": "2026-12-10T20:00:00Z",
            "target_kw": 100,
        },
        "spare_part": {
            "sku": f"PART-{n}",
            "name": f"Part {n}",
            "category": "connector",
            "unit_cost_cents": 10_000,
            "reorder_level": 2,
        },
        "part_stock": {"on_hand": 0, "reserved": 0},
        "part_movement": {"kind": "receipt", "quantity": 1, "recorded_at": "2026-12-10T09:00:00Z"},
        "queue_policy": {},
        "queue_entry": {"connector_standard": "ccs", "joined_at": "2026-12-10T09:00:00Z"},
        "queue_offer": {"offered_at": "2026-12-10T09:05:00Z", "expires_at": "2026-12-10T09:15:00Z"},
        "payment_dispute": {
            "reason": "fraudulent",
            "amount_cents": 950,
            "opened_at": "2026-12-12T10:00:00Z",
            "evidence_due_at": "2026-12-19T10:00:00Z",
        },
        "dispute_evidence": {
            "kind": "receipt",
            "reference": "receipt-1",
            "submitted_at": "2026-12-13T10:00:00Z",
        },
        "support_ticket": {
            "category": "cannot_charge",
            "subject": "Connector will not start",
            "opened_at": "2026-12-10T09:00:00Z",
            "sla_due_at": "2026-12-11T09:00:00Z",
        },
        "ticket_message": {
            "author_kind": "customer",
            "body": "The plug will not lock.",
            "sent_at": "2026-12-10T09:05:00Z",
        },
    }
    values = {**defaults.get(entity, {}), **overrides}
    return create_record(conn, get_entity(entity), values, actor=ACTOR)  # type: ignore[arg-type]


@pytest.fixture()
def network(conn: object) -> dict[str, Record]:
    """One active site, online charge point, connector, tariff, customer."""
    site = make(conn, "site")
    charge_point = make(conn, "charge_point", site_id=site["id"])
    connector = make(conn, "connector", charge_point_id=charge_point["id"], label="A")
    tariff = make(conn, "tariff")
    customer = make(conn, "customer")
    return {
        "site": site,
        "charge_point": charge_point,
        "connector": connector,
        "tariff": tariff,
        "customer": customer,
    }


@pytest.fixture()
def cli_network(db_path: Path) -> dict[str, int]:
    """The same seed through the CLI, returning ids."""
    ids: dict[str, int] = {}
    steps = [
        (
            "site",
            [
                "site",
                "create",
                "--name",
                "Harbour",
                "--code",
                "HARBOUR",
                "--grid-capacity-kw",
                "400",
                "--status",
                "active",
            ],
        ),
        (
            "charge_point",
            [
                "charge-point",
                "create",
                "--site-id",
                "1",
                "--serial",
                "CP-1",
                "--max-power-kw",
                "150",
                "--status",
                "online",
            ],
        ),
        (
            "connector",
            [
                "connector",
                "create",
                "--charge-point-id",
                "1",
                "--label",
                "A",
                "--standard",
                "ccs",
                "--max-power-kw",
                "150",
            ],
        ),
        (
            "tariff",
            [
                "tariff",
                "create",
                "--name",
                "Standard",
                "--energy-rate-cents-per-kwh",
                "45",
                "--session-fee-cents",
                "50",
                "--status",
                "active",
            ],
        ),
        (
            "customer",
            [
                "customer",
                "create",
                "--name",
                "Ada",
                "--email",
                "ada@example.com",
                "--credit-limit-cents",
                "100000",
            ],
        ),
    ]
    for name, argv in steps:
        ids[name] = int(cli_json(db_path, *argv)["id"])
    return ids


Factory = Callable[..., Record]


DEC = (date(2026, 12, 1), date(2026, 12, 31))
DEC_ARGS = ("--from", "2026-12-01", "--to", "2026-12-31")


def completed_session(
    conn: object,
    network: dict[str, Record],
    *,
    day: int = 10,
    end_meter: int = 21_000_000,
    customer: Record | None = None,
    partner: Record | None = None,
    external_id: str | None = None,
) -> Record:
    """One completed 20 kWh session (950 cents on the default tariff).

    The single home for session seeding: customer sessions start
    directly, roaming sessions go through partner authorisation, both
    stop an hour later on the same December day.
    """
    started = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    ended = datetime(2026, 12, day, 11, 0, tzinfo=UTC)
    if partner is not None:
        session = roaming.authorize_roaming_session(
            conn,
            actor=ACTOR,  # type: ignore[arg-type]
            partner_id=rid(partner),
            connector_id=rid(network["connector"]),
            tariff_id=rid(network["tariff"]),
            start_meter_mwh=1_000_000,
            external_id=external_id or "EXT-SEED",
            started_at=started,
        )
    else:
        session = charging.start_session(
            conn,
            actor=ACTOR,  # type: ignore[arg-type]
            connector_id=rid(network["connector"]),
            tariff_id=rid(network["tariff"]),
            customer_id=rid(customer or network["customer"]),
            start_meter_mwh=1_000_000,
            started_at=started,
        )
    return charging.stop_session(
        conn,
        rid(session),
        actor=ACTOR,  # type: ignore[arg-type]
        end_meter_mwh=end_meter,
        ended_at=ended,
    )


def start_session(conn: object, network: dict[str, Record], **kw: object) -> Record:
    """Start a session on the seeded network; overrides win."""
    session_values: dict[str, object] = {
        "actor": ACTOR,
        "connector_id": rid(network["connector"]),
        "tariff_id": rid(network["tariff"]),
        "customer_id": rid(network["customer"]),
        "start_meter_mwh": 1_000_000,
        "started_at": datetime(2026, 12, 25, 10, 0, tzinfo=UTC),
    }
    session_values.update(kw)
    return charging.start_session(conn, **session_values)  # type: ignore[arg-type]


def make_many(
    conn: object, entity: str, *rows: dict[str, object], **common: object
) -> list[Record]:
    """Seed several records of one entity sharing common fields.

    Split-report tests seed a handful of rows differing in two or
    three fields; spelling the shared references and defaults on
    every make() call buried the fields each row exists to vary.
    Row values win over common ones.
    """
    return [make(conn, entity, **{**common, **row}) for row in rows]


def make_many_at(
    conn: object,
    network: dict[str, Record],
    anchor: str,
    entity: str,
    *rows: dict[str, object],
    **common: object,
) -> list[Record]:
    """Seed several records anchored to one seeded network record.

    Split-report rows hang off the seeded site, charge point or
    customer; naming that anchor once replaces the foreign-key
    line every seeding call spelled out. Explicit common values
    win over the anchor; row values win over both (make_many).
    """
    anchored = {f"{anchor}_id": rid(network[anchor]), **common}
    return make_many(conn, entity, *rows, **anchored)


def make_band(conn: object, tariff_id: int, **overrides: object) -> Record:
    """A tariff band with whole-day defaults; overrides win."""
    band_values: dict[str, object] = {
        "tariff_id": tariff_id,
        "label": "band",
        "start_minute": 0,
        "end_minute": 0,
        "rate_cents_per_kwh": 30,
    }
    band_values.update(overrides)
    return make(conn, "tariff_band", **band_values)


def book(
    conn: object, network: dict[str, Record], start: datetime, end: datetime, **kw: object
) -> Record:
    """Book the seeded connector for the seeded customer."""
    return reservations.book_reservation(
        conn,
        actor=ACTOR,
        connector_id=rid(network["connector"]),  # type: ignore[arg-type]
        customer_id=rid(network["customer"]),
        starts_at=start,
        ends_at=end,
        **kw,
    )


def generated_invoice(
    conn: object, network: dict[str, Record], customer: Record | None = None, **kw: object
) -> Record:
    """December invoice for a customer; overrides win."""
    invoice_args: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(customer or network["customer"]),
        "period_start": DEC[0],
        "period_end": DEC[1],
    }
    invoice_args.update(kw)
    return invoicing.generate_invoice(conn, **invoice_args)  # type: ignore[arg-type]


def settlement_for(conn: object, partner: Record, **kw: object) -> Record:
    """December roaming settlement for one partner."""
    return roaming.generate_settlement(
        conn,
        actor=ACTOR,
        partner_id=rid(partner),  # type: ignore[arg-type]
        period_start=DEC[0],
        period_end=DEC[1],
        **kw,
    )  # type: ignore[arg-type]


def opened_fault(
    conn: object, network: dict[str, Record], code: str, severity: str, **kw: object
) -> Record:
    """A fault opened on the seeded charge point; overrides win."""
    fault_args: dict[str, object] = {
        "actor": ACTOR,
        "charge_point_id": rid(network["charge_point"]),
        "code": code,
        "severity": severity,
    }
    fault_args.update(kw)
    return faults.open_fault(conn, **fault_args)  # type: ignore[arg-type]


def queued_notification(
    conn: object, network: dict[str, Record], channel: str, template: str, **kw: object
) -> Record:
    """A notification queued for the seeded customer; overrides win."""
    note_args: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "channel": channel,
        "template": template,
    }
    note_args.update(kw)
    return campaigns.queue_notification(conn, **note_args)  # type: ignore[arg-type]


def recorded_payment(
    conn: object, network: dict[str, Record], amount_cents: int, **kw: object
) -> Record:
    """A payment recorded for the seeded customer; overrides win."""
    pay_args: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "amount_cents": amount_cents,
        "method": "card",
    }
    pay_args.update(kw)
    return invoicing.record_payment(conn, **pay_args)  # type: ignore[arg-type]


def issued_key(conn: object, network: dict[str, Record], label: str, **kw: object) -> Record:
    """An API key issued to the seeded customer; overrides win."""
    key_args: dict[str, object] = {
        "actor": ACTOR,
        "label": label,
        "customer_id": rid(network["customer"]),
    }
    key_args.update(kw)
    return accounts.issue_api_key(conn, **key_args)  # type: ignore[arg-type]


def scheduled_job(
    conn: object,
    network: dict[str, Record],
    title: str,
    *,
    day: int = 11,
    estimated: int = 0,
    technician: str | None = None,
    fault: Record | None = None,
) -> Record:
    """A maintenance job on the seeded charge point in December."""
    return faults.schedule_maintenance(
        conn,
        actor=ACTOR,  # type: ignore[arg-type]
        charge_point_id=rid(network["charge_point"]),
        title=title,
        scheduled_for=date(2026, 12, day),
        technician=technician,
        fault_id=rid(fault) if fault is not None else None,
        estimated_cost_cents=estimated,
    )


def make_campaign(conn: object, name: str = "Winter rollout") -> Record:
    """A scheduled firmware campaign targeting version 2.0.0."""
    return campaigns.create_campaign(
        conn,
        actor=ACTOR,
        name=name,
        target_version="2.0.0",  # type: ignore[arg-type]
        scheduled_for=date(2026, 12, 28),
    )


def second_connector(
    conn: object, network: dict[str, Record], label: str = "B", kw: int = 150
) -> Record:
    """Another plug on the seeded charge point."""
    return make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label=label,
        max_power_kw=kw,
    )


def seeded_fault(
    conn: object, charge_point_id: int, code: str, severity: str, reported: datetime
) -> Record:
    return faults.open_fault(
        conn,
        actor=ACTOR,
        charge_point_id=charge_point_id,
        code=code,  # type: ignore[arg-type]
        severity=severity,
        reported_at=reported,
    )


def seeded_job(
    conn: object,
    charge_point_id: int,
    title: str,
    scheduled_for: date,
    technician: str | None,
    estimated: int,
) -> Record:
    return faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=charge_point_id,
        title=title,  # type: ignore[arg-type]
        scheduled_for=scheduled_for,
        technician=technician,
        estimated_cost_cents=estimated,
    )


def issued_invoice(
    conn: object,
    network: dict[str, Record],
    *,
    customer: Record | None = None,
    day: int = 10,
    period: tuple[date, date] = DEC,
    **kw: object,
) -> Record:
    """One completed session claimed by an issued invoice (950 cents)."""
    billed = customer or network["customer"]
    completed_session(conn, network, day=day, customer=billed)
    invoice = invoicing.generate_invoice(
        conn,
        actor=ACTOR,
        customer_id=rid(billed),  # type: ignore[arg-type]
        period_start=period[0],
        period_end=period[1],
        **kw,
    )  # type: ignore[arg-type]
    return invoicing.issue_invoice(conn, rid(invoice), actor=ACTOR)  # type: ignore[arg-type]


def paid_invoice(
    conn: object, network: dict[str, Record], **payment_kw: object
) -> tuple[Record, Record]:
    """Issued December invoice settled in full; payment overrides win."""
    invoice = issued_invoice(conn, network)
    payment = recorded_payment(conn, network, 950, invoice_id=rid(invoice), **payment_kw)
    return invoice, payment


def load_event(
    conn: object, network: dict[str, Record], starts: datetime, ends: datetime, cap_kw: int
) -> Record:
    return loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        starts_at=starts,  # type: ignore[arg-type]
        ends_at=ends,
        cap_kw=cap_kw,
        reason="peak_shaving",
    )


def seeded_booking(
    conn: object,
    network: dict[str, Record],
    customer: Record,
    starts: datetime,
    ends: datetime,
    status: str = "booked",
    hold_fee: int = 0,
    connector: Record | None = None,
) -> Record:
    """A reservation row in any status, for history-shaped reports."""
    return make(
        conn,
        "reservation",
        connector_id=rid(connector or network["connector"]),
        customer_id=rid(customer),
        starts_at=starts.strftime("%Y-%m-%dT%H:%M:%SZ"),
        ends_at=ends.strftime("%Y-%m-%dT%H:%M:%SZ"),
        status=status,
        hold_fee_cents=hold_fee,
    )


def vehicle_session(
    conn: object,
    network: dict[str, Record],
    vehicle: Record,
    day: int,
    end_meter: int,
    hours: int = 1,
) -> Record:
    """A completed December session for one vehicle on the seeded plug."""
    vehicle_started = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    started = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]),  # type: ignore[arg-type]
        customer_id=rid(network["customer"]),
        vehicle_id=rid(vehicle),
        start_meter_mwh=1_000_000,
        started_at=vehicle_started,
    )
    return charging.stop_session(
        conn,
        rid(started),
        actor=ACTOR,
        end_meter_mwh=end_meter,  # type: ignore[arg-type]
        ended_at=vehicle_started + timedelta(hours=hours),
    )


def at(day: int, hour: int = 10, minute: int = 0, month: int = 12) -> datetime:
    """A 2026 moment, December unless stated; the seeded month."""
    return datetime(2026, month, day, hour, minute, tzinfo=UTC)


def field_of(conn: object, entity: str, record_id: object, field: str) -> object:
    """One field of a record, read back through the store."""
    record = get_record(conn, get_entity(entity), int(record_id))  # type: ignore[arg-type]
    return record[field]


def customer_balance(conn: object, customer_id: object) -> object:
    """A customer's running balance in cents, read back fresh."""
    return field_of(conn, "customer", customer_id, "balance_cents")


def status_of(conn: object, entity: str, record_id: object) -> object:
    """Current status of one record, read back through the store."""
    return field_of(conn, entity, record_id, "status")


def expect(report: Record, *, hidden: tuple[str, ...] = (), **fields: object) -> None:
    """Exact report fields, plus text that must never render."""
    for field, value in fields.items():
        assert report[field] == value, field
    for text in hidden:
        assert text not in str(report)


def expect_rows(
    report: Record,
    rows_key: str,
    key: str,
    expected: dict[str, dict[str, object]],
    *,
    hidden: tuple[str, ...] = (),
    count: int | None = None,
    zero: object = None,
    **totals: object,
) -> None:
    """Exact fields per labelled row, plus report totals.

    Replaces the by-label dict plus one assert per field that every
    report test spelled out; the assertions are the same, grouped
    by the row they describe.
    """
    rows = report[rows_key]
    assert isinstance(rows, list)
    if count is not None:
        assert len(rows) == count
    by_label = {row[key]: row for row in rows}
    if zero is not None:
        assert zero in by_label, zero
        for field, value in by_label[zero].items():
            if field != key:
                assert value == 0, (zero, field, value)
    for label, fields in expected.items():
        assert label in by_label, label
        for field, value in fields.items():
            assert by_label[label][field] == value, (label, field)
    expect(report, hidden=hidden, **totals)


def fault_on(conn: object, network: dict[str, Record], **kw: object) -> Record:
    """A fault on the seeded charge point and plug; overrides win."""
    fault_values: dict[str, object] = {
        "charge_point_id": rid(network["charge_point"]),
        "connector_id": rid(network["connector"]),
    }
    fault_values.update(kw)
    return make(conn, "fault", **fault_values)


def ticket_on(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    category: str,
    subject: str,
    opened_at: datetime,
    *,
    priority: str = "normal",
    customer: bool = False,
    site: bool = False,
    charge_point: bool = False,
    customer_id: int | None = None,
    site_id: int | None = None,
) -> Record:
    """A support ticket by the test actor, linked to the seeded rows flagged."""
    return support_ops.open_ticket(
        conn,
        actor=ACTOR,
        category=category,
        subject=subject,
        opened_at=opened_at,
        priority=priority,
        customer_id=customer_id
        if customer_id is not None
        else rid(network["customer"])
        if customer
        else None,
        site_id=site_id if site_id is not None else rid(network["site"]) if site else None,
        charge_point_id=rid(network["charge_point"]) if charge_point else None,
    )


def ticket_message(
    conn: sqlite3.Connection,
    ticket: Record,
    author_kind: str,
    body: str,
    sent_at: datetime,
    *,
    internal: bool = False,
) -> Record:
    """One message on a ticket, by the test actor."""
    return support_ops.add_message(
        conn,
        rid(ticket),
        actor=ACTOR,
        author_kind=author_kind,
        body=body,
        sent_at=sent_at,
        internal=internal,
    )


def ticket_to(conn: sqlite3.Connection, ticket: Record, *targets: str) -> None:
    """Walk a ticket through each workflow state in turn."""
    for target in targets:
        support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target=target)


def payment_for(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "payment", customer_id=rid(network["customer"]), **kw)


def vehicle_for(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "vehicle", customer_id=rid(network["customer"]), **kw)


def api_key_for(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "api_key", customer_id=rid(network["customer"]), **kw)


def notification_for(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "notification", customer_id=rid(network["customer"]), **kw)


def load_event_on(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "load_event", site_id=rid(network["site"]), **kw)


def connector_on(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "connector", charge_point_id=rid(network["charge_point"]), **kw)


def type2_plug(conn: object, network: dict[str, Record]) -> Record:
    """The second plug most standard reports seed: type2 at 22 kW."""
    return connector_on(conn, network, label="T2", standard="type2", max_power_kw=22)


def target_on(conn: object, campaign: Record, charge_point: Record, **kw: object) -> Record:
    return make(
        conn, "campaign_target", campaign_id=rid(campaign), charge_point_id=rid(charge_point), **kw
    )


def reservation_on(
    conn: object,
    network: dict[str, Record],
    *,
    day: int = 10,
    hour: int = 10,
    hours: int = 1,
    customer: Record | None = None,
    connector: Record | None = None,
    status: str = "booked",
    hold_fee: int = 0,
    minutes: int = 0,
) -> Record:
    """A December reservation row on the seeded plug."""
    return seeded_booking(
        conn,
        network,
        customer or network["customer"],
        at(day, hour),
        at(day, hour + hours, minutes),
        status=status,
        hold_fee=hold_fee,
        connector=connector,
    )


def session_on(
    conn: object,
    network: dict[str, Record],
    *,
    day: int = 12,
    hour: int = 10,
    hours: int = 1,
    end_meter: int = 11_000_000,
    idle_minutes: int = 0,
    **start_kw: object,
) -> Record:
    """Start and stop one December session; start overrides win."""
    session = start_session(conn, network, started_at=at(day, hour), **start_kw)
    return charging.stop_session(
        conn,
        rid(session),
        actor=ACTOR,  # type: ignore[arg-type]
        end_meter_mwh=end_meter,
        ended_at=at(day, hour + hours),
        idle_minutes=idle_minutes,
    )


def charge_customer(
    conn: object,
    network: dict[str, Record],
    customer_id: int,
    when: datetime,
    *,
    end_meter: int = 11_000_000,
) -> Record:
    """One hour-long session for a named customer at a named moment.

    Defaults to 10 kWh from the standard start meter; callers whose
    scenario prices a larger charge pass their own end meter.
    """
    session = start_session(conn, network, customer_id=customer_id, started_at=when)
    return charging.stop_session(
        conn,
        rid(session),
        actor=ACTOR,  # type: ignore[arg-type]
        end_meter_mwh=end_meter,
        ended_at=when + timedelta(hours=1),
    )


def _merged(defaults: dict[str, object], kw: dict[str, object]) -> dict[str, object]:
    """Scenario seed defaults with call-site overrides winning."""
    return {**defaults, **kw}


def job_on(conn: object, network: dict[str, Record], **kw: object) -> Record:
    return make(conn, "maintenance_job", charge_point_id=rid(network["charge_point"]), **kw)


def tesla_model3(conn: object, network: dict[str, Record], **kw: object) -> Record:
    """The 82 kWh CCS car most vehicle reports seed."""
    return vehicle_for(
        conn,
        network,
        **_merged(
            {
                "make": "Tesla",
                "model": "Model 3",
                "battery_capacity_kwh": 82,
                "max_charge_kw": 170,
                "connector_standard": "ccs",
            },
            kw,
        ),
    )


def nissan_leaf(conn: object, customer: Record, **kw: object) -> Record:
    """The 30 kWh CHAdeMO car seeded for a second customer."""
    return make(
        conn,
        "vehicle",
        customer_id=rid(customer),
        **_merged(
            {
                "make": "Nissan",
                "model": "Leaf",
                "battery_capacity_kwh": 30,
                "max_charge_kw": 50,
                "connector_standard": "chademo",
            },
            kw,
        ),
    )


def receipt_notification(conn: object, network: dict[str, Record], **kw: object) -> Record:
    """The sent receipt email most notification reports seed."""
    return notification_for(
        conn,
        network,
        **_merged(
            {
                "channel": "email",
                "template": "receipt",
                "status": "sent",
                "payload_summary": "receipt 950",
            },
            kw,
        ),
    )


def peak_load_event(conn: object, network: dict[str, Record], **kw: object) -> Record:
    """The completed evening peak-shaving cap most load reports seed."""
    return load_event_on(
        conn,
        network,
        **_merged(
            {
                "starts_at": "2026-12-10T17:00:00Z",
                "cap_kw": 200,
                "ends_at": "2026-12-10T19:00:00Z",
                "reason": "peak_shaving",
                "status": "completed",
            },
            kw,
        ),
    )


def ops_key(conn: object, network: dict[str, Record], **kw: object) -> Record:
    """The active admin API key most key reports seed."""
    return api_key_for(
        conn,
        network,
        **_merged({"label": "ops console", "scopes": "read,admin", "status": "active"}, kw),
    )


@pytest.fixture()
def dec_session(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus one completed 10 December session.

    The 20 kWh / 950-cent session most period reports start from;
    tests that seed it first take this fixture instead of repeating
    the seed line.
    """
    return completed_session(conn, network, day=10)


@pytest.fixture()
def dec11_session(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus one completed 11 December session.

    The day after dec_session's: reports that seed a second
    December day first take this instead of repeating the seed.
    """
    return completed_session(conn, network, day=11)


@pytest.fixture()
def dec12_session(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus one completed 12 December session."""
    return completed_session(conn, network, day=12)


@pytest.fixture()
def dec13_session(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus one completed 13 December session."""
    return completed_session(conn, network, day=13)


@pytest.fixture()
def dec14_session(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus one completed 14 December session."""
    return completed_session(conn, network, day=14)


@pytest.fixture()
def dec8_invoice(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus an issued invoice for an 8 December session."""
    return issued_invoice(conn, network, day=8)


@pytest.fixture()
def customer_id(network: dict[str, Record]) -> int:
    """The seeded customer's id, stated instead of re-derived per test."""
    return rid(network["customer"])


@pytest.fixture()
def invoice(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus its issued December invoice (950 cents)."""
    return issued_invoice(conn, network)


@pytest.fixture()
def receipt(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus the standard sent receipt notification."""
    return receipt_notification(conn, network)


@pytest.fixture()
def peak_event(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus the standard completed peak load event."""
    return peak_load_event(conn, network)


@pytest.fixture()
def completed_booking(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus a completed 10 December reservation."""
    return reservation_on(conn, network, day=10, status="completed", hold_fee=500)


@pytest.fixture()
def tesla(conn: object, network: dict[str, Record]) -> Record:
    """Seeded network plus the standard Tesla Model 3 vehicle."""
    return tesla_model3(conn, network)
