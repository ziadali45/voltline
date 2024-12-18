"""Split reports: operations records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split

fault_status_split = period_split(
    "fault", "status", ("column", "status"), "Fault records by status in a period."
)

fault_severity_split = period_split(
    "fault", "severity", ("column", "severity"), "Fault records by severity in a period."
)

fault_source_split = period_split(
    "fault", "source", ("column", "source"), "Fault records by source in a period."
)

fault_charge_point_status_split = period_split(
    "fault",
    "charge_point_status",
    ("joined", "charge_point", "status"),
    "Fault records by charge point status in a period.",
)

fault_month_split = period_split(
    "fault", "month", ("month", "reported_at"), "Fault records by month in a period."
)

fault_weekday_split = period_split(
    "fault", "weekday", ("weekday", "reported_at"), "Fault records by weekday in a period."
)
