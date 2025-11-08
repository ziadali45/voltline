"""Partner service specs: valet, tyres and detailing.

While vehicles charge, partners offer valet parking, tyre
checks and detailing, booked against a charging visit.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

SERVICE_KINDS = ("valet", "tyre_check", "tyre_replace",
                 "detailing", "windscreen")
BOOKING_STATUSES = ("booked", "done", "cancelled", "no_show")

PARTNER_SERVICE = entity(
    "partner_service", "partner_services",
    "A partner service offering at a site.",
    ref_to("site"),
    enum("kind", SERVICE_KINDS, required=True, indexed=True),
    text("partner", required=True, max_length=200),
    cents("price_cents", required=True, minimum=0),
    integer("capacity_daily", required=True, minimum=1))

SERVICE_BOOKING = entity(
    "service_booking", "service_bookings",
    "A customer booking of a partner service.",
    ref_to("partner_service"), ref_to("customer"),
    status(BOOKING_STATUSES, "booked"),
    day("booked_on", required=True, indexed=True),
    cents("charged_cents", default=0, minimum=0, protected=True),
    integer("rating", protected=True))

PARTNER_SERVICES_ENTITIES = (PARTNER_SERVICE, SERVICE_BOOKING)
