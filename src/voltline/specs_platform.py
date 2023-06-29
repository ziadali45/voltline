"""Platform specs: load events, notifications and firmware campaigns."""

from __future__ import annotations

from voltline.spec import day, entity, enum, kw, ref, stamp, status, text

LOAD_REASONS = ("grid_signal", "peak_shaving", "maintenance", "emergency")
LOAD_STATUSES = ("scheduled", "active", "completed", "cancelled")
NOTIFICATION_CHANNELS = ("email", "sms", "push")
NOTIFICATION_STATUSES = ("queued", "sent", "failed")
CAMPAIGN_STATUSES = ("draft", "rolling", "completed", "rolled_back")
TARGET_STATUSES = ("pending", "updating", "updated", "failed", "rolled_back")

LOAD_EVENT = entity("load_event", "load_events",
    "A window during which a site's charging power is capped.",
    ref("site_id", "site", required=True),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    kw("cap_kw", required=True, minimum=0, maximum=100_000),
    enum("reason", LOAD_REASONS, required=True),
    status(LOAD_STATUSES, "scheduled"),
    domain_writes_only=True)

NOTIFICATION = entity("notification", "notifications",
    "A queued customer message; delivery is recorded, not performed.",
    ref("customer_id", "customer", required=True),
    enum("channel", NOTIFICATION_CHANNELS, required=True),
    text("template", required=True, max_length=80),
    status(NOTIFICATION_STATUSES, "queued"),
    stamp("sent_at", protected=True),
    text("payload_summary", max_length=500),
    domain_writes_only=True)

FIRMWARE_CAMPAIGN = entity("firmware_campaign", "firmware_campaigns",
    "A staged firmware rollout to charge points.",
    text("name", required=True, unique=True, max_length=160),
    text("target_version", required=True, max_length=64),
    status(CAMPAIGN_STATUSES, "draft"),
    day("scheduled_for"),
    text("notes", max_length=1000),
)

CAMPAIGN_TARGET = entity("campaign_target", "campaign_targets",
    "One charge point enrolled in a firmware campaign.",
    ref("campaign_id", "firmware_campaign", required=True),
    ref("charge_point_id", "charge_point", required=True),
    status(TARGET_STATUSES, "pending"),
    text("previous_version", max_length=64, protected=True),
    stamp("reported_at", protected=True),
    domain_writes_only=True, unique_together=(("campaign_id", "charge_point_id"),))

PLATFORM_ENTITIES = (LOAD_EVENT, NOTIFICATION, FIRMWARE_CAMPAIGN, CAMPAIGN_TARGET)
