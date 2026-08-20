"""Split reports: people records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

notification_channel_split = declare_report("notification", ("column", "channel"))

notification_template_split = declare_report("notification", ("column", "template"))

notification_customer_status_split = declare_report(
    "notification", ("joined", "customer", "status")
)

api_key_status_split = declare_report("api_key", ("column", "status"))

api_key_scopes_split = declare_report("api_key", ("column", "scopes"))

api_key_customer_status_split = declare_report("api_key", ("joined", "customer", "status"))
