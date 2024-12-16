"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import period_split, snapshot_split

tariff_band_tariff_status_split = snapshot_split(
    "tariff_band",
    "tariff_status",
    ("joined", "tariff", "status"),
    "Tariff Band records by tariff status across the estate.",
)

roaming_partner_status_split = snapshot_split(
    "roaming_partner",
    "status",
    ("column", "status"),
    "Roaming Partner records by status across the estate.",
)

roaming_partner_settlement_currency_split = snapshot_split(
    "roaming_partner",
    "settlement_currency",
    ("column", "settlement_currency"),
    "Roaming Partner records by settlement currency across the estate.",
)

roaming_partner_commission_bps_band_split = snapshot_split(
    "roaming_partner",
    "commission_bps_band",
    ("band", "commission_bps", ((500, "under_500bps"), (1000, "500_to_999bps")), "1000_plus_bps"),
    "Roaming Partner records by commission bps band across the estate.",
)

settlement_status_split = period_split(
    "settlement", "status", ("column", "status"), "Settlement records by status in a period."
)

settlement_roaming_partner_status_split = period_split(
    "settlement",
    "roaming_partner_status",
    ("joined", "roaming_partner", "status"),
    "Settlement records by roaming partner status in a period.",
)
