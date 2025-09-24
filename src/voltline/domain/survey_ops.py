"""Survey operations: campaigns, responses and follow-ups.

Responses land only inside an open campaign window. A score of
six or below flags the response and opens a follow-up task in
the same transaction; NPS is promoters minus detractors.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
    transition,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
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
                      opens_on=opens_on.isoformat(), closes_on=closes_on.isoformat(),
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


def resolve_followup(conn: sqlite3.Connection, followup_id: int, *,
                     actor: str, resolved_on: date,
                     resolution_note: str) -> Record:
    """Resolve a detractor follow-up and its response."""
    note = require_text(resolution_note,
                        "resolution states what happened",
                        code="blank_resolution_note")
    with transaction(conn):
        followup = load(conn, "survey_followup", followup_id)
        require_status(followup, "survey_followup",
                       ("open", "contacted"), "resolve")
        result = apply(conn, "survey_followup", followup_id, actor,
                       status="resolved",
                       resolved_on=resolved_on.isoformat(), resolution_note=note)
        apply(conn, "survey_response",
              as_int(followup, "survey_response_id"), actor,
              status="resolved")
        return result


def mark_contacted(conn: sqlite3.Connection, followup_id: int, *, actor: str) -> Record:
    """Mark a follow-up contacted, awaiting outcome."""
    return transition(conn, "survey_followup", followup_id,
                      actor=actor, allowed=("open",),
                      target="contacted", verb="mark contacted")


def campaign_summary(conn: sqlite3.Connection,
                     campaign_id: int) -> Record:
    """Response count, mean score and NPS for one campaign."""
    campaign = load(conn, "survey_campaign", campaign_id)
    rows = conn.execute(
        "SELECT score FROM survey_responses"
        " WHERE survey_campaign_id = ?", (campaign_id,)).fetchall()
    scores = [int(row["score"]) for row in rows]
    promoters = sum(1 for score in scores if score >= PROMOTER_MIN)
    detractors = sum(1 for score in scores if score <= DETRACTOR_MAX)
    total = len(scores)
    nps = round_ratio((promoters - detractors) * 100, total) if total else 0
    return {"campaign_id": campaign_id, "status": campaign["status"],
            "response_count": total,
            "target_responses": campaign["target_responses"],
            "target_permille": permille_of(
                total, as_int(campaign, "target_responses")),
            "mean_score_x10": round_ratio(sum(scores) * 10, total)
            if total else 0,
            "promoters": promoters, "detractors": detractors,
            "nps": nps}


def survey_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Responses and follow-up state in a period."""
    survey_period = checked_period(start, end)
    responses = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(score), 0) AS total FROM survey_responses"
        " WHERE responded_on >= ? AND responded_on <= ?"
        " GROUP BY status",
        (survey_period[0], survey_period[1])).fetchall()
    followups = conn.execute(
        "SELECT status, COUNT(*) AS n FROM survey_followups"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status",
        (survey_period[0], survey_period[1])).fetchall()
    count = sum(int(row["n"]) for row in responses)
    total_score = sum(int(row["total"]) for row in responses)
    return {"period": survey_period, "response_count": count,
            "responses_by_status": {row["status"]: int(row["n"])
                                    for row in responses},
            "mean_score_x10": round_ratio(total_score * 10, count)
            if count else 0,
            "followups_by_status": {row["status"]: int(row["n"])
                                    for row in followups}}
