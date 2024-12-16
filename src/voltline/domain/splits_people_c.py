"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, snapshot_split

notification_channel_split = snapshot_split(
    "notification",
    "channel",
    ("column", "channel"),
    "Notification records by channel across the estate.",
)

notification_template_split = snapshot_split(
    "notification",
    "template",
    ("column", "template"),
    "Notification records by template across the estate.",
)

notification_customer_status_split = snapshot_split(
    "notification",
    "customer_status",
    ("joined", "customer", "status"),
    "Notification records by customer status across the estate.",
)

api_key_status_split = period_split(
    "api_key", "status", ("column", "status"), "Api Key records by status in a period."
)

api_key_scopes_split = period_split(
    "api_key", "scopes", ("column", "scopes"), "Api Key records by scopes in a period."
)

api_key_customer_status_split = period_split(
    "api_key",
    "customer_status",
    ("joined", "customer", "status"),
    "Api Key records by customer status in a period.",
)
