"""Platform specs: load events, notifications and firmware campaigns."""

from __future__ import annotations

from voltline.spec import Entity, Field, day, enum, integer, ref, stamp, text

LOAD_REASONS = ("grid_signal", "peak_shaving", "maintenance", "emergency")
LOAD_STATUSES = ("scheduled", "active", "completed", "cancelled")
NOTIFICATION_CHANNELS = ("email", "sms", "push")
NOTIFICATION_STATUSES = ("queued", "sent", "failed")
CAMPAIGN_STATUSES = ("draft", "rolling", "completed", "rolled_back")
TARGET_STATUSES = ("pending", "updating", "updated", "failed", "rolled_back")

LOAD_EVENT = Entity(
    name="load_event",
    table="load_events",
    description="A window during which a site's charging power is capped.",
    domain_writes_only=True,
    fields=(
        ref("site_id", "site", required=True),
        stamp("starts_at", required=True, indexed=True),
        stamp("ends_at", required=True),
        Field("cap_kw", "kw", required=True, minimum=0, maximum=100_000),
        enum("reason", LOAD_REASONS, required=True),
        enum("status", LOAD_STATUSES, default="scheduled", indexed=True),
    ),
)

NOTIFICATION = Entity(
    name="notification",
    table="notifications",
    description="A queued customer message; delivery is recorded, not performed.",
    domain_writes_only=True,
    fields=(
        ref("customer_id", "customer", required=True),
        enum("channel", NOTIFICATION_CHANNELS, required=True),
        text("template", required=True, max_length=80),
        enum("status", NOTIFICATION_STATUSES, default="queued", indexed=True),
        stamp("sent_at", protected=True),
        text("payload_summary", max_length=500),
    ),
)

FIRMWARE_CAMPAIGN = Entity(
    name="firmware_campaign",
    table="firmware_campaigns",
    description="A staged firmware rollout to charge points.",
    domain_writes_only=True,
    fields=(
        text("name", required=True, unique=True, max_length=160),
        text("target_version", required=True, max_length=64),
        enum("status", CAMPAIGN_STATUSES, default="draft", indexed=True),
        day("scheduled_for"),
        text("notes", max_length=1000),
    ),
)

CAMPAIGN_TARGET = Entity(
    name="campaign_target",
    table="campaign_targets",
    description="One charge point enrolled in a firmware campaign.",
    domain_writes_only=True,
    fields=(
        ref("campaign_id", "firmware_campaign", required=True),
        ref("charge_point_id", "charge_point", required=True),
        enum("status", TARGET_STATUSES, default="pending", indexed=True),
        text("previous_version", max_length=64, protected=True),
        stamp("reported_at", protected=True),
    ),
    unique_together=(("campaign_id", "charge_point_id"),),
)

PLATFORM_ENTITIES = (LOAD_EVENT, NOTIFICATION, FIRMWARE_CAMPAIGN, CAMPAIGN_TARGET)
