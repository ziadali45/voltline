"""First aid specs: defibrillators and first aid kits.

Defibrillators and kits are checked monthly; pads and
batteries expire on known dates.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

DEVICE_KINDS = ("defibrillator", "first_aid_kit", "eyewash")
DEVICE_STATUSES = ("ready", "needs_attention", "out_of_service")
CHECK_RESULTS = ("ready", "restocked", "fault")

FIRSTAID_DEVICE = entity(
    "firstaid_device",
    "firstaid_devices",
    "A first aid device at a site.",
    ref_to("site"),
    enum("kind", DEVICE_KINDS, required=True, indexed=True),
    text("location", required=True, max_length=200),
    status(DEVICE_STATUSES, "ready"),
    day("pads_expire_on", indexed=True),
    day("last_checked_on", protected=True),
)

FIRSTAID_CHECK = entity(
    "firstaid_check",
    "firstaid_checks",
    "A monthly first aid device check.",
    ref_to("firstaid_device"),
    enum("result", CHECK_RESULTS, required=True),
    text("checker", required=True, max_length=200),
    day("checked_on", required=True, indexed=True),
)

FIRSTAID_ENTITIES = (FIRSTAID_DEVICE, FIRSTAID_CHECK)
