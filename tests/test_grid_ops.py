"""Grid constraints, flexibility offers and curtailment delivery."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest

from conftest import ACTOR, expect, status_of
from voltline.domain import grid_ops
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid

START = datetime(2026, 12, 10, 17, tzinfo=UTC)
END = datetime(2026, 12, 10, 20, tzinfo=UTC)


def _constraint(conn: sqlite3.Connection, network: dict[str, Record],
                **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]),
        "kind": "import_cap", "limit_kw": 200, "starts_at": START,
        "ends_at": END, "source": "dso", "reference": "DSO-CAP-4410"}
    values.update(kw)
    return grid_ops.announce_constraint(conn, **values)  # type: ignore[arg-type]


def test_constraint_window_and_overlap(conn: sqlite3.Connection,
                                       network: dict[str, Record]) -> None:
    cap = _constraint(conn, network)
    expect(cap, status="announced", kind="import_cap", limit_kw=200,
           starts_at="2026-12-10T17:00:00Z", reference="DSO-CAP-4410")
    with pytest.raises(ConflictError, match="already caps"):
        _constraint(conn, network, reference="DSO-CAP-4411",
                    starts_at=datetime(2026, 12, 10, 19, tzinfo=UTC),
                    ends_at=datetime(2026, 12, 10, 22, tzinfo=UTC))
    with pytest.raises(ConflictError, match="does not include"):
        grid_ops.activate_constraint(
            conn, rid(cap), actor=ACTOR,
            moment=datetime(2026, 12, 10, 16, tzinfo=UTC))
    active = grid_ops.activate_constraint(
        conn, rid(cap), actor=ACTOR,
        moment=datetime(2026, 12, 10, 17, 30, tzinfo=UTC))
    expect(active, status="active")
    swept = grid_ops.sweep_expired_constraints(
        conn, actor=ACTOR, moment=datetime(2026, 12, 10, 20, tzinfo=UTC))
    expect(swept, expired=1, limit_kw_total=200)
    assert status_of(conn, "grid_constraint", rid(cap)) == "expired"


def test_flexibility_offer_settlement(conn: sqlite3.Connection,
                                      network: dict[str, Record]) -> None:
    cap = _constraint(conn, network)
    offer = grid_ops.offer_flexibility(
        conn, actor=ACTOR, site_id=rid(network["site"]), direction="reduce",
        offered_kw=120, price_cents_per_kw=35, starts_at=START, ends_at=END,
        grid_constraint_id=rid(cap))
    expect(offer, status="offered", offered_kw=120, price_cents_per_kw=35)
    with pytest.raises(ValidationError, match="outside offered"):
        grid_ops.accept_offer(conn, rid(offer), actor=ACTOR, accepted_kw=121)
    accepted = grid_ops.accept_offer(conn, rid(offer), actor=ACTOR,
                                     accepted_kw=100)
    expect(accepted, status="accepted", accepted_kw=100)
    with pytest.raises(ConflictError, match="does not include"):
        grid_ops.dispatch_offer(conn, rid(offer), actor=ACTOR,
                                moment=datetime(2026, 12, 10, 16, tzinfo=UTC))
    grid_ops.dispatch_offer(conn, rid(offer), actor=ACTOR,
                            moment=datetime(2026, 12, 10, 18, tzinfo=UTC))
    settled = grid_ops.settle_offer(conn, rid(offer), actor=ACTOR,
                                    delivered_kw=80)
    expect(settled, status="settled", delivered_kw=80, settled_cents=2_800)
    with pytest.raises(StateError):
        grid_ops.settle_offer(conn, rid(offer), actor=ACTOR, delivered_kw=1)
