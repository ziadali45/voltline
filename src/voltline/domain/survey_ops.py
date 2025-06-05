"""Survey operations: campaigns, responses and follow-ups.

Responses land only inside an open campaign window. A score of
six or below flags the response and opens a follow-up task in
the same transaction; NPS is promoters minus detractors.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    as_int,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

CAMPAIGN_KINDS = ("nps", "satisfaction", "post_install", "churn")
DETRACTOR_MAX = 6
PROMOTER_MIN = 9


def create_campaign(conn: sqlite3.Connection, *, actor: str,
                    title: str, kind: str, opens_on: date,
                    closes_on: date,
                    target_responses: int = 100) -> Record:
    """Create a draft survey campaign."""
    if kind not in CAMPAIGN_KINDS:
        raise ValidationError(f"unknown campaign kind {kind!r}",
                              code="bad_campaign_kind")
    if closes_on < opens_on:
        raise ValidationError("a campaign cannot close before it opens",
                              code="campaign_closes_before_open")
    if target_responses < 1:
        raise ValidationError("target must be positive",
                              code="bad_target_responses")
    campaign_title = require_text(title, "a campaign carries its title",
                                  code="blank_campaign_title")
    with transaction(conn):
        return insert(conn, "survey_campaign", actor, status="draft",
                      title=campaign_title, kind=kind,
                      opens_on=opens_on.isoformat(),
                      closes_on=closes_on.isoformat(),
                      target_responses=target_responses)


def set_campaign_status(conn: sqlite3.Connection, campaign_id: int, *,
                        actor: str, status: str) -> Record:
    """Open or close a survey campaign."""
    if status not in ("open", "closed"):
        raise ValidationError(f"cannot move a campaign to {status!r}",
                              code="bad_campaign_status")
    allowed = ("draft",) if status == "open" else ("draft", "open")
    return transition(conn, "survey_campaign", campaign_id,
                      actor=actor, allowed=allowed, target=status,
                      verb="move")


def record_response(conn: sqlite3.Connection, campaign_id: int, *,
                    actor: str, score: int, responded_on: date,
                    comment: str | None = None,
                    customer_id: int | None = None,
                    followup_owner: str = "support") -> Record:
    """Record a response; detractors raise a follow-up."""
    if not 0 <= score <= 10:
        raise ValidationError("score sits outside 0..10",
                              code="bad_survey_score")
    with transaction(conn):
        campaign = load(conn, "survey_campaign", campaign_id)
        require_status(campaign, "survey_campaign", ("open",),
                       "record responses for")
        if not str(campaign["opens_on"]) <= responded_on.isoformat() \
                <= str(campaign["closes_on"]):
            raise ValidationError("response is outside the campaign "
                                  "window", code="response_outside_window")
        respondent_id = None
        if customer_id is not None:
            respondent = load(conn, "customer", customer_id)
            respondent_id = as_int(respondent, "id")
        flagged = score <= DETRACTOR_MAX
        response = insert(conn, "survey_response", actor,
                          survey_campaign_id=campaign_id,
                          customer_id=respondent_id,
                          status="flagged" if flagged else "recorded",
                          score=score, comment=comment,
                          responded_on=responded_on.isoformat())
        if flagged:
            insert(conn, "survey_followup", actor,
                   survey_response_id=as_int(response, "id"),
                   status="open", owner=followup_owner,
                   due_on=(responded_on
                           + timedelta(days=3)).isoformat())
        return response
