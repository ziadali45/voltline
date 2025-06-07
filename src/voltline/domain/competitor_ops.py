"""Competitor operations: rivals, observations and market position.

Market position compares the cheapest, dearest and median rival
price in a region against a reference price, so a pricing change
states its percentile rather than a hunch.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    insert,
    load,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

OBSERVATION_SOURCES = ("site_visit", "app", "website",
                       "customer_report")


def track_competitor(conn: sqlite3.Connection, *, actor: str,
                     name: str, region: str,
                     site_count: int = 0) -> Record:
    """Start tracking a rival network in a region."""
    if site_count < 0:
        raise ValidationError("site count must not be negative",
                              code="bad_site_count")
    rival_name = require_text(name, "a competitor carries its name",
                              code="blank_competitor_name")
    rival_region = require_text(region, "a competitor names its region",
                                code="blank_region")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM competitors WHERE name = ?",
            (rival_name,)).fetchone()
        if clash is not None:
            raise StateError(f"competitor {rival_name} already tracked",
                             code="competitor_tracked")
        return insert(conn, "competitor", actor, status="tracked",
                      name=rival_name, region=rival_region,
                      site_count=site_count)


def ignore_competitor(conn: sqlite3.Connection, competitor_id: int, *,
                      actor: str) -> Record:
    """Stop tracking a rival."""
    return transition(conn, "competitor", competitor_id, actor=actor,
                      allowed=("tracked",), target="ignored",
                      verb="ignore")


def observe_price(conn: sqlite3.Connection, competitor_id: int, *,
                  actor: str, source: str, connector_class: str,
                  price_cents_per_kwh: int, observed_on: date,
                  session_fee_cents: int = 0,
                  location: str | None = None) -> Record:
    """Record one observed rival price."""
    if source not in OBSERVATION_SOURCES:
        raise ValidationError(f"unknown observation source {source!r}",
                              code="bad_observation_source")
    if price_cents_per_kwh < 0 or session_fee_cents < 0:
        raise ValidationError("observed prices must not be negative",
                              code="bad_observed_price")
    observed_class = require_text(
        connector_class, "an observation names its connector class",
        code="blank_connector_class")
    with transaction(conn):
        rival = load(conn, "competitor", competitor_id)
        if str(rival["status"]) != "tracked":
            raise StateError("competitor is not tracked",
                             code="competitor_ignored")
        return insert(conn, "price_observation", actor,
                      competitor_id=competitor_id, status="recorded",
                      source=source, connector_class=observed_class,
                      price_cents_per_kwh=price_cents_per_kwh,
                      session_fee_cents=session_fee_cents,
                      observed_on=observed_on.isoformat(),
                      location=location)


def void_observation(conn: sqlite3.Connection, observation_id: int, *,
                     actor: str) -> Record:
    """Void a mistaken price observation."""
    return transition(conn, "price_observation", observation_id,
                      actor=actor, allowed=("recorded",),
                      target="void", verb="void")
