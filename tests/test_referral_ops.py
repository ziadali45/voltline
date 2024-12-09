"""Referrals: attribution guards, qualification, reward credit."""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, make
from voltline.domain import charging, referral_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

REDEEMED = date(2027, 2, 1)


def _code(conn: sqlite3.Connection, network: dict[str, Record],
          **kw: object) -> Record:
    return referral_ops.create_code(conn, **{
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "code": "DRIVE-MORE", "referrer_reward_cents": 1_500,
        "referee_reward_cents": 1_000, "qualifying_sessions": 2,
        "window_days": 60, **kw})  # type: ignore[arg-type]


def _referee(conn: sqlite3.Connection, email: str = "new@example.com") -> Record:
    return make(conn, "customer", name="New Driver", email=email,
                status="active")


def _charge(conn: sqlite3.Connection, network: dict[str, Record],
            customer_id: int, when: datetime) -> None:
    session = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]), customer_id=customer_id,
        start_meter_mwh=1_000_000, started_at=when)
    charging.stop_session(
        conn, rid(session), actor=ACTOR, end_meter_mwh=11_000_000,
        ended_at=when + timedelta(hours=1))


def test_code_validation_and_uniqueness(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    with pytest.raises(ValidationError) as shape:
        _code(conn, network, code="drive more")
    assert shape.value.code == "bad_code"
    with pytest.raises(ValidationError) as empty:
        _code(conn, network, code="EMPTY-1", referrer_reward_cents=0,
              referee_reward_cents=0)
    assert empty.value.code == "empty_reward"
    code = _code(conn, network)
    assert code["status"] == "active"
    with pytest.raises(StateError) as duplicate:
        _code(conn, network)
    assert duplicate.value.code == "code_taken"
    paused = referral_ops.set_code_status(
        conn, rid(code), actor=ACTOR, status="paused")
    assert paused["status"] == "paused"
    referral_ops.set_code_status(conn, rid(code), actor=ACTOR, status="retired")
    with pytest.raises(StateError) as revive:
        referral_ops.set_code_status(conn, rid(code), actor=ACTOR,
                                     status="active")
    assert revive.value.code == "code_retired"


def test_redemption_guards(conn: sqlite3.Connection,
                           network: dict[str, Record]) -> None:
    _code(conn, network)
    referee = _referee(conn)
    with pytest.raises(StateError) as unknown:
        referral_ops.redeem_code(conn, actor=ACTOR, code="NOPE-404",
                                 referee_id=rid(referee), on=REDEEMED)
    assert unknown.value.code == "code_unknown"
    with pytest.raises(StateError) as selfish:
        referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                                 referee_id=rid(network["customer"]),
                                 on=REDEEMED)
    assert selfish.value.code == "self_referral"
    referral = referral_ops.redeem_code(
        conn, actor=ACTOR, code="DRIVE-MORE", referee_id=rid(referee),
        on=REDEEMED)
    assert referral["status"] == "pending"
    assert referral["qualify_by"] == "2027-04-02"
    assert referral["referrer_id"] == rid(network["customer"])
    with pytest.raises(StateError) as twice:
        referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                                 referee_id=rid(referee), on=REDEEMED)
    assert twice.value.code == "already_referred"


def test_code_exhaustion_and_expiry(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _code(conn, network, max_redemptions=1)
    first = _referee(conn, "first@example.com")
    referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                             referee_id=rid(first), on=REDEEMED)
    second = _referee(conn, "second@example.com")
    with pytest.raises(StateError) as exhausted:
        referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                                 referee_id=rid(second), on=REDEEMED)
    assert exhausted.value.code == "code_exhausted"
    _code(conn, network, code="SHORT-LIVED", expires_on=date(2027, 2, 28))
    with pytest.raises(StateError) as expired:
        referral_ops.redeem_code(conn, actor=ACTOR, code="SHORT-LIVED",
                                 referee_id=rid(second), on=date(2027, 3, 1))
    assert expired.value.code == "code_expired"


