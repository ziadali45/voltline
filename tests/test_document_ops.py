"""Documents: one current version at a time."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import document_ops
from voltline.errors import VoltlineError
from voltline.store import rid


def test_version_supersession(conn: sqlite3.Connection) -> None:
    document = document_ops.register_document(
        conn,
        actor=ACTOR,
        title="Safety policy",
        kind="policy",
        owner="Ops",
        review_due_on=date(2027, 6, 1),
    )
    first = document_ops.add_version(
        conn, rid(document), actor=ACTOR, storage_ref="docs/v1.pdf", checksum="aaa"
    )
    document_ops.approve_version(conn, rid(first), actor=ACTOR, approved_on=date(2026, 12, 1))
    second = document_ops.add_version(
        conn, rid(document), actor=ACTOR, storage_ref="docs/v2.pdf", checksum="bbb"
    )
    assert second["version"] == 2
    document_ops.approve_version(conn, rid(second), actor=ACTOR, approved_on=date(2026, 12, 20))
    current = conn.execute(
        "SELECT status, current_version FROM document_records WHERE id = ?", (rid(document),)
    ).fetchone()
    assert current["current_version"] == 2
    approved = conn.execute(
        "SELECT COUNT(*) AS n FROM document_versions WHERE status = 'approved'"
    ).fetchone()["n"]
    assert approved == 1
    due = document_ops.reviews_due(conn, date(2027, 5, 15), within_days=30)
    assert due["document_count"] == 1
    assert (
        refusal_code(
            lambda: document_ops.approve_version(
                conn, rid(second), actor=ACTOR, approved_on=date(2026, 12, 21)
            )
        )
        == "invalid_state"
    )
    assert (
        refusal_code(
            lambda: document_ops.add_version(
                conn, rid(document), actor=ACTOR, storage_ref="docs/v3.pdf", checksum="  "
            )
        )
        == "blank_checksum"
    )


def test_document_cli(db_path: Path) -> None:
    document = cli_json(
        db_path,
        "document-record",
        "register",
        "--title",
        "Manual",
        "--kind",
        "manual",
        "--owner",
        "Ops",
        "--review-due-on",
        "2027-06-01",
    )
    assert document["status"] == "draft"


def test_document_trend_empty_estate(conn: sqlite3.Connection) -> None:
    document_trend = document_ops.document_trend(conn, *DECEMBER)
    assert document_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert document_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert document_trend["period_days"] == 31
    assert document_trend["document_count_current"] == 0
    assert document_trend["document_count_delta"] == 0
    assert document_trend["metrics_up"] == 0
    assert document_trend["metrics_down"] == 0
    assert document_trend["metrics_flat"] == 1


def test_document_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as document_trend_refusal:
        document_ops.document_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert document_trend_refusal.value.code == "bad_period"


def test_document_trend_cli(db_path: Path) -> None:
    document_trend_code, document_trend_payload, document_trend_err = run_json(
        db_path, "document-record", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert document_trend_code == 0, document_trend_err
    assert isinstance(document_trend_payload, dict)
    assert document_trend_payload["period_days"] == 31
    assert document_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert document_trend_payload["metrics_flat"] == 1
