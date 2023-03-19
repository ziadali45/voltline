"""Operations specs: roaming partners, faults and maintenance jobs."""

from __future__ import annotations

from voltline.spec import Entity, cents, day, enum, integer, ref, stamp, text

PARTNER_STATUSES = ("active", "suspended", "terminated")
FAULT_SEVERITIES = ("low", "medium", "high", "critical")
FAULT_STATUSES = ("open", "acknowledged", "in_progress", "resolved", "closed")
FAULT_SOURCES = ("telemetry", "customer", "operator", "inspection")
JOB_STATUSES = ("scheduled", "in_progress", "completed", "cancelled")

ROAMING_PARTNER = Entity(
    name="roaming_partner",
    table="roaming_partners",
    description="A partner network whose drivers may charge here (and vice versa).",
    fields=(
        text("name", required=True, unique=True, max_length=160),
        text("code", required=True, unique=True, max_length=32),
        enum("status", PARTNER_STATUSES, default="active", indexed=True),
        integer("commission_bps", default=0, minimum=0, maximum=10_000),
        text("settlement_currency", default="USD", max_length=3),
        text("contact_email", max_length=254),
        text("api_base_url", max_length=300),
    ),
)

FAULT = Entity(
    name="fault",
    table="faults",
    description="A reported defect on a charge point or connector.",
    domain_writes_only=True,
    fields=(
        ref("charge_point_id", "charge_point", required=True),
        ref("connector_id", "connector"),
        text("code", required=True, max_length=64),
        enum("severity", FAULT_SEVERITIES, required=True, indexed=True),
        enum("status", FAULT_STATUSES, default="open", indexed=True),
        enum("source", FAULT_SOURCES, default="operator"),
        stamp("reported_at", required=True, indexed=True),
        stamp("resolved_at", protected=True),
        text("description", max_length=2000),
    ),
)

MAINTENANCE_JOB = Entity(
    name="maintenance_job",
    table="maintenance_jobs",
    description="Scheduled or corrective work on a charge point.",
    domain_writes_only=True,
    fields=(
        ref("charge_point_id", "charge_point", required=True),
        ref("fault_id", "fault"),
        text("title", required=True, max_length=200),
        enum("status", JOB_STATUSES, default="scheduled", indexed=True),
        day("scheduled_for", required=True, indexed=True),
        text("technician", max_length=120),
        cents("estimated_cost_cents", default=0, minimum=0),
        cents("actual_cost_cents", minimum=0, protected=True),
        stamp("completed_at", protected=True),
    ),
)

OPERATIONS_ENTITIES = (ROAMING_PARTNER, FAULT, MAINTENANCE_JOB)
