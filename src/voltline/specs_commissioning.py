"""Commissioning specs: acceptance projects and their checks.

A charge point is not live because it was bolted down. The
project gathers the evidence — electrical test, earthing,
metering accuracy, safety sign-off — as check rows with
attempts, so a failed earth test and its passing recheck both
stay on record, and acceptance is a decision over the latest
result per kind rather than a status someone typed.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, stamp, status, text

CHECK_KINDS = ("electrical", "earthing", "metering", "safety", "network", "signage")
REQUIRED_CHECK_KINDS = ("electrical", "earthing", "metering", "safety")
PROJECT_STATUSES = ("planned", "in_progress", "blocked", "accepted", "rejected")
CHECK_STATUSES = ("pending", "passed", "failed", "waived")

COMMISSIONING_PROJECT = entity(
    "commissioning_project", "commissioning_projects",
    "Acceptance of a site or charge point into live service.",
    ref_to("site"), ref_to("charge_point", required=False),
    status(PROJECT_STATUSES, "planned"),
    text("contractor", required=True, max_length=160),
    text("grid_connection_ref", max_length=80),
    day("planned_on", required=True, indexed=True),
    day("accepted_on", protected=True),
    text("blocked_reason", max_length=500, protected=True),
    text("rejection_reason", max_length=500, protected=True),
    domain_writes_only=True)

COMMISSIONING_CHECK = entity(
    "commissioning_check", "commissioning_checks",
    "One acceptance check attempt with its measured evidence.",
    ref_to("commissioning_project"),
    enum("kind", CHECK_KINDS, required=True, indexed=True),
    status(CHECK_STATUSES, "pending"),
    integer("attempt", required=True, minimum=1, protected=True),
    text("checker", max_length=120),
    stamp("checked_at", indexed=True, protected=True),
    text("measured_value", max_length=200),
    text("notes", max_length=1000),
    domain_writes_only=True)

COMMISSIONING_ENTITIES = (COMMISSIONING_PROJECT, COMMISSIONING_CHECK)
