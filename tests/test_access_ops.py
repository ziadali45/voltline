"""Access credentials, site grants and authorization reasons."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime

import pytest

from conftest import ACTOR, expect, status_of
from voltline.domain import access_ops
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, rid

TODAY = date(2026, 12, 1)


def _credential(conn: sqlite3.Connection, network: dict[str, Record],
                **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "identifier": "RFID-4410", "kind": "rfid",
        "expires_on": date(2027, 6, 30), "today": TODAY}
    values.update(kw)
    return access_ops.issue_credential(conn, **values)  # type: ignore[arg-type]


def _grant(conn: sqlite3.Connection, network: dict[str, Record],
           credential: Record, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "access_credential_id": rid(credential),
        "site_id": rid(network["site"]), "starts_on": TODAY}
    values.update(kw)
    return access_ops.grant_site_access(conn, **values)  # type: ignore[arg-type]


def _attempt(conn: sqlite3.Connection, network: dict[str, Record],
             credential: Record, when: datetime) -> Record:
    return access_ops.authorize_access(
        conn, actor=ACTOR, access_credential_id=rid(credential),
        charge_point_id=rid(network["charge_point"]), attempted_at=when)


def test_credential_issue_and_block_cycle(conn: sqlite3.Connection,
                                          network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError, match="before issue"):
        _credential(conn, network, expires_on=date(2026, 11, 30))
    card = _credential(conn, network, label="Ada depot card")
    expect(card, status="active", kind="rfid", identifier="RFID-4410",
           expires_on="2027-06-30", label="Ada depot card")
    blocked = access_ops.block_credential(conn, rid(card), actor=ACTOR)
    expect(blocked, status="blocked")
    denied = _attempt(conn, network, card,
                      datetime(2026, 12, 2, 9, tzinfo=UTC))
    expect(denied, outcome="denied", reason="blocked")
    back = access_ops.unblock_credential(conn, rid(card), actor=ACTOR,
                                         today=date(2026, 12, 3))
    expect(back, status="active")
    assert status_of(conn, "access_credential", rid(card)) == "active"


def test_grant_overlap_and_authorize_ok(conn: sqlite3.Connection,
                                        network: dict[str, Record]) -> None:
    card = _credential(conn, network)
    no_grant = _attempt(conn, network, card,
                        datetime(2026, 12, 2, 8, tzinfo=UTC))
    expect(no_grant, outcome="denied", reason="no_grant")
    grant = _grant(conn, network, card, granted_by="depot manager")
    expect(grant, status="granted", starts_on="2026-12-01",
           granted_by="depot manager")
    with pytest.raises(ConflictError, match="already covers"):
        _grant(conn, network, card, starts_on=date(2026, 12, 15))
    allowed = _attempt(conn, network, card,
                       datetime(2026, 12, 2, 9, 30, tzinfo=UTC))
    expect(allowed, outcome="granted", reason="ok",
           attempted_at="2026-12-02T09:30:00Z")
    access_ops.suspend_access_grant(conn, rid(grant), actor=ACTOR)
    suspended = _attempt(conn, network, card,
                         datetime(2026, 12, 2, 10, tzinfo=UTC))
    expect(suspended, outcome="denied", reason="no_grant")
    access_ops.reinstate_access_grant(conn, rid(grant), actor=ACTOR)
    again = _attempt(conn, network, card,
                     datetime(2026, 12, 2, 11, tzinfo=UTC))
    expect(again, outcome="granted", reason="ok")
