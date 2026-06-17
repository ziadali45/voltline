"""Competitor operations: rivals, observations and market position.

Market position compares the cheapest, dearest and median rival
price in a region against a reference price, so a pricing change
states its percentile rather than a hunch.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    insert,
    load,
    require_choice,
    require_text,
    rows_total,
)
from voltline.domain.family import move_record, refuse_when, require_unique
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_competitor import OBSERVATION_SOURCES
from voltline.store import Record, transaction


def track_competitor(conn: sqlite3.Connection, *, actor: str,
                     name: str, region: str,
                     site_count: int = 0) -> Record:
    """Start tracking a rival network in a region."""
    refuse_when(site_count < 0, "site count must not be negative", code="bad_site_count",
                error=ValidationError)
    rival_name = require_text(name, "a competitor carries its name",
                              code="blank_competitor_name")
    rival_region = require_text(region, "a competitor names its region",
                                code="blank_region")
    with transaction(conn):
        require_unique(conn, "competitor", f"competitor {rival_name} already tracked",
                       code="competitor_tracked", name=rival_name)
        return insert(conn, "competitor", actor, status="tracked",
                      name=rival_name, region=rival_region,
                      site_count=site_count)


def ignore_competitor(conn: sqlite3.Connection, competitor_id: int, *, actor: str) -> Record:
    """Stop tracking a rival."""
    return move_record(conn, "competitor", competitor_id, actor, ("tracked",), "ignored",
                       f"cannot ignore competitor {competitor_id} while it is" " {status}"
                       " (allowed: tracked)", code="invalid_state")


def observe_price(conn: sqlite3.Connection, competitor_id: int, *,
                  actor: str, source: str, connector_class: str,
                  price_cents_per_kwh: int, observed_on: date,
                  session_fee_cents: int = 0,
                  location: str | None = None) -> Record:
    """Record one observed rival price."""
    require_choice(source, OBSERVATION_SOURCES, "observation source", code="bad_observation_source")
    refuse_when(price_cents_per_kwh < 0 or session_fee_cents < 0,
                "observed prices must not be negative", code="bad_observed_price",
                error=ValidationError)
    observed_class = require_text(
        connector_class, "an observation names its connector class",
        code="blank_connector_class")
    with transaction(conn):
        rival = load(conn, "competitor", competitor_id)
        refuse_when(str(rival["status"]) != "tracked", "competitor is not tracked",
                    code="competitor_ignored")
        return insert(conn, "price_observation", actor,
                      competitor_id=competitor_id, status="recorded",
                      source=source, connector_class=observed_class,
                      price_cents_per_kwh=price_cents_per_kwh, session_fee_cents=session_fee_cents,
                      observed_on=observed_on.isoformat(),
                      location=location)


def void_observation(conn: sqlite3.Connection, observation_id: int, *, actor: str) -> Record:
    """Void a mistaken price observation."""
    return move_record(conn, "price_observation", observation_id, actor, ("recorded",), "void",
                       f"cannot void price_observation {observation_id} while it is" " {status}"
                       " (allowed: recorded)", code="invalid_state")


def open_survey(conn: sqlite3.Connection, *, actor: str, region: str,
                starts_on: date, ends_on: date, owner: str) -> Record:
    """Open a market survey sweep for a region."""
    refuse_when(ends_on < starts_on, "a survey cannot end before it starts",
                code="survey_ends_before_start", error=ValidationError)
    survey_region = require_text(region, "a survey names its region",
                                 code="blank_region")
    survey_owner = require_text(owner, "a survey names its owner",
                                code="blank_survey_owner")
    with transaction(conn):
        return insert(conn, "market_survey", actor, status="open",
                      region=survey_region,
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(), owner=survey_owner)


def close_survey(conn: sqlite3.Connection, survey_id: int, *, actor: str) -> Record:
    """Close a market survey."""
    return move_record(conn, "market_survey", survey_id, actor, ("open",), "closed",
                       f"cannot close market_survey {survey_id} while it is" " {status} (allowed:"
                       " open)", code="invalid_state")


def market_position(conn: sqlite3.Connection, *, region: str,
                    reference_cents_per_kwh: int,
                    since: date) -> Record:
    """Rival price spread in a region against a reference price."""
    refuse_when(reference_cents_per_kwh < 0, "reference price must not be negative",
                code="bad_reference_price", error=ValidationError)
    rows = conn.execute(
        "SELECT o.price_cents_per_kwh AS price FROM price_observations o"
        " JOIN competitors c ON c.id = o.competitor_id"
        " WHERE c.region = ? AND o.status = 'recorded'"
        " AND o.observed_on >= ? ORDER BY price",
        (region, since.isoformat())).fetchall()
    prices = [int(row["price"]) for row in rows]
    if not prices:
        return {"region": region, "observation_count": 0,
                "reference_cents_per_kwh": reference_cents_per_kwh}
    cheaper = sum(1 for price in prices
                  if price < reference_cents_per_kwh)
    median = prices[len(prices) // 2] if len(prices) % 2 else \
        (prices[len(prices) // 2 - 1] + prices[len(prices) // 2]) // 2
    return {"region": region, "observation_count": len(prices),
            "cheapest_cents_per_kwh": prices[0],
            "dearest_cents_per_kwh": prices[-1],
            "median_cents_per_kwh": median,
            "reference_cents_per_kwh": reference_cents_per_kwh,
            "cheaper_rivals": cheaper,
            "reference_percentile": round_ratio(cheaper * 100, len(prices))}


def competitor_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Observations by source and region in a period."""
    market_period = checked_period(start, end)
    rows = conn.execute(
        "SELECT o.source AS source, c.region AS region,"
        " COUNT(*) AS n, SUM(o.price_cents_per_kwh) AS price"
        " FROM price_observations o"
        " JOIN competitors c ON c.id = o.competitor_id"
        " WHERE o.status = 'recorded' AND o.observed_on >= ?"
        " AND o.observed_on <= ? GROUP BY o.source, c.region",
        (market_period[0], market_period[1])).fetchall()
    by_source: dict[str, int] = {}
    by_region: dict[str, int] = {}
    for row in rows:
        by_source[row["source"]] = by_source.get(row["source"], 0) + int(row["n"])
        by_region[row["region"]] = by_region.get(row["region"], 0) + int(row["n"])
    count = rows_total(rows)
    return {"period": market_period, "observation_count": count,
            "by_source": by_source, "by_region": by_region,
            "mean_price_cents_per_kwh": round_ratio(
                sum(int(row["price"]) for row in rows), count)
            if count else 0}
