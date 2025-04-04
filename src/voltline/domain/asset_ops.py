"""Fixed asset operations: depreciation, impairment, disposal.

The monthly charge is straight-line to residual; the final
month posts whatever remains so book value lands exactly on
residual instead of drifting by rounding. Disposal freezes
proceeds against the book value on that day.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    count_by,
    insert,
    load,
    permille_of,
    require_positive_cents,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction


def register_asset(conn: sqlite3.Connection, *, actor: str,
                   asset_tag: str, description: str, cost_cents: int,
                   life_months: int, in_service_on: date,
                   residual_cents: int = 0,
                   site_id: int | None = None) -> Record:
    """Capitalise a fixed asset on the register."""
    tag = require_text(asset_tag, "an asset carries its tag",
                       code="blank_asset_tag")
    asset_description = require_text(description,
                                     "an asset says what it is",
                                     code="blank_description")
    require_positive_cents(cost_cents, "cost")
    if life_months < 1:
        raise ValidationError("useful life is at least one month",
                              code="bad_life_months")
    if not 0 <= residual_cents < cost_cents:
        raise ValidationError("residual must be below cost",
                              code="bad_residual")
    with transaction(conn):
        asset_site_id = None
        if site_id is not None:
            asset_site = load(conn, "site", site_id)
            asset_site_id = as_int(asset_site, "id")
        return insert(conn, "fixed_asset", actor, site_id=asset_site_id,
                      status="in_service", asset_tag=tag,
                      description=asset_description,
                      cost_cents=cost_cents,
                      residual_cents=residual_cents,
                      life_months=life_months,
                      in_service_on=in_service_on.isoformat(),
                      accumulated_cents=0, months_posted=0)


def _book_value(asset: Record) -> int:
    return as_int(asset, "cost_cents") - as_int(asset, "accumulated_cents")


def monthly_charge(asset: Record) -> int:
    """The straight-line monthly charge, final month plugged."""
    depreciable = as_int(asset, "cost_cents") \
        - as_int(asset, "residual_cents")
    posted = as_int(asset, "months_posted")
    if posted >= as_int(asset, "life_months"):
        return 0
    if posted == as_int(asset, "life_months") - 1:
        return depreciable - as_int(asset, "accumulated_cents")
    return round_ratio(depreciable, as_int(asset, "life_months"))


def post_depreciation(conn: sqlite3.Connection, asset_id: int, *,
                      actor: str, period_month: date) -> Record:
    """Post one month of depreciation for an asset in service."""
    if period_month.day != 1:
        raise ValidationError("period_month is the first of the month",
                              code="bad_period_month")
    with transaction(conn):
        asset = load(conn, "fixed_asset", asset_id)
        require_status(asset, "fixed_asset", ("in_service", "impaired"),
                       "depreciate")
        if period_month.isoformat() < str(asset["in_service_on"])[:8] + "01":
            raise ValidationError("cannot depreciate before in-service",
                                  code="before_in_service")
        charge = monthly_charge(asset)
        if charge == 0 and as_int(asset, "months_posted") \
                >= as_int(asset, "life_months"):
            raise StateError(f"asset {asset_id} is fully depreciated",
                             code="fully_depreciated")
        accumulated = as_int(asset, "accumulated_cents") + charge
        run = insert(conn, "depreciation_run", actor,
                     fixed_asset_id=asset_id, status="posted",
                     period_month=period_month.isoformat(),
                     charge_cents=charge,
                     book_value_cents=as_int(asset, "cost_cents")
                     - accumulated)
        apply(conn, "fixed_asset", asset_id, actor,
              accumulated_cents=accumulated,
              months_posted=as_int(asset, "months_posted") + 1)
        return run


def impair_asset(conn: sqlite3.Connection, asset_id: int, *, actor: str,
                 write_down_cents: int) -> Record:
    """Write an asset down when its recoverable value falls."""
    require_positive_cents(write_down_cents, "write-down")
    with transaction(conn):
        asset = load(conn, "fixed_asset", asset_id)
        require_status(asset, "fixed_asset", ("in_service", "impaired"),
                       "impair")
        floor = as_int(asset, "residual_cents")
        if _book_value(asset) - write_down_cents < floor:
            raise ValidationError("write-down would breach residual value",
                                  code="write_down_below_residual")
        return apply(conn, "fixed_asset", asset_id, actor,
                     status="impaired",
                     accumulated_cents=as_int(asset, "accumulated_cents")
                     + write_down_cents)


def dispose_asset(conn: sqlite3.Connection, asset_id: int, *,
                  actor: str, disposed_on: date, proceeds_cents: int,
                  buyer: str | None = None) -> Record:
    """Dispose of an asset, recording gain or loss on book value."""
    if proceeds_cents < 0:
        raise ValidationError("proceeds must not be negative",
                              code="bad_proceeds")
    with transaction(conn):
        asset = load(conn, "fixed_asset", asset_id)
        require_status(asset, "fixed_asset", ("in_service", "impaired"),
                       "dispose")
        book = _book_value(asset)
        disposal = insert(conn, "asset_disposal", actor,
                          fixed_asset_id=asset_id, status="recorded",
                          disposed_on=disposed_on.isoformat(),
                          proceeds_cents=proceeds_cents,
                          book_value_cents=book,
                          gain_loss_cents=proceeds_cents - book,
                          buyer=buyer)
        apply(conn, "fixed_asset", asset_id, actor, status="disposed")
        return disposal


def asset_summary(conn: sqlite3.Connection, asset_id: int) -> Record:
    """One asset: book value, charge and life consumed."""
    asset = load(conn, "fixed_asset", asset_id)
    runs = conn.execute(
        "SELECT status, charge_cents FROM depreciation_runs"
        " WHERE fixed_asset_id = ?", (asset_id,)).fetchall()
    return {"asset_id": asset_id, "asset_tag": asset["asset_tag"],
            "status": asset["status"],
            "cost_cents": as_int(asset, "cost_cents"),
            "accumulated_cents": as_int(asset, "accumulated_cents"),
            "book_value_cents": _book_value(asset),
            "residual_cents": as_int(asset, "residual_cents"),
            "monthly_charge_cents": monthly_charge(asset),
            "months_posted": as_int(asset, "months_posted"),
            "life_months": as_int(asset, "life_months"),
            "life_consumed_permille": permille_of(
                as_int(asset, "months_posted"),
                as_int(asset, "life_months")),
            "runs": len(runs)}


def register_summary(conn: sqlite3.Connection) -> Record:
    """The whole register: cost, accumulated and book value."""
    assets = conn.execute(
        "SELECT status, cost_cents, accumulated_cents FROM fixed_assets"
    ).fetchall()
    live = [row for row in assets if row["status"] != "disposed"]
    cost = sum(int(row["cost_cents"]) for row in live)
    accumulated = sum(int(row["accumulated_cents"]) for row in live)
    return {"assets": len(assets),
            "by_status": count_by(row["status"] for row in assets),
            "live_assets": len(live), "cost_cents": cost,
            "accumulated_cents": accumulated,
            "book_value_cents": cost - accumulated,
            "depreciated_permille": permille_of(accumulated, cost)
            if cost else None}


def asset_report(conn: sqlite3.Connection, start: date,
                 end: date) -> Record:
    """Depreciation posted and disposals recorded in a period."""
    period = checked_period(start, end)
    runs = conn.execute(
        "SELECT charge_cents FROM depreciation_runs"
        " WHERE period_month >= ? AND period_month <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    disposals = conn.execute(
        "SELECT proceeds_cents, gain_loss_cents FROM asset_disposals"
        " WHERE disposed_on >= ? AND disposed_on <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    return {"period": period, "runs": len(runs),
            "charge_cents": sum(int(row["charge_cents"]) for row in runs),
            "disposals": len(disposals),
            "proceeds_cents": sum(int(row["proceeds_cents"])
                                  for row in disposals),
            "gain_loss_cents": sum(int(row["gain_loss_cents"])
                                   for row in disposals)}
