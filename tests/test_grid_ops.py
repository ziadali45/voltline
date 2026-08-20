"""Grid constraints, flexibility offers and curtailment delivery."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, expect, make, status_of
from voltline.domain import grid_ops
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid

START = datetime(2026, 12, 10, 17, tzinfo=UTC)
END = datetime(2026, 12, 10, 20, tzinfo=UTC)


def _constraint(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return grid_ops.announce_constraint(
        conn,
        **{
            "actor": ACTOR,
            "site_id": rid(network["site"]),
            "kind": "import_cap",
            "limit_kw": 200,
            "starts_at": START,
            "ends_at": END,
            "source": "dso",
            "reference": "DSO-CAP-4410",
            **kw,
        },
    )  # type: ignore[arg-type]


def test_constraint_window_and_overlap(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cap = _constraint(conn, network)
    expect(
        cap,
        status="announced",
        kind="import_cap",
        limit_kw=200,
        starts_at="2026-12-10T17:00:00Z",
        reference="DSO-CAP-4410",
    )
    with pytest.raises(ConflictError, match="already caps"):
        _constraint(
            conn,
            network,
            reference="DSO-CAP-4411",
            starts_at=datetime(2026, 12, 10, 19, tzinfo=UTC),
            ends_at=datetime(2026, 12, 10, 22, tzinfo=UTC),
        )
    with pytest.raises(ConflictError, match="does not include"):
        grid_ops.activate_constraint(
            conn, rid(cap), actor=ACTOR, moment=datetime(2026, 12, 10, 16, tzinfo=UTC)
        )
    active = grid_ops.activate_constraint(
        conn, rid(cap), actor=ACTOR, moment=datetime(2026, 12, 10, 17, 30, tzinfo=UTC)
    )
    expect(active, status="active")
    swept = grid_ops.sweep_expired_constraints(
        conn, actor=ACTOR, moment=datetime(2026, 12, 10, 20, tzinfo=UTC)
    )
    expect(swept, expired=1, limit_kw_total=200)
    assert status_of(conn, "grid_constraint", rid(cap)) == "expired"


def test_flexibility_offer_settlement(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cap = _constraint(conn, network)
    offer = grid_ops.offer_flexibility(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        direction="reduce",
        offered_kw=120,
        price_cents_per_kw=35,
        starts_at=START,
        ends_at=END,
        grid_constraint_id=rid(cap),
    )
    expect(offer, status="offered", offered_kw=120, price_cents_per_kw=35)
    with pytest.raises(ValidationError, match="outside offered"):
        grid_ops.accept_offer(conn, rid(offer), actor=ACTOR, accepted_kw=121)
    accepted = grid_ops.accept_offer(conn, rid(offer), actor=ACTOR, accepted_kw=100)
    expect(accepted, status="accepted", accepted_kw=100)
    with pytest.raises(ConflictError, match="does not include"):
        grid_ops.dispatch_offer(
            conn, rid(offer), actor=ACTOR, moment=datetime(2026, 12, 10, 16, tzinfo=UTC)
        )
    grid_ops.dispatch_offer(
        conn, rid(offer), actor=ACTOR, moment=datetime(2026, 12, 10, 18, tzinfo=UTC)
    )
    settled = grid_ops.settle_offer(conn, rid(offer), actor=ACTOR, delivered_kw=80)
    expect(settled, status="settled", delivered_kw=80, settled_cents=2_800)
    with pytest.raises(StateError):
        grid_ops.settle_offer(conn, rid(offer), actor=ACTOR, delivered_kw=1)


def test_offer_outside_constraint_refused(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cap = _constraint(conn, network)
    with pytest.raises(ConflictError, match="outside the constraint"):
        grid_ops.offer_flexibility(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            direction="reduce",
            offered_kw=50,
            price_cents_per_kw=20,
            starts_at=datetime(2026, 12, 10, 16, tzinfo=UTC),
            ends_at=END,
            grid_constraint_id=rid(cap),
        )
    other_site = make(conn, "site", code="GRID-OTHER", status="active")
    with pytest.raises(ConflictError, match="different site"):
        grid_ops.offer_flexibility(
            conn,
            actor=ACTOR,
            site_id=rid(other_site),
            direction="increase",
            offered_kw=50,
            price_cents_per_kw=20,
            starts_at=START,
            ends_at=END,
            grid_constraint_id=rid(cap),
        )


def test_curtailment_delivery_and_summary(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cap = _constraint(conn, network)
    grid_ops.activate_constraint(
        conn, rid(cap), actor=ACTOR, moment=datetime(2026, 12, 10, 17, 5, tzinfo=UTC)
    )
    with pytest.raises(ValidationError, match="outside constraint limit"):
        grid_ops.schedule_curtailment(
            conn,
            actor=ACTOR,
            grid_constraint_id=rid(cap),
            starts_at=START,
            ends_at=END,
            target_kw=201,
        )
    event = grid_ops.schedule_curtailment(
        conn,
        actor=ACTOR,
        grid_constraint_id=rid(cap),
        starts_at=START,
        ends_at=END,
        target_kw=150,
        notes="evening peak shave",
    )
    expect(event, status="scheduled", target_kw=150, notes="evening peak shave")
    grid_ops.start_curtailment(
        conn, rid(event), actor=ACTOR, moment=datetime(2026, 12, 10, 17, 10, tzinfo=UTC)
    )
    done = grid_ops.complete_curtailment(
        conn, rid(event), actor=ACTOR, achieved_kw=120, rate_cents_per_kw=40
    )
    expect(done, status="failed", achieved_kw=120, compensation_cents=4_800)
    summary = grid_ops.grid_summary(conn, rid(network["site"]))
    expect(
        summary,
        active_constraints=1,
        accepted_kw=0,
        settled_cents=0,
        achieved_kw=120,
        compensation_cents=4_800,
    )


def test_grid_cli_roundtrip(db_path: Path, cli_network: dict[str, int]) -> None:
    announced = cli_json(
        db_path,
        "grid-constraint",
        "announce",
        "--site-id",
        "1",
        "--kind",
        "import_cap",
        "--limit-kw",
        "180",
        "--starts-at",
        "2026-12-10T17:00:00Z",
        "--ends-at",
        "2026-12-10T20:00:00Z",
        "--source",
        "dso",
        "--reference",
        "DSO-CLI-1",
    )
    expect(announced, status="announced", limit_kw=180, reference="DSO-CLI-1")
    offered = cli_json(
        db_path,
        "flexibility-offer",
        "offer",
        "--site-id",
        "1",
        "--direction",
        "reduce",
        "--offered-kw",
        "90",
        "--price-cents-per-kw",
        "30",
        "--starts-at",
        "2026-12-10T17:00:00Z",
        "--ends-at",
        "2026-12-10T20:00:00Z",
        "--grid-constraint-id",
        "1",
    )
    expect(offered, status="offered", offered_kw=90)
    accepted = cli_json(db_path, "flexibility-offer", "accept", "1", "--accepted-kw", "75")
    expect(accepted, status="accepted", accepted_kw=75)
    summary = cli_json(db_path, "grid-constraint", "summary", "--site-id", "1")
    expect(summary, active_constraints=0, accepted_kw=75, settled_cents=0)
