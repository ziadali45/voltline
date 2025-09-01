"""Relocation specs: charger moves between sites.

Chargers are relocated as demand shifts; each move is planned,
transported and recommissioned at the receiving site.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, ref_to, status, text

RELOCATION_STATUSES = ("planned", "in_transit", "installed",
                       "cancelled")
TRANSPORT_STATUSES = ("booked", "collected", "delivered",
                      "cancelled")

CHARGER_RELOCATION = entity(
    "charger_relocation", "charger_relocations",
    "A charger moving from one site to another.",
    ref_to("charge_point"), ref_to("site"),
    status(RELOCATION_STATUSES, "planned"),
    text("reason", required=True, max_length=500),
    day("planned_on", required=True, indexed=True),
    day("installed_on", protected=True),
    cents("cost_cents", default=0, minimum=0))

RELOCATION_TRANSPORT = entity(
    "relocation_transport", "relocation_transports",
    "Transport booked for a relocation.",
    ref_to("charger_relocation"), status(TRANSPORT_STATUSES, "booked"),
    text("carrier", required=True, max_length=200),
    day("collect_on", required=True, indexed=True),
    day("deliver_on", required=True, indexed=True))

RELOCATION_ENTITIES = (CHARGER_RELOCATION, RELOCATION_TRANSPORT)
