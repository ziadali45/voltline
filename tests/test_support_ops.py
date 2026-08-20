"""Support tickets: SLA clock, thread behaviour and workflow."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, status_of
from voltline.domain import support_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _open(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return support_ops.open_ticket(
        conn,
        **{
            "actor": ACTOR,
            "category": "cannot_charge",
            "subject": "Connector will not start",
            "opened_at": T0,
            "customer_id": rid(network["customer"]),
            "site_id": rid(network["site"]),
            "charge_point_id": rid(network["charge_point"]),
            **kw,
        },
    )  # type: ignore[arg-type]


def test_sla_deadline_comes_from_priority(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    critical = _open(conn, network, priority="critical")
    assert critical["sla_due_at"] == "2026-12-10T10:00:00Z"
    normal = _open(conn, network, subject="Invoice question", category="payment")
    assert normal["sla_due_at"] == "2026-12-11T09:00:00Z"
    assert normal["status"] == "open"
    with pytest.raises(ValidationError):
        _open(conn, network, subject="  ")
    other_site = make(conn, "site")
    with pytest.raises(StateError) as mismatch:
        _open(conn, network, site_id=rid(other_site))
    assert mismatch.value.code == "charge_point_site"


def test_agent_reply_stamps_first_response_internal_note_does_not(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ticket = _open(conn, network)
    support_ops.add_message(
        conn,
        rid(ticket),
        actor=ACTOR,
        author_kind="agent",
        body="Checking the charge point logs.",
        internal=True,
        sent_at=T0 + timedelta(minutes=10),
    )
    refreshed = get_record(conn, get_entity("support_ticket"), rid(ticket))
    assert refreshed["first_response_at"] is None
    support_ops.add_message(
        conn,
        rid(ticket),
        actor=ACTOR,
        author_kind="agent",
        body="We see the fault; an engineer is assigned.",
        sent_at=T0 + timedelta(minutes=25),
    )
    refreshed = get_record(conn, get_entity("support_ticket"), rid(ticket))
    assert refreshed["first_response_at"] == "2026-12-10T09:25:00Z"
    with pytest.raises(ValidationError):
        support_ops.add_message(
            conn, rid(ticket), actor=ACTOR, author_kind="customer", body="secret", internal=True
        )


def test_workflow_waiting_customer_reply_and_resolution(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ticket = _open(conn, network, priority="high")
    with pytest.raises(StateError):
        support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target="in_progress")
    support_ops.assign_ticket(conn, rid(ticket), actor=ACTOR, assignee="ops-ana")
    support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target="triaged")
    support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target="in_progress")
    support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target="waiting_customer")
    support_ops.add_message(
        conn,
        rid(ticket),
        actor=ACTOR,
        author_kind="customer",
        body="Still failing after replugging.",
        sent_at=T0 + timedelta(hours=2),
    )
    assert status_of(conn, "support_ticket", rid(ticket)) == "in_progress"
    resolved = support_ops.resolve_ticket(
        conn,
        rid(ticket),
        actor=ACTOR,
        resolution="Replaced the damaged plug latch.",
        at=T0 + timedelta(hours=3),
    )
    assert resolved["sla_met"] is True
    assert resolved["resolution_minutes"] == 180
    support_ops.close_ticket(conn, rid(ticket), actor=ACTOR)
    with pytest.raises(StateError):
        support_ops.add_message(
            conn, rid(ticket), actor=ACTOR, author_kind="customer", body="It broke again."
        )


def test_reopen_within_seven_days_keeps_original_sla_clock(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ticket = _open(conn, network)
    support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target="triaged")
    support_ops.resolve_ticket(
        conn,
        rid(ticket),
        actor=ACTOR,
        resolution="Remote reset worked.",
        at=T0 + timedelta(hours=5),
    )
    reopened = support_ops.reopen_ticket(conn, rid(ticket), actor=ACTOR, at=T0 + timedelta(days=3))
    assert reopened["status"] == "in_progress"
    assert reopened["sla_due_at"] == ticket["sla_due_at"]
    assert reopened["resolution"] == "Remote reset worked."
    support_ops.resolve_ticket(
        conn,
        rid(ticket),
        actor=ACTOR,
        resolution="Reset again.",
        at=T0 + timedelta(days=3, hours=1),
    )
    with pytest.raises(StateError) as late:
        support_ops.reopen_ticket(conn, rid(ticket), actor=ACTOR, at=T0 + timedelta(days=11))
    assert late.value.code == "reopen_window_passed"


def test_sla_report_separates_breached_from_due_soon(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    critical = _open(conn, network, priority="critical")
    _open(conn, network, subject="Slow charger", priority="high")
    _open(conn, network, subject="Receipt copy", category="payment", priority="low")
    report = support_ops.sla_report(conn, at=T0 + timedelta(hours=2), due_within_hours=4)
    assert report["open_tickets"] == 3
    breached = report["breached"]
    due_soon = report["due_soon"]
    assert isinstance(breached, list) and isinstance(due_soon, list)
    assert [row["ticket_id"] for row in breached] == [critical["id"]]
    assert breached[0]["awaiting_first_response"] is True
    assert breached[0]["minutes_remaining"] == -60
    assert [row["priority"] for row in due_soon] == ["high"]


def test_ticket_report_and_customer_history(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ticket = _open(conn, network, priority="high")
    support_ops.add_message(
        conn,
        rid(ticket),
        actor=ACTOR,
        author_kind="agent",
        body="Looking into it now.",
        sent_at=T0 + timedelta(minutes=30),
    )
    support_ops.transition_ticket(conn, rid(ticket), actor=ACTOR, target="triaged")
    support_ops.resolve_ticket(
        conn, rid(ticket), actor=ACTOR, resolution="Cable replaced.", at=T0 + timedelta(hours=2)
    )
    _open(conn, network, subject="App login loop", category="account")
    report = support_ops.ticket_report(conn, *DECEMBER)
    assert report["opened"] == 2
    assert report["by_category"] == {"cannot_charge": 1, "account": 1}
    assert report["median_first_response_minutes"] == 30
    assert report["median_resolution_minutes"] == 120
    assert report["sla_met_permille"] == 1000
    history = support_ops.customer_ticket_history(conn, rid(network["customer"]))
    assert history["total_tickets"] == 2
    assert history["open_tickets"] == 1
    tickets = history["tickets"]
    assert isinstance(tickets, list)
    assert tickets[0]["status"] == "open"


def test_support_cli_roundtrip(cli_network: dict[str, int], db_path: Path) -> None:
    ticket = cli_json(
        db_path,
        "support-ticket",
        "open",
        "--category",
        "cannot_charge",
        "--subject",
        "Plug will not lock",
        "--opened-at",
        "2026-12-10T09:00:00Z",
        "--priority",
        "high",
        "--customer-id",
        str(cli_network["customer"]),
        "--site-id",
        str(cli_network["site"]),
    )
    assert ticket["sla_due_at"] == "2026-12-10T13:00:00Z"
    cli_json(db_path, "support-ticket", "transition", str(ticket["id"]), "--target", "triaged")
    cli_json(
        db_path,
        "support-ticket",
        "message",
        str(ticket["id"]),
        "--author-kind",
        "agent",
        "--body",
        "Engineer dispatched.",
        "--sent-at",
        "2026-12-10T09:20:00Z",
    )
    resolved = cli_json(
        db_path,
        "support-ticket",
        "resolve",
        str(ticket["id"]),
        "--resolution",
        "Latch replaced on site.",
        "--at",
        "2026-12-10T11:00:00Z",
    )
    assert resolved["sla_met"] is True
    sla = cli_json(
        db_path, "support-ticket", "sla-report", "--at", "2026-12-10T12:00:00Z", actor=None
    )
    assert sla["open_tickets"] == 0
    assert sla["breached"] == []
