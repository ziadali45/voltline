"""Onboarding: checks gate go-live."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import onboarding_ops
from voltline.errors import StateError
from voltline.store import rid


def test_go_live_gate(conn: sqlite3.Connection) -> None:
    partner = onboarding_ops.start_onboarding(
        conn,
        actor=ACTOR,
        partner_name="HostCo",
        contact_email="ops@host.example",
        started_on=date(2026, 12, 1),
    )
    check = onboarding_ops.add_check(
        conn, rid(partner), actor=ACTOR, kind="contract", owner="Legal", due_on=date(2026, 12, 10)
    )
    with pytest.raises(StateError) as blocked:
        onboarding_ops.go_live(conn, rid(partner), actor=ACTOR, live_on=date(2026, 12, 11))
    assert blocked.value.code == "checks_block_go_live"
    onboarding_ops.decide_check(
        conn, rid(check), actor=ACTOR, outcome="passed", decided_on=date(2026, 12, 10)
    )
    live = onboarding_ops.go_live(conn, rid(partner), actor=ACTOR, live_on=date(2026, 12, 12))
    assert live["status"] == "live"


def test_onboarding_cli(db_path: Path) -> None:
    partner = cli_json(
        db_path,
        "partner-onboarding",
        "start",
        "--partner-name",
        "HostCo",
        "--contact-email",
        "ops@host.example",
        "--started-on",
        "2026-12-01",
    )
    assert partner["status"] == "started"
