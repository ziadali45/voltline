"""Analysis CLI verbs: deeper period read models by operating area.

Declarative Verb/period_verb shapes from cli_common, read-only, no
actor. Cross-entity report verbs live in cli_cross; functions live
in the domain ``*_analysis`` modules."""

from __future__ import annotations

from voltline.cli_common import (
    Verb,
    limit_verb,
    period_limit_verb,
    period_verb,
    today_limit_verb,
    today_verb,
)
from voltline.domain import (
    account_posture,
    campaign_analysis,
    campaign_schedule,
    connector_analysis,
    connector_outcomes,
    customer_analysis,
    demand_analysis,
    fault_analysis,
    fault_patterns,
    invoice_patterns,
    invoicing_analysis,
    load_analysis,
    load_patterns,
    maintenance_analysis,
    maintenance_outcomes,
    meter_analysis,
    meter_patterns,
    network_analysis,
    network_footprint,
    notification_analysis,
    notification_delivery,
    payment_analysis,
    payment_patterns,
    pricing_analysis,
    reservation_analysis,
    reservation_patterns,
    roaming_analysis,
    roaming_exposure,
    session_analysis,
    session_mix,
    session_patterns,
    tariff_analysis,
    vehicle_analysis,
)

ANALYSIS_VERBS: tuple[Verb, ...] = (
    period_verb(
        "session",
        "hourly-profile",
        "completed charging by start hour",
        session_analysis.hourly_profile,
    ),
    period_verb(
        "session",
        "energy-bands",
        "completed sessions by energy band",
        session_analysis.energy_bands,
    ),
    period_limit_verb(
        "session",
        "customer-concentration",
        "revenue concentration by customer",
        session_analysis.customer_concentration,
    ),
    period_limit_verb(
        "connector", "yield", "revenue and energy per installed kW", session_mix.connector_yield
    ),
    period_verb(
        "session", "day-type-mix", "weekday against weekend charging", session_mix.day_type_mix
    ),
    period_limit_verb(
        "tariff", "revenue-mix", "completed revenue share per tariff", tariff_analysis.revenue_mix
    ),
    period_verb(
        "tariff",
        "idle-burden",
        "idle dwell against duration by tariff",
        tariff_analysis.idle_burden,
    ),
    limit_verb(
        "tariff",
        "band-depth",
        "band coverage and rate spread per tariff",
        tariff_analysis.band_depth,
    ),
    period_limit_verb(
        "roaming-partner",
        "commission-yield",
        "gross commission net per partner",
        roaming_analysis.commission_yield,
        limit_help="partners to show",
    ),
    limit_verb(
        "settlement", "cycle", "settlements and terms by status", roaming_analysis.settlement_cycle
    ),
    period_limit_verb(
        "roaming-partner",
        "session-quality",
        "roaming outcomes per partner",
        roaming_analysis.partner_session_quality,
        limit_help="statuses to show",
    ),
    period_verb(
        "roaming-partner",
        "concentration",
        "roaming gross dependency",
        roaming_exposure.partner_concentration,
    ),
    today_verb(
        "settlement",
        "exposure",
        "open issued settlement exposure",
        roaming_exposure.settlement_exposure,
    ),
    period_verb(
        "reservation",
        "duration-bands",
        "bookings by held-window length",
        reservation_analysis.duration_bands,
    ),
    period_limit_verb(
        "connector",
        "booking-density",
        "booking pressure per connector",
        reservation_analysis.connector_density,
        limit_help="connectors to show",
    ),
    period_limit_verb(
        "customer",
        "booking-value",
        "booking outcomes and fees per customer",
        reservation_analysis.customer_booking_value,
        limit_help="customers to rank",
    ),
    period_verb(
        "reservation",
        "status-funnel",
        "booking outcomes as a funnel",
        reservation_analysis.status_funnel,
    ),
    period_verb(
        "reservation",
        "start-hour-profile",
        "bookings by start hour",
        reservation_patterns.start_hour_profile,
    ),
    period_verb(
        "fault", "severity-mix", "faults and open share by severity", fault_analysis.severity_mix
    ),
    period_verb("fault", "source-mix", "fault origin and severe share", fault_analysis.source_mix),
    period_limit_verb(
        "charge-point",
        "fault-density",
        "fault pressure per charge point",
        fault_analysis.charge_point_density,
        limit_help="points to show",
    ),
    period_verb(
        "fault", "repair-bands", "resolved faults by repair duration", fault_analysis.repair_bands
    ),
    period_limit_verb(
        "fault",
        "code-recurrence",
        "fault codes that keep coming back",
        fault_analysis.code_recurrence,
        limit_help="codes to show",
    ),
    period_limit_verb(
        "site",
        "cap-utilisation",
        "energy and revenue per grid kW",
        load_analysis.site_cap_utilisation,
        limit_help="sites to show",
    ),
    period_verb(
        "site",
        "load-event-impact",
        "capped minutes by event reason",
        load_analysis.load_event_impact,
    ),
    today_verb(
        "site",
        "curtailment-exposure",
        "upcoming caps against grid",
        load_analysis.curtailment_exposure,
    ),
    period_verb(
        "session",
        "power-bands",
        "completed sessions by average power",
        demand_analysis.session_power_bands,
    ),
    period_limit_verb(
        "site",
        "demand-growth",
        "site energy against previous window",
        demand_analysis.site_demand_growth,
        limit_help="sites to rank",
    ),
    period_limit_verb(
        "invoice",
        "collection-rate",
        "billed against collected per customer",
        invoicing_analysis.collection_rate,
        limit_help="customers to rank",
    ),
    period_limit_verb(
        "customer",
        "payment-behaviour",
        "method mix and lateness per customer",
        invoicing_analysis.payment_behaviour,
        limit_help="payers to rank",
    ),
    period_verb(
        "invoice", "tax-rate-mix", "invoice tax by applied rate", invoicing_analysis.tax_rate_mix
    ),
    period_verb(
        "invoice",
        "partial-profile",
        "open invoices by paid share",
        invoice_patterns.partial_payment_profile,
    ),
    period_verb(
        "invoice",
        "size-bands",
        "billed invoices by total size",
        invoice_patterns.invoice_size_bands,
    ),
    limit_verb(
        "customer",
        "credit-headroom",
        "credit utilisation, tightest first",
        customer_analysis.credit_headroom,
    ),
    period_verb(
        "customer", "spend-tiers", "customers by charging spend tier", customer_analysis.spend_tiers
    ),
    period_limit_verb(
        "customer",
        "session-cadence",
        "charging rhythm per customer",
        customer_analysis.session_cadence,
        limit_help="cadence customers to rank",
    ),
    limit_verb(
        "vehicle", "fleet-mix", "vehicles by standard and battery band", customer_analysis.fleet_mix
    ),
    today_verb(
        "api-key", "posture", "key estate by status scope expiry", account_posture.api_key_posture
    ),
    today_verb(
        "firmware-campaign",
        "status-mix",
        "campaign portfolio by status",
        campaign_analysis.status_mix,
    ),
    limit_verb(
        "firmware-campaign",
        "version-adoption",
        "versions by outcome and adoption",
        campaign_analysis.version_adoption,
    ),
    limit_verb(
        "site",
        "campaign-exposure",
        "campaign targets and failures per site",
        campaign_analysis.site_exposure,
    ),
    limit_verb(
        "charge-point",
        "campaign-vendor-outcomes",
        "rollout outcomes by vendor model",
        campaign_schedule.vendor_outcomes,
    ),
    today_verb(
        "firmware-campaign",
        "schedule-horizon",
        "open campaigns by schedule horizon",
        campaign_schedule.schedule_horizon,
    ),
    Verb(
        "notification",
        "channel-mix",
        "delivery outcomes by channel",
        notification_analysis.channel_mix,
        actor=False,
    ),
    limit_verb(
        "notification",
        "template-outcomes",
        "templates ranked by failures",
        notification_analysis.template_outcomes,
    ),
    limit_verb(
        "customer",
        "notification-pressure",
        "message pressure per customer",
        notification_analysis.customer_pressure,
    ),
    limit_verb(
        "notification",
        "retry-candidates",
        "failed groups ranked for retry",
        notification_delivery.retry_candidates,
    ),
    limit_verb(
        "notification",
        "payload-coverage",
        "summary coverage by template channel",
        notification_delivery.payload_coverage,
    ),
    Verb(
        "site",
        "status-mix",
        "sites and estate by lifecycle status",
        network_analysis.site_status_mix,
        actor=False,
    ),
    limit_verb(
        "site",
        "country-footprint",
        "estate footprint by country",
        network_analysis.country_footprint,
    ),
    Verb(
        "charge-point",
        "status-mix",
        "charge points by operating status",
        network_analysis.charge_point_status_mix,
        actor=False,
    ),
    limit_verb(
        "charge-point",
        "vendor-footprint",
        "estate by vendor and model",
        network_footprint.vendor_footprint,
    ),
    limit_verb(
        "charge-point",
        "installed-cohorts",
        "points by installation year",
        network_footprint.installed_cohorts,
    ),
    Verb(
        "connector",
        "status-mix",
        "connectors by operating status",
        connector_analysis.status_mix,
        actor=False,
    ),
    period_verb(
        "connector",
        "power-bands",
        "nameplate bands against completed use",
        connector_analysis.power_bands,
    ),
    limit_verb(
        "connector",
        "cable-profile",
        "cable reach and coverage by standard",
        connector_analysis.cable_profile,
    ),
    limit_verb(
        "site",
        "connector-balance",
        "standard balance and grid exposure per site",
        connector_analysis.site_balance,
    ),
    period_limit_verb(
        "connector",
        "outcome-mix",
        "session outcomes per connector",
        connector_outcomes.outcome_mix,
        limit_help="connectors to rank",
    ),
    today_verb(
        "maintenance-job",
        "status-mix",
        "jobs by lifecycle status and urgency",
        maintenance_analysis.job_status_mix,
    ),
    today_limit_verb(
        "maintenance-job",
        "technician-outcomes",
        "outcomes and load per technician",
        maintenance_analysis.technician_outcomes,
        limit_help="technicians to rank",
    ),
    today_limit_verb(
        "site",
        "maintenance-burden",
        "maintenance burden per site",
        maintenance_analysis.site_burden,
        limit_help="sites to rank",
    ),
    period_verb(
        "maintenance-job",
        "fault-linkage",
        "jobs by linked fault severity",
        maintenance_outcomes.fault_linkage,
    ),
    period_verb(
        "maintenance-job",
        "cost-bands",
        "completed jobs by actual cost band",
        maintenance_outcomes.cost_bands,
    ),
    period_verb(
        "session",
        "meter-power-bands",
        "readings by instantaneous power band",
        meter_analysis.power_bands,
    ),
    period_limit_verb(
        "session",
        "meter-coverage",
        "meter coverage per completed session",
        meter_analysis.session_coverage,
        limit_help="sessions to rank",
    ),
    period_limit_verb(
        "connector",
        "metering",
        "meter volume and span per connector",
        meter_analysis.connector_metering,
        limit_help="plugs to rank",
    ),
    period_verb(
        "session",
        "meter-hourly-profile",
        "readings by recorded hour",
        meter_patterns.hourly_profile,
    ),
    period_verb(
        "session",
        "reading-cadence",
        "gaps between consecutive readings",
        meter_patterns.reading_cadence,
    ),
    period_verb(
        "payment",
        "method-outcomes",
        "completed and refunded money by method",
        payment_analysis.method_mix,
    ),
    period_verb(
        "payment",
        "status-mix",
        "payments by status and reference coverage",
        payment_analysis.status_mix,
    ),
    period_limit_verb(
        "customer",
        "payments",
        "net paid per customer, silent accounts included",
        payment_analysis.customer_payments,
        limit_help="customers to show",
    ),
    period_verb(
        "payment",
        "allocation",
        "invoice-allocated against on-account money",
        payment_analysis.allocation_profile,
    ),
    period_verb(
        "payment",
        "daily-profile",
        "net cash by received day with cumulative",
        payment_patterns.daily_profile,
    ),
    period_verb(
        "vehicle",
        "standard-mix",
        "vehicles and charging by connector standard",
        vehicle_analysis.standard_mix,
    ),
    period_verb(
        "vehicle",
        "capacity-bands",
        "vehicles by battery capacity band",
        vehicle_analysis.capacity_bands,
    ),
    period_limit_verb(
        "customer",
        "fleet",
        "registered vehicles and vehicle charging per customer",
        vehicle_analysis.customer_fleet,
        limit_help="fleet owners to show",
    ),
    period_limit_verb(
        "vehicle",
        "utilisation",
        "per-vehicle charging and battery cycles",
        vehicle_analysis.utilisation,
        limit_help="vehicles to show",
    ),
    period_verb(
        "vehicle",
        "charge-capability",
        "vehicle charge rates against plug estate",
        vehicle_analysis.charge_capability,
    ),
    period_limit_verb(
        "tariff",
        "fee-composition",
        "session and idle fee share per tariff",
        pricing_analysis.fee_composition,
        limit_help="tariffs to show",
    ),
    period_verb("tariff", "tax-yield", "stored tax by tariff tax rate", pricing_analysis.tax_yield),
    period_verb(
        "tariff",
        "currency-mix",
        "completed charging by tariff currency",
        pricing_analysis.currency_mix,
    ),
    period_limit_verb(
        "tariff",
        "min-charge",
        "sessions priced at the tariff minimum",
        pricing_analysis.min_charge_profile,
        limit_help="minimum tariffs to show",
    ),
    period_limit_verb(
        "tariff",
        "idle-yield",
        "idle dwell and idle fee earned per tariff",
        pricing_analysis.idle_fee_yield,
        limit_help="idle tariffs to show",
    ),
    period_verb(
        "session",
        "linkage-mix",
        "vehicle/reservation/invoice linkage shares",
        session_mix.linkage_mix,
    ),
    period_verb(
        "session", "payer-mix", "completed charging by customer or partner", session_mix.payer_mix
    ),
    period_verb(
        "session", "value-bands", "completed sessions by amount band", session_mix.value_bands
    ),
    period_verb(
        "load-event",
        "reason-mix",
        "load events and capped minutes by reason",
        load_analysis.reason_mix,
    ),
    period_verb(
        "load-event", "cap-depth", "cap depth against site grid capacity", load_patterns.cap_depth
    ),
    period_verb(
        "load-event",
        "weekday-profile",
        "load events by start weekday",
        load_patterns.weekday_profile,
    ),
    period_verb(
        "reservation",
        "hold-fee-outcomes",
        "hold fees by booking outcome",
        reservation_patterns.hold_fee_profile,
    ),
    period_verb(
        "fault", "hour-profile", "fault reports by hour of day", fault_patterns.hour_profile
    ),
    period_verb(
        "reservation",
        "weekday-profile",
        "bookings and outcomes by weekday",
        reservation_patterns.weekday_profile,
    ),
    limit_verb(
        "charge-point",
        "firmware-mix",
        "estate and health by firmware version",
        network_analysis.firmware_mix,
    ),
    Verb(
        "site",
        "grid-bands",
        "sites and estate by grid capacity band",
        network_footprint.grid_bands,
        actor=False,
    ),
    Verb(
        "customer",
        "balance-bands",
        "customers by balance against credit limit",
        account_posture.balance_bands,
        actor=False,
    ),
    today_verb(
        "api-key", "expiry-bands", "active keys by time to expiry", account_posture.api_key_expiry
    ),
    period_verb(
        "notification",
        "sent-hour-profile",
        "sent notifications by hour",
        notification_delivery.sent_hour_profile,
    ),
    period_verb(
        "roaming-partner",
        "status-mix",
        "partners and trading by lifecycle status",
        roaming_exposure.partner_status_mix,
    ),
    period_verb(
        "settlement",
        "due-weekday",
        "settlements by due weekday",
        roaming_exposure.settlement_due_weekday,
    ),
    today_verb(
        "firmware-campaign",
        "age-profile",
        "campaigns by scheduled age",
        campaign_schedule.age_profile,
    ),
    period_verb(
        "invoice",
        "due-weekday",
        "invoices and outstanding by due weekday",
        invoice_patterns.due_weekday,
    ),
    period_verb(
        "session",
        "weekday-profile",
        "completed charging by start weekday",
        session_patterns.weekday_profile,
    ),
    period_verb(
        "payment",
        "weekday-profile",
        "net cash received by weekday",
        payment_patterns.weekday_profile,
    ),
    period_verb(
        "fault", "weekday-profile", "fault reports by weekday", fault_patterns.weekday_profile
    ),
    Verb(
        "tariff",
        "band-masks",
        "time-of-use bands by days covered",
        tariff_analysis.band_mask_mix,
        actor=False,
    ),
    period_verb(
        "session",
        "stop-hour-profile",
        "completed sessions by stop hour",
        session_patterns.stop_hour_profile,
    ),
    period_verb(
        "maintenance-job",
        "scheduled-weekday",
        "jobs by scheduled weekday",
        maintenance_outcomes.scheduled_weekday,
    ),
    period_verb(
        "notification",
        "sent-weekday",
        "sent notifications by weekday",
        notification_delivery.sent_weekday,
    ),
    period_verb(
        "invoice",
        "period-lengths",
        "invoices by billing-period length",
        invoice_patterns.period_length_bands,
    ),
    period_verb(
        "firmware-campaign",
        "scheduled-weekday",
        "campaigns by scheduled weekday",
        campaign_schedule.scheduled_weekday,
    ),
    Verb(
        "connector",
        "standard-power",
        "plugs by standard and power band",
        connector_analysis.standard_power_matrix,
        actor=False,
    ),
    Verb(
        "customer",
        "status-mix",
        "customer accounts by lifecycle status",
        customer_analysis.account_status_mix,
        actor=False,
    ),
    Verb(
        "tariff",
        "band-starts",
        "time-of-use bands by start daypart",
        tariff_analysis.band_start_profile,
        actor=False,
    ),
    period_verb(
        "tariff", "session-fees", "tariffs by session-fee band", pricing_analysis.session_fee_bands
    ),
    period_verb(
        "meter-reading",
        "gap-bands",
        "meter reading gaps by silence band",
        meter_patterns.reading_gap_bands,
    ),
    period_verb(
        "load-event",
        "durations",
        "load events by window duration",
        load_patterns.event_duration_bands,
    ),
    period_verb(
        "fault",
        "source-severity",
        "faults by source and severity",
        fault_analysis.source_severity_matrix,
    ),
    period_verb(
        "maintenance-job",
        "estimate-accuracy",
        "completed jobs by actual against estimate",
        maintenance_outcomes.estimate_accuracy,
    ),
    period_verb(
        "payment",
        "allocation-lag",
        "allocated payments against due date",
        payment_patterns.allocation_lag_bands,
    ),
    period_verb(
        "session",
        "idle-bands",
        "completed sessions by idle dwell band",
        session_patterns.idle_duration_bands,
    ),
    Verb(
        "firmware-campaign",
        "target-status",
        "campaign targets by outcome status",
        campaign_analysis.target_status_mix,
        actor=False,
    ),
    period_verb(
        "connector",
        "standard-outcomes",
        "session outcomes by standard",
        connector_outcomes.standard_outcomes,
    ),
)
