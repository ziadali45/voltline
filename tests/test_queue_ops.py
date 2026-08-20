"""Site queue: joining, fair offers, answers, expiry and reports."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, status_of
from voltline.domain import queue_ops, queue_reports
from voltline.errors import ConflictError, StateError
from voltline.store import Record, rid

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def _join(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    customer: Record | None = None,
    *,
    minutes: int = 0,
    **kw: object,
) -> Record:
    return queue_ops.join_queue(
        conn,
        **{
            "actor": ACTOR,
            "customer_id": rid(customer or network["customer"]),
            "site_id": rid(network["site"]),
            "connector_standard": "ccs",
            "joined_at": T0 + timedelta(minutes=minutes),
            **kw,
        },
    )  # type: ignore[arg-type]


def _offer(conn: sqlite3.Connection, network: dict[str, Record], minutes: int = 5) -> Record:
    return queue_ops.offer_next(
        conn, actor=ACTOR, site_id=rid(network["site"]), at=T0 + timedelta(minutes=minutes)
    )


def test_join_refuses_duplicate_suspended_and_wrong_vehicle(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    entry = _join(conn, network)
    assert entry["status"] == "waiting"
    with pytest.raises(ConflictError) as duplicate:
        _join(conn, network, minutes=1)
    assert duplicate.value.code == "queue_duplicate"

    suspended = make(conn, "customer", status="suspended")
    with pytest.raises(StateError):
        _join(conn, network, suspended, minutes=2)

    queued_customer = make(conn, "customer")
    vehicle = make(conn, "vehicle", customer_id=rid(queued_customer))
    with pytest.raises(StateError) as owner:
        _join(
            conn,
            network,
            queued_customer,
            minutes=3,
            vehicle_id=rid(make(conn, "vehicle", customer_id=rid(network["customer"]))),
        )
    assert owner.value.code == "vehicle_owner"
    chademo = make(conn, "vehicle", customer_id=rid(queued_customer), connector_standard="chademo")
    with pytest.raises(StateError) as mismatch:
        _join(conn, network, queued_customer, minutes=4, vehicle_id=rid(chademo))
    assert mismatch.value.code == "plug_mismatch"
    assert vehicle["connector_standard"] == "ccs"


def test_offer_goes_to_priority_entry_and_reserves_connector(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    standard = _join(conn, network, minutes=0)
    priority_customer = make(conn, "customer")
    priority = _join(conn, network, priority_customer, minutes=4, priority="accessibility")
    result = _offer(conn, network, minutes=5)
    assert result["offered"] is True
    assert result["queue_entry_id"] == priority["id"]
    assert result["connector_id"] == network["connector"]["id"]
    assert result["expires_at"] == "2026-12-10T09:15:00Z"
    assert status_of(conn, "queue_entry", rid(priority)) == "offered"
    assert status_of(conn, "queue_entry", rid(standard)) == "waiting"
    assert status_of(conn, "connector", rid(network["connector"])) == "reserved"

    second = _offer(conn, network, minutes=6)
    assert second == {
        "site_id": rid(network["site"]),
        "offered": False,
        "reason": "no_connector_available",
        "waiting": 1,
    }


def test_offer_skips_entries_no_free_connector_can_serve(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    hungry = _join(conn, network, minutes=0, min_power_kw=350)
    later_customer = make(conn, "customer")
    later = _join(conn, network, later_customer, minutes=1, min_power_kw=100)
    result = _offer(conn, network)
    assert result["queue_entry_id"] == later["id"]
    assert status_of(conn, "queue_entry", rid(hungry)) == "waiting"

    queue_ops.respond_offer(
        conn,
        rid(result["offer"]),  # type: ignore[arg-type]
        actor=ACTOR,
        accept=False,
        at=T0 + timedelta(minutes=6),
    )
    unmatched = _offer(conn, network, minutes=7)
    # The later entry requeued and is offered again; the 350 kW
    # entry still cannot be served by the 150 kW connector.
    assert unmatched["queue_entry_id"] == later["id"]


def test_accept_then_fulfil_closes_wait_and_charges(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    entry = _join(conn, network)
    offer = _offer(conn, network)
    answered = queue_ops.respond_offer(
        conn,
        rid(offer["offer"]),
        actor=ACTOR,
        accept=True,  # type: ignore[arg-type]
        at=T0 + timedelta(minutes=8),
    )
    assert answered["entry_status"] == "accepted"
    assert status_of(conn, "connector", rid(network["connector"])) == "reserved"
    done = queue_ops.fulfil_entry(conn, rid(entry), actor=ACTOR, at=T0 + timedelta(minutes=21))
    assert done["wait_minutes"] == 21
    assert status_of(conn, "queue_entry", rid(entry)) == "fulfilled"
    assert status_of(conn, "connector", rid(network["connector"])) == "charging"
    position = queue_reports.site_queue_report(
        conn, rid(network["site"]), at=T0 + timedelta(minutes=30)
    )
    assert position["fulfilled"] == 1
    assert position["median_wait_minutes"] == 21
    assert position["offer_acceptance_permille"] == 1000


def test_decline_requeues_until_offer_allowance_ends(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    queue_ops.set_queue_policy(
        conn, actor=ACTOR, site_id=rid(network["site"]), max_offers_per_entry=2, offer_ttl_minutes=5
    )
    entry = _join(conn, network)
    first = _offer(conn, network, minutes=1)
    declined = queue_ops.respond_offer(
        conn,
        rid(first["offer"]),
        actor=ACTOR,
        accept=False,  # type: ignore[arg-type]
        at=T0 + timedelta(minutes=2),
    )
    assert declined["entry_status"] == "waiting"
    assert status_of(conn, "connector", rid(network["connector"])) == "available"

    second = _offer(conn, network, minutes=3)
    assert second["expires_at"] == "2026-12-10T09:08:00Z"
    declined_again = queue_ops.respond_offer(
        conn,
        rid(second["offer"]),
        actor=ACTOR,
        accept=False,  # type: ignore[arg-type]
        at=T0 + timedelta(minutes=4),
    )
    assert declined_again["entry_status"] == "expired"
    assert status_of(conn, "queue_entry", rid(entry)) == "expired"
    assert _offer(conn, network, minutes=5)["reason"] == "queue_empty"


def test_expire_sweep_requeues_then_closes_and_late_answer_refused(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    queue_ops.set_queue_policy(
        conn, actor=ACTOR, site_id=rid(network["site"]), max_offers_per_entry=2, offer_ttl_minutes=5
    )
    entry = _join(conn, network)
    first = _offer(conn, network, minutes=0)
    with pytest.raises(StateError) as late:
        queue_ops.respond_offer(
            conn,
            rid(first["offer"]),
            actor=ACTOR,
            accept=True,  # type: ignore[arg-type]
            at=T0 + timedelta(minutes=6),
        )
    assert late.value.code == "offer_expired"

    swept = queue_ops.expire_offers(
        conn, actor=ACTOR, site_id=rid(network["site"]), at=T0 + timedelta(minutes=6)
    )
    assert swept["requeued_entry_ids"] == [entry["id"]]
    assert swept["closed_entry_ids"] == []
    assert status_of(conn, "connector", rid(network["connector"])) == "available"

    _offer(conn, network, minutes=7)
    swept_again = queue_ops.expire_offers(
        conn, actor=ACTOR, site_id=rid(network["site"]), at=T0 + timedelta(minutes=13)
    )
    assert swept_again["closed_entry_ids"] == [entry["id"]]
    assert status_of(conn, "queue_entry", rid(entry)) == "expired"


def test_policy_bounds_full_and_paused_queue(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    queue_ops.set_queue_policy(conn, actor=ACTOR, site_id=rid(network["site"]), max_waiting=1)
    _join(conn, network)
    with pytest.raises(ConflictError) as full:
        _join(conn, network, make(conn, "customer"), minutes=1)
    assert full.value.code == "queue_full"

    queue_ops.set_queue_policy(conn, actor=ACTOR, site_id=rid(network["site"]), status="paused")
    with pytest.raises(StateError) as paused:
        _join(conn, network, make(conn, "customer"), minutes=2)
    assert paused.value.code == "queue_paused"
    with pytest.raises(StateError):
        _offer(conn, network, minutes=3)


def test_cancel_offered_entry_frees_connector(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    entry = _join(conn, network)
    _offer(conn, network)
    cancelled_entry = queue_ops.cancel_entry(
        conn, rid(entry), actor=ACTOR, at=T0 + timedelta(minutes=7), reason="changed plans"
    )
    assert cancelled_entry["status"] == "cancelled"
    assert cancelled_entry["close_reason"] == "changed plans"
    assert status_of(conn, "connector", rid(network["connector"])) == "available"
    with pytest.raises(StateError):
        queue_ops.cancel_entry(conn, rid(entry), actor=ACTOR)


def test_position_and_wait_time_reports_use_fulfilled_history(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    first = _join(conn, network, minutes=0)
    offer = _offer(conn, network, minutes=2)
    queue_ops.respond_offer(
        conn,
        rid(offer["offer"]),
        actor=ACTOR,  # type: ignore[arg-type]
        accept=True,
        at=T0 + timedelta(minutes=3),
    )
    queue_ops.fulfil_entry(conn, rid(first), actor=ACTOR, at=T0 + timedelta(minutes=20))
    # Free the connector again for the waiting pair behind it.
    from voltline.domain.common import apply

    apply(conn, "connector", rid(network["connector"]), ACTOR, status="available")

    ahead = _join(conn, network, make(conn, "customer"), minutes=22)
    behind = _join(conn, network, make(conn, "customer"), minutes=24)
    position = queue_reports.queue_position(conn, rid(behind), at=T0 + timedelta(minutes=30))
    assert position["ahead"] == 1
    assert position["position"] == 2
    assert position["waited_minutes"] == 6
    assert position["median_wait_minutes"] == 20
    assert position["estimated_wait_minutes"] == 20
    assert (
        queue_reports.queue_position(conn, rid(ahead), at=T0 + timedelta(minutes=30))["position"]
        == 1
    )

    report = queue_reports.wait_time_report(conn, *DECEMBER, rid(network["site"]))
    assert report["fulfilled"] == 1
    assert report["median_wait_minutes"] == 20
    assert report["p90_wait_minutes"] == 20
    by_priority = report["by_priority"]
    assert isinstance(by_priority, dict)
    assert by_priority["standard"]["fulfilled"] == 1
    assert by_priority["fleet"]["median_wait_minutes"] is None


def test_queue_cli_roundtrip(cli_network: dict[str, int], db_path: Path) -> None:
    joined = cli_json(
        db_path,
        "queue-entry",
        "join",
        "--customer-id",
        str(cli_network["customer"]),
        "--site-id",
        str(cli_network["site"]),
        "--connector-standard",
        "ccs",
        "--joined-at",
        "2026-12-10T09:00:00Z",
    )
    assert joined["status"] == "waiting"
    offered = cli_json(
        db_path,
        "queue-entry",
        "offer-next",
        "--site-id",
        str(cli_network["site"]),
        "--at",
        "2026-12-10T09:05:00Z",
    )
    assert offered["offered"] is True
    offer = offered["offer"]
    assert isinstance(offer, dict)
    answered = cli_json(
        db_path,
        "queue-offer",
        "respond",
        str(offer["id"]),
        "--accept",
        "true",
        "--at",
        "2026-12-10T09:07:00Z",
    )
    assert answered["entry_status"] == "accepted"
    report = cli_json(
        db_path,
        "queue-entry",
        "report",
        "--site-id",
        str(cli_network["site"]),
        "--at",
        "2026-12-10T09:10:00Z",
        actor=None,
    )
    assert report["entries_by_status"] == {"accepted": 1}
    assert report["offers_by_status"] == {"accepted": 1}
