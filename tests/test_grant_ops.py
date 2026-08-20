"""Grants: share capped per claim, budget committed on approval."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import grant_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _programme(conn: sqlite3.Connection, **kw: object) -> Record:
    programme_values: dict[str, object] = {
        "actor": ACTOR,
        "name": "Depot charging fund",
        "funder": "City transport authority",
        "budget_cents": 1000000,
        "share_bps": 4000,
        "cap_cents": 300000,
        "opens_on": date(2026, 12, 1),
        "closes_on": date(2027, 6, 30),
        **kw,
    }
    programme = grant_ops.create_programme(conn, **programme_values)  # type: ignore[arg-type]
    return grant_ops.set_programme_status(conn, rid(programme), actor=ACTOR, status="open")


def _claim(
    conn: sqlite3.Connection, network: dict[str, Record], programme: Record, eligible: int = 1000000
) -> Record:
    return grant_ops.submit_claim(
        conn,
        rid(programme),
        actor=ACTOR,
        site_id=rid(network["site"]),
        eligible_cents=eligible,
        submitted_on=date(2026, 12, 10),
    )


def test_approval_caps_and_commits(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    programme = _programme(conn)
    capped = grant_ops.approve_claim(conn, rid(_claim(conn, network, programme)), actor=ACTOR)
    # 40% of 1000000 is 400000, capped at 300000.
    assert capped["grant_cents"] == 300000
    second = grant_ops.approve_claim(
        conn, rid(_claim(conn, network, programme, 500000)), actor=ACTOR
    )
    assert second["grant_cents"] == 200000
    summary = grant_ops.programme_summary(conn, rid(programme))
    assert summary["committed_cents"] == 500000
    assert summary["remaining_cents"] == 500000
    big = _claim(conn, network, programme, 2000000)
    grant_ops.approve_claim(conn, rid(big), actor=ACTOR)
    over = _claim(conn, network, programme, 1000000)
    with pytest.raises(StateError) as budget:
        grant_ops.approve_claim(conn, rid(over), actor=ACTOR)
    assert budget.value.code == "budget_exhausted"


def test_tranches_release_to_paid(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    programme = _programme(conn)
    claim = grant_ops.approve_claim(
        conn, rid(_claim(conn, network, programme, 500000)), actor=ACTOR
    )
    first = grant_ops.add_tranche(
        conn,
        rid(claim),
        actor=ACTOR,
        milestone="Groundworks complete",
        share_bps=5000,
        due_on=date(2027, 2, 1),
    )
    assert first["amount_cents"] == 100000
    with pytest.raises(ValidationError) as exceed:
        grant_ops.add_tranche(
            conn,
            rid(claim),
            actor=ACTOR,
            milestone="Too much",
            share_bps=5001,
            due_on=date(2027, 3, 1),
        )
    assert exceed.value.code == "tranches_exceed_grant"
    second = grant_ops.add_tranche(
        conn,
        rid(claim),
        actor=ACTOR,
        milestone="Chargers live",
        share_bps=5000,
        due_on=date(2027, 4, 1),
    )
    grant_ops.release_tranche(conn, rid(first), actor=ACTOR, released_on=date(2027, 2, 2))
    due = grant_ops.tranches_due(conn, date(2027, 3, 15), within_days=30)
    assert due["tranche_count"] == 1
    grant_ops.release_tranche(conn, rid(second), actor=ACTOR, released_on=date(2027, 4, 2))
    summary = grant_ops.programme_summary(conn, rid(programme))
    assert summary["paid_cents"] == 200000
    report = grant_ops.grant_report(conn, *DECEMBER)
    assert report["grant_permille"] == 400


def test_grant_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    programme = cli_json(
        db_path,
        "grant-programme",
        "open-programme",
        "--name",
        "Depot charging fund",
        "--funder",
        "City authority",
        "--budget-cents",
        "1000000",
        "--share-bps",
        "4000",
        "--cap-cents",
        "300000",
        "--opens-on",
        "2026-12-01",
        "--closes-on",
        "2027-06-30",
    )
    programme_id = str(programme["id"])
    cli_json(db_path, "grant-programme", "set-status", programme_id, "--status", "open")
    claim = cli_json(
        db_path,
        "grant-programme",
        "claim",
        programme_id,
        "--site-id",
        "1",
        "--eligible-cents",
        "500000",
        "--submitted-on",
        "2026-12-10",
    )
    approved = cli_json(db_path, "grant-claim", "approve", str(claim["id"]))
    assert approved["grant_cents"] == 200000
    summary = cli_json(db_path, "grant-programme", "summary", programme_id)
    assert summary["remaining_cents"] == 800000


def test_grant_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as share:
        _programme(conn, share_bps=0)
    assert share.value.code == "bad_share_bps"
    with pytest.raises(ValidationError) as window:
        _programme(conn, opens_on=date(2027, 7, 1), closes_on=date(2027, 6, 30))
    assert window.value.code == "programme_window_inverted"
    programme = _programme(conn)
    with pytest.raises(ValidationError) as status:
        grant_ops.set_programme_status(conn, rid(programme), actor=ACTOR, status="draft")
    assert status.value.code == "bad_programme_status"
    claim = _claim(conn, network, programme, 500000)
    rejected = grant_ops.reject_claim(conn, rid(claim), actor=ACTOR, reason="ineligible costs")
    assert rejected["status"] == "rejected"
    with pytest.raises(ValidationError) as outside:
        grant_ops.submit_claim(
            conn,
            rid(programme),
            actor=ACTOR,
            site_id=rid(network["site"]),
            eligible_cents=100,
            submitted_on=date(2027, 7, 1),
        )
    assert outside.value.code == "claim_outside_window"


def test_grant_trend_empty_estate(conn: sqlite3.Connection) -> None:
    grant_trend = grant_ops.grant_trend(conn, *DECEMBER)
    assert grant_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert grant_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert grant_trend["period_days"] == 31
    assert grant_trend["claims_current"] == 0
    assert grant_trend["claims_delta"] == 0
    assert grant_trend["eligible_cents_current"] == 0
    assert grant_trend["eligible_cents_delta"] == 0
    assert grant_trend["grant_cents_current"] == 0
    assert grant_trend["grant_cents_delta"] == 0
    assert grant_trend["metrics_up"] == 0
    assert grant_trend["metrics_down"] == 0
    assert grant_trend["metrics_flat"] == 4


def test_grant_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as grant_trend_refusal:
        grant_ops.grant_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert grant_trend_refusal.value.code == "bad_period"


def test_grant_trend_cli(db_path: Path) -> None:
    grant_trend_code, grant_trend_payload, grant_trend_err = run_json(
        db_path, "grant-claim", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert grant_trend_code == 0, grant_trend_err
    assert isinstance(grant_trend_payload, dict)
    assert grant_trend_payload["period_days"] == 31
    assert grant_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert grant_trend_payload["metrics_flat"] == 4
