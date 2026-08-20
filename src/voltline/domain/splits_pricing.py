"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import declare_report

tariff_status_split = declare_report("tariff", ("column", "status"))

tariff_currency_split = declare_report("tariff", ("column", "currency"))

tariff_energy_rate_cents_per_kwh_band_split = declare_report(
    "tariff",
    ("band", "energy_rate_cents_per_kwh", ((40, "under_40c"), (70, "40_to_69c")), "70_plus_c"),
)

tariff_session_fee_cents_band_split = declare_report(
    "tariff", ("band", "session_fee_cents", ((50, "under_50c"), (100, "50_to_99c")), "100_plus_c")
)

tariff_band_rate_cents_per_kwh_band_split = declare_report(
    "tariff_band",
    ("band", "rate_cents_per_kwh", ((30, "under_30c"), (60, "30_to_59c")), "60_plus_c"),
)

tariff_band_start_minute_band_split = declare_report(
    "tariff_band",
    ("band", "start_minute", ((360, "before_0600"), (1080, "0600_to_1759")), "1800_plus"),
)
