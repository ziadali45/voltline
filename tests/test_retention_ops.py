"""Retention: accepting an offer saves the customer."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import retention_ops
from voltline.store import Record, rid


def test_offer_acceptance_saves(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    risk = retention_ops.flag_risk(
        conn,
        actor=ACTOR,
        customer_id=rid(network["customer"]),
        risk_score=820,
        signal="no session in 60 days",
        flagged_on=date(2026, 12, 1),
    )
    offer = retention_ops.make_offer(
        conn,
        rid(risk),
        actor=ACTOR,
        discount_cents=2000,
        valid_days=14,
        offered_on=date(2026, 12, 2),
    )
    assert str(offer["expires_on"]) == "2026-12-16"
    retention_ops.decide_offer(conn, rid(offer), actor=ACTOR, accepted=True)
    status = conn.execute("SELECT status FROM churn_risks WHERE id = ?", (rid(risk),)).fetchone()[
        "status"
    ]
    assert status == "saved"
    report = retention_ops.retention_report(conn, *DECEMBER)
    assert report["acceptance_permille"] == 1000
    assert report["discount_cents"] == 2000
    assert report["risks_by_status"] == {"saved": 1}
    assert (
        refusal_code(
            lambda: retention_ops.decide_offer(conn, rid(offer), actor=ACTOR, accepted=False)
        )
        == "invalid_state"
    )
    assert (
        refusal_code(
            lambda: retention_ops.flag_risk(
                conn,
                actor=ACTOR,
                risk_score=1001,
                customer_id=rid(network["customer"]),
                signal="score out of range",
                flagged_on=date(2026, 12, 3),
            )
        )
        == "bad_risk_score"
    )


def test_retention_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    risk = cli_json(
        db_path,
        "churn-risk",
        "flag",
        "--customer-id",
        str(cli_network["customer"]),
        "--risk-score",
        "700",
        "--signal",
        "declining use",
        "--flagged-on",
        "2026-12-01",
    )
    assert risk["status"] == "flagged"
