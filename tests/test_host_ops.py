"""Host revenue share: statements from sessions, floors, payouts."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, status_of
from voltline.domain import host_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _agreement(conn: sqlite3.Connection, network: dict[str, Record],
               **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]),
        "host_name": "Harbour Estates", "revenue_share_bps": 1000,
        "starts_on": date(2026, 12, 1), "ends_on": date(2027, 11, 30)}
    values.update(kw)
    return host_ops.draft_agreement(conn, **values)  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record],
            **kw: object) -> Record:
    agreement = _agreement(conn, network, **kw)
    return host_ops.activate_agreement(conn, rid(agreement), actor=ACTOR)


def _statement(conn: sqlite3.Connection, agreement: Record,
               start: date = date(2026, 12, 1),
               end: date = date(2026, 12, 31)) -> Record:
    return host_ops.generate_statement(
        conn, rid(agreement), actor=ACTOR, period_start=start,
        period_end=end)


def test_agreement_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as share:
        _agreement(conn, network, revenue_share_bps=10_001)
    assert share.value.code == "bad_share_bps"
    with pytest.raises(ValidationError) as term:
        _agreement(conn, network, ends_on=date(2026, 12, 1))
    assert term.value.code == "bad_agreement_term"
    with pytest.raises(ValidationError) as blank:
        _agreement(conn, network, host_name=" ")
    assert blank.value.code == "blank_host_name"
    drafted = _agreement(conn, network, host_email="host@example.com")
    assert drafted["status"] == "draft"
    assert drafted["payment_terms_days"] == 30


def test_one_active_host_per_site(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = _active(conn, network)
    second = _agreement(conn, network, host_name="Other Host",
                        starts_on=date(2027, 6, 1), ends_on=date(2028, 5, 31))
    with pytest.raises(StateError) as overlap:
        host_ops.activate_agreement(conn, rid(second), actor=ACTOR)
    assert overlap.value.code == "host_agreement_overlap"
    host_ops.suspend_agreement(conn, rid(first), actor=ACTOR,
                               reason="boundary dispute")
    assert status_of(conn, "host_agreement", rid(first)) == "suspended"
    host_ops.activate_agreement(conn, rid(second), actor=ACTOR)
    with pytest.raises(StateError, match="overlapping"):
        host_ops.activate_agreement(conn, rid(first), actor=ACTOR)


def test_end_agreement(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    agreement = _active(conn, network)
    with pytest.raises(ValidationError) as early:
        host_ops.end_agreement(conn, rid(agreement), actor=ACTOR,
                               ended_on=date(2026, 11, 1), reason="sold")
    assert early.value.code == "ended_before_start"
    ended = host_ops.end_agreement(conn, rid(agreement), actor=ACTOR,
                                   ended_on=date(2027, 3, 31),
                                   reason="site sold")
    assert ended["status"] == "ended" and ended["ended_reason"] == "site sold"
    with pytest.raises(StateError, match="end"):
        host_ops.end_agreement(conn, rid(agreement), actor=ACTOR,
                               ended_on=date(2027, 4, 1), reason="again")

