"""Analysis CLI verbs: deeper period read models by operating area.

Third verb table beside cli_insights and cli_insights_ops; same
declarative Verb/period_verb shapes from cli_common, read-only, no
actor. Functions live in the domain ``*_analysis`` modules.
"""

from __future__ import annotations

from voltline.cli_common import PERIOD_ARGS as _PERIOD
from voltline.cli_common import Verb, arg, limit_verb, period_verb, today_verb
from voltline.domain import (
    fault_analysis,
    load_analysis,
    reservation_analysis,
    roaming_analysis,
    session_analysis,
    tariff_analysis,
)

ANALYSIS_VERBS: tuple[Verb, ...] = (
    period_verb("session", "hourly-profile", "completed charging by start hour",
                session_analysis.hourly_profile),
    period_verb("session", "energy-bands", "completed sessions by energy band",
                session_analysis.energy_bands),
    Verb("session", "customer-concentration", "revenue concentration by customer",
         session_analysis.customer_concentration, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20))),
    Verb("connector", "yield", "revenue and energy per installed kW",
         session_analysis.connector_yield, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20))),
    period_verb("session", "day-type-mix", "weekday against weekend charging",
                session_analysis.day_type_mix),
    Verb("tariff", "revenue-mix", "completed revenue share per tariff",
         tariff_analysis.revenue_mix, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20))),
    period_verb("tariff", "idle-burden", "idle dwell against duration by tariff",
                tariff_analysis.idle_burden),
    limit_verb("tariff", "band-depth", "band coverage and rate spread per tariff",
               tariff_analysis.band_depth),
    Verb("roaming-partner", "commission-yield", "gross commission net per partner",
         roaming_analysis.commission_yield, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="partners to show"))),
    limit_verb("settlement", "cycle", "settlements and terms by status",
               roaming_analysis.settlement_cycle),
    Verb("roaming-partner", "session-quality", "roaming outcomes per partner",
         roaming_analysis.partner_session_quality, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="statuses to show"))),
    period_verb("roaming-partner", "concentration", "roaming gross dependency",
                roaming_analysis.partner_concentration),
    today_verb("settlement", "exposure", "open issued settlement exposure",
               roaming_analysis.settlement_exposure),
    period_verb("reservation", "duration-bands", "bookings by held-window length",
                reservation_analysis.duration_bands),
    Verb("connector", "booking-density", "booking pressure per connector",
         reservation_analysis.connector_density, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="partners to rank"))),
    Verb("customer", "booking-value", "booking outcomes and fees per customer",
         reservation_analysis.customer_booking_value, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="connectors to show"))),
    period_verb("reservation", "status-funnel", "booking outcomes as a funnel",
                reservation_analysis.status_funnel),
    period_verb("reservation", "start-hour-profile", "bookings by start hour",
                reservation_analysis.start_hour_profile),
    period_verb("fault", "severity-mix", "faults and open share by severity",
                fault_analysis.severity_mix),
    period_verb("fault", "source-mix", "fault origin and severe share",
                fault_analysis.source_mix),
    Verb("charge-point", "fault-density", "fault pressure per charge point",
         fault_analysis.charge_point_density, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="points to show"))),
    period_verb("fault", "repair-bands", "resolved faults by repair duration",
                fault_analysis.repair_bands),
    Verb("fault", "code-recurrence", "fault codes that keep coming back",
         fault_analysis.code_recurrence, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="codes to show"))),
    Verb("site", "cap-utilisation", "energy and revenue per grid kW",
         load_analysis.site_cap_utilisation, actor=False,
         args=(*_PERIOD, arg("--limit", int, default=20, help="sites to show"))),
    period_verb("site", "load-event-impact", "capped minutes by event reason",
                load_analysis.load_event_impact),
    today_verb("site", "curtailment-exposure", "upcoming caps against grid",
               load_analysis.curtailment_exposure),
    period_verb("session", "power-bands", "completed sessions by average power",
                load_analysis.session_power_bands),
    # __VERBS__
)
