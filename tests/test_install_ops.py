"""Install: survey pass/fail, quote totals, visit completion."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import install_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _survey(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    survey_values: dict[str, object] = {
        "actor": ACTOR,
        "customer_id": rid(network["customer"]),
        "address": "14 Palm Street",
        "survey_on": date(2026, 12, 5),
        **kw,
    }
    return install_ops.book_survey(conn, **survey_values)  # type: ignore[arg-type]


def _passed(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    survey = _survey(conn, network, **kw)
    return install_ops.record_survey(
        conn,
        rid(survey),
        actor=ACTOR,
        supply_type="single_phase",
        supply_amps=100,
        cable_run_m=12,
        findings="Consumer unit has a spare way",
    )


def _quote(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    address = kw.pop("address", None)
    survey = _passed(conn, network, **({"address": address} if address else {}))
    quote_values: dict[str, object] = {
        "actor": ACTOR,
        "charger_cents": 60_000,
        "labour_cents": 40_000,
        "materials_cents": 10_000,
        "grant_cents": 35_000,
        "issued_on": date(2026, 12, 6),
        "expires_on": date(2027, 1, 5),
        **kw,
    }
    return install_ops.draft_quote(conn, rid(survey), **quote_values)  # type: ignore[arg-type]


def _accepted(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    quote = _quote(conn, network)
    install_ops.send_quote(conn, rid(quote), actor=ACTOR)
    return install_ops.accept_quote(conn, rid(quote), actor=ACTOR, accepted_on=date(2026, 12, 10))


def test_survey_booking(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    survey = _survey(conn, network)
    assert survey["status"] == "booked"
    with pytest.raises(StateError) as duplicate:
        _survey(conn, network)
    assert duplicate.value.code == "survey_already_booked"
    cancelled_survey = install_ops.cancel_survey(conn, rid(survey), actor=ACTOR)
    assert cancelled_survey["status"] == "cancelled"
    rebooked = _survey(conn, network)
    assert rebooked["status"] == "booked"


def test_survey_pass_and_fail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    passed = _passed(conn, network)
    assert passed["status"] == "passed"
    looped = _survey(conn, network, address="9 Loop Lane")
    failed = install_ops.record_survey(
        conn,
        rid(looped),
        actor=ACTOR,
        supply_type="looped_service",
        supply_amps=100,
        cable_run_m=8,
        findings="Shared service cable",
    )
    assert failed["status"] == "failed"
    assert "unlooping" in str(failed["failure_reason"])
    weak = _survey(conn, network, address="3 Weak Way")
    weak_result = install_ops.record_survey(
        conn,
        rid(weak),
        actor=ACTOR,
        supply_type="single_phase",
        supply_amps=40,
        cable_run_m=8,
        findings="Old 40A cutout",
    )
    assert weak_result["status"] == "failed"
    with pytest.raises(StateError, match="quote against"):
        install_ops.draft_quote(
            conn,
            rid(weak),
            actor=ACTOR,
            charger_cents=1,
            labour_cents=1,
            issued_on=date(2026, 12, 6),
            expires_on=date(2027, 1, 5),
        )


def test_quote_total_and_acceptance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quote = _quote(conn, network)
    # 60000 + 40000 + 10000 - 35000 grant.
    assert quote["total_cents"] == 75_000
    with pytest.raises(StateError, match="accept"):
        install_ops.accept_quote(conn, rid(quote), actor=ACTOR, accepted_on=date(2026, 12, 10))
    install_ops.send_quote(conn, rid(quote), actor=ACTOR)
    with pytest.raises(StateError) as expired:
        install_ops.accept_quote(conn, rid(quote), actor=ACTOR, accepted_on=date(2027, 1, 6))
    assert expired.value.code == "quote_expired"
    accepted = install_ops.accept_quote(
        conn, rid(quote), actor=ACTOR, accepted_on=date(2026, 12, 10)
    )
    assert accepted["status"] == "accepted"


def test_quote_sweep_and_decline(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quote = _quote(conn, network)
    install_ops.send_quote(conn, rid(quote), actor=ACTOR)
    swept = install_ops.sweep_quotes(conn, actor=ACTOR, today=date(2027, 1, 6))
    assert swept["expired"] == 1
    second = _quote(conn, network, address="22 Second Street")
    install_ops.send_quote(conn, rid(second), actor=ACTOR)
    declined = install_ops.decline_quote(conn, rid(second), actor=ACTOR)
    assert declined["status"] == "declined"
    with pytest.raises(ValidationError) as grant:
        _quote(conn, network, address="1 Grant Road", grant_cents=999_999)
    assert grant.value.code == "grant_exceeds_quote"


def test_visit_completion(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quote = _accepted(conn, network)
    visit = install_ops.schedule_visit(
        conn,
        rid(quote),
        actor=ACTOR,
        kind="install",
        visit_on=date(2026, 12, 15),
        engineer="engineer-3",
    )
    with pytest.raises(StateError) as duplicate:
        install_ops.schedule_visit(
            conn, rid(quote), actor=ACTOR, kind="install", visit_on=date(2026, 12, 16)
        )
    assert duplicate.value.code == "visit_already_scheduled"
    with pytest.raises(ValidationError) as serial:
        install_ops.complete_visit(conn, rid(visit), actor=ACTOR, outcome_note="Installed")
    assert serial.value.code == "blank_charger_serial"
    completed = install_ops.complete_visit(
        conn,
        rid(visit),
        actor=ACTOR,
        outcome_note="Installed and tested",
        charger_serial="HC-1001",
        commissioned_kw=7,
    )
    assert completed["status"] == "completed"
    assert completed["charger_serial"] == "HC-1001"


def test_visit_fail_cancel(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quote = _accepted(conn, network)
    visit = install_ops.schedule_visit(
        conn, rid(quote), actor=ACTOR, kind="install", visit_on=date(2026, 12, 15)
    )
    failed = install_ops.fail_visit(conn, rid(visit), actor=ACTOR, reason="consumer unit unsafe")
    assert failed["status"] == "failed"
    rebooked = install_ops.schedule_visit(
        conn, rid(quote), actor=ACTOR, kind="install", visit_on=date(2026, 12, 22)
    )
    cancelled_visit = install_ops.cancel_visit(conn, rid(rebooked), actor=ACTOR)
    assert cancelled_visit["status"] == "cancelled"


def test_customer_view_due_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    quote = _accepted(conn, network)
    install_ops.schedule_visit(
        conn,
        rid(quote),
        actor=ACTOR,
        kind="install",
        visit_on=date(2026, 12, 15),
        engineer="engineer-3",
    )
    view = install_ops.customer_installations(conn, rid(network["customer"]), date(2026, 12, 12))
    assert view["accepted_cents"] == 75_000
    assert view["visits"] == 1
    due = install_ops.visits_due(conn, date(2026, 12, 12), within_days=14)
    assert due["visit_count"] == 1
    assert due["due"][0]["address"] == "14 Palm Street"  # type: ignore[index]
    report = install_ops.install_report(conn, *DECEMBER)
    assert report["survey_pass_permille"] == 1000
    assert report["quote_conversion_permille"] == 1000


def test_install_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    survey = cli_json(
        db_path,
        "installation-survey",
        "book",
        "--customer-id",
        "1",
        "--address",
        "14 Palm Street",
        "--survey-on",
        "2026-12-05",
    )
    survey_id = str(survey["id"])
    recorded = cli_json(
        db_path,
        "installation-survey",
        "record",
        survey_id,
        "--supply-type",
        "single_phase",
        "--supply-amps",
        "100",
        "--cable-run-m",
        "12",
        "--findings",
        "Spare way available",
    )
    assert recorded["status"] == "passed"
    quote = cli_json(
        db_path,
        "installation-survey",
        "draft-quote",
        survey_id,
        "--charger-cents",
        "60000",
        "--labour-cents",
        "40000",
        "--issued-on",
        "2026-12-06",
        "--expires-on",
        "2027-01-05",
        "--grant-cents",
        "35000",
    )
    assert quote["total_cents"] == 65_000
    quote_id = str(quote["id"])
    cli_json(db_path, "installation-quote", "send", quote_id)
    cli_json(db_path, "installation-quote", "accept", quote_id, "--accepted-on", "2026-12-10")
    visit = cli_json(
        db_path,
        "installation-quote",
        "schedule-visit",
        quote_id,
        "--kind",
        "install",
        "--visit-on",
        "2026-12-15",
    )
    completed = cli_json(
        db_path,
        "installation-visit",
        "complete",
        str(visit["id"]),
        "--outcome-note",
        "Installed",
        "--charger-serial",
        "HC-1",
        "--commissioned-kw",
        "7",
    )
    assert completed["status"] == "completed"
