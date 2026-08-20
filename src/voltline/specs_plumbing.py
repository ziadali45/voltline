"""Plumbing specs: jobs and water meters.

Plumbing jobs are raised per site; water meters are
read monthly to spot leaks.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

JOB_KINDS = ("leak", "blockage", "installation", "inspection")
JOB_STATUSES = ("raised", "in_progress", "done", "cancelled")
JOB_PRIORITIES = ("routine", "urgent", "emergency")

PLUMBING_JOB = entity(
    "plumbing_job",
    "plumbing_jobs",
    "A plumbing job.",
    ref_to("site"),
    enum("kind", JOB_KINDS, required=True, indexed=True),
    enum("priority", JOB_PRIORITIES, required=True),
    status(JOB_STATUSES, "raised"),
    day("raised_on", required=True, indexed=True),
    cents("cost_cents", default=0, minimum=0, protected=True),
)

WATER_METER = entity(
    "water_meter",
    "water_meters",
    "A site water meter.",
    ref_to("site"),
    text("serial", required=True, max_length=100),
    integer("last_reading_litres", default=0, minimum=0, protected=True),
    day("last_read_on", protected=True),
)

PLUMBING_ENTITIES = (PLUMBING_JOB, WATER_METER)
