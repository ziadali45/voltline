"""Community CLI verbs: events, sponsorships, meetings."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
)
from voltline.domain import community_ops
from voltline.specs_community import EVENT_KINDS

COMMUNITY_VERBS: tuple[Verb, ...] = (
    Verb(
        "community-event",
        "plan",
        "plan an event",
        community_ops.plan_event,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=EVENT_KINDS),
            arg("--title", required=True),
            arg("--event-on", date_arg, required=True),
            arg("--cost-cents", int, default=0),
        ),
    ),
    Verb(
        "community-event",
        "hold",
        "record a held event",
        community_ops.hold_event,
        with_id=True,
        args=(arg("--attendees", int, required=True),),
    ),
    Verb(
        "sponsorship",
        "propose",
        "propose sponsorship",
        community_ops.propose_sponsorship,
        args=(
            arg("--recipient", required=True),
            arg("--amount-cents", int, required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
        ),
    ),
    Verb(
        "sponsorship",
        "decide",
        "approve or decline sponsorship",
        community_ops.decide_sponsorship,
        with_id=True,
        args=(arg("--approved", bool_arg, required=True),),
    ),
    Verb(
        "stakeholder-meeting",
        "schedule",
        "schedule a meeting",
        community_ops.schedule_meeting,
        args=(
            SITE_ID_ARG,
            arg("--stakeholder", required=True),
            arg("--meeting-on", date_arg, required=True),
        ),
    ),
    Verb(
        "stakeholder-meeting",
        "hold",
        "record a held meeting",
        community_ops.hold_meeting,
        with_id=True,
        args=(arg("--commitments", required=True),),
    ),
    period_verb(
        "community-event",
        "report",
        "events and sponsorship in a period",
        community_ops.community_report,
    ),
    period_verb(
        "community-event",
        "trend",
        "community trend vs previous period",
        community_ops.community_trend,
    ),
)