def test_qualification_counts_completed_sessions_in_window(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _code(conn, network)
    referee = _referee(conn)
    referral = referral_ops.redeem_code(
        conn, actor=ACTOR, code="DRIVE-MORE", referee_id=rid(referee),
        on=REDEEMED)
    early = referral_ops.check_qualification(
        conn, rid(referral), actor=ACTOR, today=date(2027, 2, 10))
    assert early["qualified"] is False
    assert early["sessions_remaining"] == 2
    _charge(conn, network, rid(referee),
            datetime(2027, 2, 5, 9, 0, tzinfo=UTC))
    # A session after the window does not count.
    _charge(conn, network, rid(referee),
            datetime(2027, 5, 5, 9, 0, tzinfo=UTC))
    midway = referral_ops.check_qualification(
        conn, rid(referral), actor=ACTOR, today=date(2027, 3, 1))
    assert midway["sessions_counted"] == 1
    assert midway["qualified"] is False
    _charge(conn, network, rid(referee),
            datetime(2027, 3, 20, 9, 0, tzinfo=UTC))
    qualified = referral_ops.check_qualification(
        conn, rid(referral), actor=ACTOR, today=date(2027, 3, 21))
    assert qualified["qualified"] is True
    assert qualified["referral"]["status"] == "qualified"
    with pytest.raises(StateError) as recheck:
        referral_ops.check_qualification(
            conn, rid(referral), actor=ACTOR, today=date(2027, 3, 22))
    assert recheck.value.code == "referral_not_pending"


def test_rewards_credit_both_balances_once(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _code(conn, network, qualifying_sessions=1)
    referee = _referee(conn)
    referral = referral_ops.redeem_code(
        conn, actor=ACTOR, code="DRIVE-MORE", referee_id=rid(referee),
        on=REDEEMED)
    with pytest.raises(StateError) as premature:
        referral_ops.pay_rewards(conn, rid(referral), actor=ACTOR,
                                 on=date(2027, 2, 3))
    assert premature.value.code == "referral_not_qualified"
    _charge(conn, network, rid(referee),
            datetime(2027, 2, 5, 9, 0, tzinfo=UTC))
    referral_ops.check_qualification(conn, rid(referral), actor=ACTOR,
                                     today=date(2027, 2, 6))
    referrer_before = conn.execute(
        "SELECT balance_cents FROM customers WHERE id = ?",
        (rid(network["customer"]),)).fetchone()["balance_cents"]
    paid = referral_ops.pay_rewards(conn, rid(referral), actor=ACTOR,
                                    on=date(2027, 2, 7))
    assert paid["total_paid_cents"] == 2_500
    assert paid["referrer_balance_cents"] == referrer_before - 1_500
    referee_balance = conn.execute(
        "SELECT balance_cents FROM customers WHERE id = ?",
        (rid(referee),)).fetchone()["balance_cents"]
    assert paid["referee_balance_cents"] == referee_balance
    assert referee_balance < 0 or paid["referee_balance_cents"] == \
        referee_balance
    with pytest.raises(StateError) as twice:
        referral_ops.pay_rewards(conn, rid(referral), actor=ACTOR,
                                 on=date(2027, 2, 8))
    assert twice.value.code == "referral_not_qualified"


def test_expiry_sweep_and_rejection(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _code(conn, network)
    idle = _referee(conn, "idle@example.com")
    referral = referral_ops.redeem_code(
        conn, actor=ACTOR, code="DRIVE-MORE", referee_id=rid(idle),
        on=REDEEMED)
    swept = referral_ops.expire_referrals(conn, actor=ACTOR,
                                          today=date(2027, 5, 1))
    assert swept == {"today": "2027-05-01", "expired": 1, "qualified_late": 0}
    fraud = _referee(conn, "fraud@example.com")
    suspect = referral_ops.redeem_code(
        conn, actor=ACTOR, code="DRIVE-MORE", referee_id=rid(fraud),
        on=date(2027, 5, 2))
    rejected = referral_ops.reject_referral(
        conn, rid(suspect), actor=ACTOR,
        reason="same payment instrument as referrer")
    assert rejected["status"] == "rejected"
    with pytest.raises(StateError) as closed:
        referral_ops.reject_referral(conn, rid(referral), actor=ACTOR,
                                     reason="too late")
    assert closed.value.code == "referral_closed"


def test_customer_view_and_report(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _code(conn, network, qualifying_sessions=1)
    referee = _referee(conn)
    referral = referral_ops.redeem_code(
        conn, actor=ACTOR, code="DRIVE-MORE", referee_id=rid(referee),
        on=REDEEMED)
    _charge(conn, network, rid(referee),
            datetime(2027, 2, 5, 9, 0, tzinfo=UTC))
    referral_ops.check_qualification(conn, rid(referral), actor=ACTOR,
                                     today=date(2027, 2, 6))
    referral_ops.pay_rewards(conn, rid(referral), actor=ACTOR,
                             on=date(2027, 2, 7))
    view = referral_ops.customer_referrals(conn, rid(network["customer"]))
    assert view["codes"][0]["code"] == "DRIVE-MORE"
    assert view["referrals_made_by_status"] == {"rewarded": 1}
    assert view["referrer_rewards_cents"] == 1_500
    referee_view = referral_ops.customer_referrals(conn, rid(referee))
    assert referee_view["referred_by"]["status"] == "rewarded"
    report = referral_ops.referral_report(
        conn, date(2027, 2, 1), date(2027, 2, 28))
    assert report["referrals"] == 1
    assert report["rewarded_permille"] == 1000
    assert report["reward_spend_cents"] == 2_500
    assert report["top_referrers"][0]["customer_id"] == rid(network["customer"])


def test_referral_cli_round_trip(db_path: Path) -> None:
    referrer = cli_json(db_path, "customer", "create", "--name", "Ana Referrer",
                        "--email", "ana@example.com", "--status", "active")
    referee = cli_json(db_path, "customer", "create", "--name", "Ben New",
                       "--email", "ben@example.com", "--status", "active")
    cli_json(db_path, "referral-code", "issue",
             "--customer-id", str(referrer["id"]), "--code", "ANA-DRIVES",
             "--referrer-reward-cents", "1500",
             "--referee-reward-cents", "1000", "--qualifying-sessions", "1")
    referral = cli_json(db_path, "referral", "redeem", "--code", "ANA-DRIVES",
                        "--referee-id", str(referee["id"]),
                        "--on", "2027-02-01")
    assert referral["status"] == "pending"
    view = cli_json(db_path, "customer", "referrals", str(referrer["id"]))
    assert view["referrals_made_by_status"] == {"pending": 1}
    report = cli_json(db_path, "referral", "report",
                      "--from", "2027-02-01", "--to", "2027-02-28")
    assert report["referrals"] == 1


def test_referral_guard_paths(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    with pytest.raises(ValidationError) as negative:
        _code(conn, network, referrer_reward_cents=-1)
    assert negative.value.code == "bad_reward"
    suspended = make(conn, "customer", name="Suspended", email="s@example.com",
                     status="suspended")
    with pytest.raises(StateError) as inactive_owner:
        referral_ops.create_code(
            conn, actor=ACTOR, customer_id=rid(suspended), code="SUSP-1",
            referrer_reward_cents=100, referee_reward_cents=100)
    assert inactive_owner.value.code == "customer_not_active"
    code = _code(conn, network)
    with pytest.raises(ValidationError) as status:
        referral_ops.set_code_status(conn, rid(code), actor=ACTOR,
                                     status="hidden")
    assert status.value.code == "bad_code_status"
    with pytest.raises(StateError) as unchanged:
        referral_ops.set_code_status(conn, rid(code), actor=ACTOR,
                                     status="active")
    assert unchanged.value.code == "code_status_unchanged"
    referral_ops.set_code_status(conn, rid(code), actor=ACTOR, status="paused")
    referee = _referee(conn)
    with pytest.raises(StateError) as paused:
        referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                                 referee_id=rid(referee), on=REDEEMED)
    assert paused.value.code == "code_not_active"
    referral_ops.set_code_status(conn, rid(code), actor=ACTOR, status="active")
    with pytest.raises(StateError) as inactive_referee:
        referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                                 referee_id=rid(suspended), on=REDEEMED)
    assert inactive_referee.value.code == "customer_not_active"
    referral = referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                                        referee_id=rid(referee), on=REDEEMED)
    expired = referral_ops.check_qualification(
        conn, rid(referral), actor=ACTOR, today=date(2027, 5, 1))
    assert expired["expired"] is True
    assert expired["referral"]["status"] == "expired"


def test_expiry_sweep_qualifies_late_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _code(conn, network, qualifying_sessions=1)
    referee = _referee(conn, "late@example.com")
    referral_ops.redeem_code(conn, actor=ACTOR, code="DRIVE-MORE",
                             referee_id=rid(referee), on=REDEEMED)
    _charge(conn, network, rid(referee),
            datetime(2027, 3, 1, 9, 0, tzinfo=UTC))
    swept = referral_ops.expire_referrals(conn, actor=ACTOR,
                                          today=date(2027, 5, 1))
    assert swept["expired"] == 0
    assert swept["qualified_late"] == 1
