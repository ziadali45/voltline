"""Community specs: events, sponsorships and stakeholder meetings.

Sites sit in neighbourhoods. Events and sponsorships build
consent, and stakeholder meetings log commitments made.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

EVENT_STATUSES = ("planned", "held", "cancelled")
EVENT_KINDS = ("open_day", "consultation", "school_visit", "cleanup",
               "launch")
SPONSORSHIP_STATUSES = ("proposed", "active", "ended", "declined")
MEETING_STATUSES = ("scheduled", "held", "cancelled")

COMMUNITY_EVENT = entity(
    "community_event", "community_events",
    "A community event at or for a site.",
    ref_to("site"), status(EVENT_STATUSES, "planned"),
    enum("kind", EVENT_KINDS, required=True, indexed=True),
    text("title", required=True, max_length=200),
    day("event_on", required=True, indexed=True),
    integer("attendees", default=0, minimum=0, protected=True),
    cents("cost_cents", default=0, minimum=0))

SPONSORSHIP = entity(
    "sponsorship", "sponsorships",
    "Sponsorship of a local group or event.",
    status(SPONSORSHIP_STATUSES, "proposed"),
    text("recipient", required=True, max_length=200),
    cents("amount_cents", required=True, minimum=1),
    day("starts_on", required=True), day("ends_on", required=True,
                                         indexed=True))

STAKEHOLDER_MEETING = entity(
    "stakeholder_meeting", "stakeholder_meetings",
    "A meeting with local stakeholders and its commitments.",
    ref_to("site"), status(MEETING_STATUSES, "scheduled"),
    text("stakeholder", required=True, max_length=200),
    day("meeting_on", required=True, indexed=True),
    text("commitments", max_length=1000, protected=True))

COMMUNITY_ENTITIES = (COMMUNITY_EVENT, SPONSORSHIP,
                      STAKEHOLDER_MEETING)
