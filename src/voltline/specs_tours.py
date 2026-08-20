"""Tour specs: site tours and visitor bookings.

Prospective hosts and school groups tour sites; bookings are
capacity-checked against the tour.
"""

from __future__ import annotations

from voltline.spec import day, entity, integer, ref_to, status, text

TOUR_STATUSES = ("scheduled", "held", "cancelled")
VISITOR_STATUSES = ("booked", "attended", "no_show", "cancelled")

SITE_TOUR = entity(
    "site_tour",
    "site_tours",
    "A guided tour of a site.",
    ref_to("site"),
    status(TOUR_STATUSES, "scheduled"),
    text("guide", required=True, max_length=120),
    day("tour_on", required=True, indexed=True),
    integer("capacity", required=True, minimum=1),
    integer("booked", default=0, minimum=0, protected=True),
)

TOUR_VISITOR = entity(
    "tour_visitor",
    "tour_visitors",
    "A visitor booked on a tour.",
    ref_to("site_tour"),
    status(VISITOR_STATUSES, "booked"),
    text("name", required=True, max_length=200),
    text("organisation", max_length=200),
    integer("party_size", default=1, minimum=1),
)

TOUR_ENTITIES = (SITE_TOUR, TOUR_VISITOR)
