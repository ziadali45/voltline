"""Driver check specs: licence, medical and eyesight checks.

Fleet drivers need periodic licence, medical and eyesight
checks; expiry drives renewal reminders.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, status, text

CHECK_KINDS = ("licence", "medical", "eyesight", "cpc")
CHECK_RESULTS = ("pass", "pass_with_conditions", "fail")
CHECK_STATUSES = ("valid", "expiring", "expired", "superseded")

DRIVER_CHECK = entity(
    "driver_check",
    "driver_checks",
    "A periodic driver check.",
    text("driver_name", required=True, max_length=200, indexed=True),
    enum("kind", CHECK_KINDS, required=True, indexed=True),
    enum("result", CHECK_RESULTS, required=True),
    status(CHECK_STATUSES, "valid"),
    day("checked_on", required=True, indexed=True),
    day("expires_on", required=True, indexed=True),
    integer("points", default=0, minimum=0),
)

DRIVERCHECK_ENTITIES = (DRIVER_CHECK,)
