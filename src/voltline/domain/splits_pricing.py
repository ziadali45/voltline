"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

from voltline.domain.split import snapshot_split

tariff_status_split = snapshot_split(
    "tariff", "status", ("column", "status"), "Tariff records by status across the estate."
)

tariff_currency_split = snapshot_split(
    "tariff", "currency", ("column", "currency"), "Tariff records by currency across the estate."
)

tariff_energy_rate_cents_per_kwh_band_split = snapshot_split(
    "tariff",
    "energy_rate_cents_per_kwh_band",
    ("band", "energy_rate_cents_per_kwh", ((40, "under_40c"), (70, "40_to_69c")), "70_plus_c"),
    "Tariff records by energy rate cents per kwh band across the estate.",
)

tariff_session_fee_cents_band_split = snapshot_split(
    "tariff",
    "session_fee_cents_band",
    ("band", "session_fee_cents", ((50, "under_50c"), (100, "50_to_99c")), "100_plus_c"),
    "Tariff records by session fee cents band across the estate.",
)

tariff_band_rate_cents_per_kwh_band_split = snapshot_split(
    "tariff_band",
    "rate_cents_per_kwh_band",
    ("band", "rate_cents_per_kwh", ((30, "under_30c"), (60, "30_to_59c")), "60_plus_c"),
    "Tariff Band records by rate cents per kwh band across the estate.",
)

tariff_band_start_minute_band_split = snapshot_split(
    "tariff_band",
    "start_minute_band",
    ("band", "start_minute", ((360, "before_0600"), (1080, "0600_to_1759")), "1800_plus"),
    "Tariff Band records by start minute band across the estate.",
)
