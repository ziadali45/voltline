"""Queue CLI verbs: policy, joining, offers and wait reports."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, arg, bool_arg, period_verb, register_verbs, ts_arg
from voltline.domain import queue_ops, queue_reports
from voltline.specs_network import CONNECTOR_STANDARDS
from voltline.specs_queue import QUEUE_PRIORITIES

QUEUE_VERBS: tuple[Verb, ...] = (
    Verb("queue-policy", "set", "set waiting-list bounds for a site",
         queue_ops.set_queue_policy, args=(
             arg("--site-id", int, required=True),
             arg("--offer-ttl-minutes", int, default=10),
             arg("--max-waiting", int, default=50),
             arg("--max-offers-per-entry", int, default=3),
             arg("--priority-enabled", bool_arg, default=True),
             arg("--status", choices=("active", "paused"), default="active"))),
    Verb("queue-entry", "join", "join a site's connector waiting list",
         queue_ops.join_queue, args=(
             arg("--customer-id", int, required=True),
             arg("--site-id", int, required=True),
             arg("--connector-standard", required=True,
                 choices=CONNECTOR_STANDARDS),
             arg("--joined-at", ts_arg, required=True),
             arg("--vehicle-id", int), arg("--min-power-kw", int, default=0),
             arg("--priority", choices=QUEUE_PRIORITIES, default="standard"))),
    Verb("queue-entry", "offer-next", "offer a free connector to the queue",
         queue_ops.offer_next, args=(
             arg("--site-id", int, required=True), arg("--at", ts_arg))),
    Verb("queue-offer", "respond", "accept or decline a connector offer",
         queue_ops.respond_offer, with_id=True, args=(
             arg("--accept", bool_arg, required=True), arg("--at", ts_arg))),
    Verb("queue-entry", "expire-offers", "sweep lapsed connector offers at a site",
         queue_ops.expire_offers, args=(
             arg("--site-id", int, required=True), arg("--at", ts_arg))),
    Verb("queue-entry", "cancel", "cancel a waiting or offered queue entry",
         queue_ops.cancel_entry, with_id=True, args=(
             arg("--at", ts_arg), arg("--reason"))),
    Verb("queue-entry", "fulfil", "mark an accepted queue entry plugged in",
         queue_ops.fulfil_entry, with_id=True, args=(arg("--at", ts_arg),)),
    Verb("queue-entry", "position", "place in line and estimated wait",
         queue_reports.queue_position, actor=False, with_id=True,
         args=(arg("--at", ts_arg),)),
    Verb("queue-entry", "report", "queue depth, age and offer outcomes at a site",
         queue_reports.site_queue_report, actor=False, args=(
             arg("--site-id", int, required=True), arg("--at", ts_arg))),
    period_verb("queue-entry", "wait-times",
                "fulfilled wait distribution at a site in a period",
                queue_reports.wait_time_report,
                extra=(arg("--site-id", int, required=True),)),
)


def register_queue_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, QUEUE_VERBS)
