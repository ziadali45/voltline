"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

tariff_band_tariff_status_split = declare_report("tariff_band", ("joined", "tariff", "status"))

roaming_partner_status_split = declare_report("roaming_partner", ("column", "status"))

roaming_partner_settlement_currency_split = declare_report(
    "roaming_partner", ("column", "settlement_currency")
)

roaming_partner_commission_bps_band_split = declare_report(
    "roaming_partner",
    ("band", "commission_bps", ((500, "under_500bps"), (1000, "500_to_999bps")), "1000_plus_bps"),
)

settlement_status_split = declare_report("settlement", ("column", "status"))

settlement_roaming_partner_status_split = declare_report(
    "settlement", ("joined", "roaming_partner", "status")
)
