"""Access credentials, site grants and authorization reasons."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, expect, make, status_of
from voltline.domain import access_ops
from voltline.errors import ConflictError, StateError, ValidationError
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


def test_expired_credential_marks_itself(conn: sqlite3.Connection,
                                         network: dict[str, Record]) -> None:
    card = _credential(conn, network, identifier="APP-778",
                       kind="app", expires_on=date(2026, 12, 31))
    _grant(conn, network, card)
    late = _attempt(conn, network, card,
                    datetime(2027, 1, 5, 9, tzinfo=UTC))
    expect(late, outcome="denied", reason="expired")
    assert status_of(conn, "access_credential", rid(card)) == "expired"
    with pytest.raises(StateError):
        access_ops.block_credential(conn, rid(card), actor=ACTOR)
    other = _credential(conn, network, identifier="NFC-901", kind="nfc",
                        expires_on=date(2026, 12, 15))
    swept = access_ops.sweep_expired_credentials(
        conn, actor=ACTOR, today=date(2026, 12, 20))
    expect(swept, expired=1, today="2026-12-20")
    assert status_of(conn, "access_credential", rid(other)) == "expired"


def test_revoke_cascades_grants_and_summary(conn: sqlite3.Connection,
                                            network: dict[str, Record]) -> None:
    card = _credential(conn, network, identifier="PLATE-AB12", kind="plate")
    _grant(conn, network, card)
    second_site = make(conn, "site", code="DEPOT-2", status="active")
    _grant(conn, network, card, site_id=rid(second_site))
    _attempt(conn, network, card, datetime(2026, 12, 4, 9, tzinfo=UTC))
    _attempt(conn, network, card, datetime(2026, 12, 4, 10, tzinfo=UTC))
    summary = access_ops.credential_summary(conn, rid(card))
    expect(summary, identifier="PLATE-AB12", live_grants=2, granted_sites=2,
           granted_attempts=2, denied_attempts=0,
           last_attempt_at="2026-12-04T10:00:00Z")
    revoked = access_ops.revoke_credential(conn, rid(card), actor=ACTOR)
    expect(revoked, status="revoked", grants_revoked=2)
    after = access_ops.credential_summary(conn, rid(card))
    expect(after, status="revoked", live_grants=0, granted_attempts=2)
    denied = _attempt(conn, network, card,
                      datetime(2026, 12, 5, 9, tzinfo=UTC))
    expect(denied, outcome="denied", reason="revoked")


def test_access_cli_roundtrip(db_path: Path,
                              cli_network: dict[str, int]) -> None:
    issued = cli_json(
        db_path, "access-credential", "issue", "--customer-id", "1",
        "--identifier", "RFID-CLI-1", "--kind", "rfid",
        "--expires-on", "2027-12-31", "--today", "2026-12-01")
    expect(issued, identifier="RFID-CLI-1", status="active")
    granted = cli_json(
        db_path, "access-grant", "grant", "--access-credential-id", "1",
        "--site-id", "1", "--starts-on", "2026-12-01")
    expect(granted, status="granted", site_id=1)
    attempt = cli_json(
        db_path, "access-attempt", "authorize",
        "--access-credential-id", "1", "--charge-point-id", "1",
        "--attempted-at", "2026-12-02T09:00:00Z")
    expect(attempt, outcome="granted", reason="ok")
    summary = cli_json(db_path, "access-credential", "summary", "1")
    expect(summary, live_grants=1, granted_attempts=1, denied_attempts=0)
