"""Site queue operations: join, offer, answer, expire, fulfil.

The queue is fair by construction: offers go to the earliest
waiting entry whose plug standard and minimum power a free
connector can serve, with accessibility and fleet entries ahead
of standard ones only where the site policy enables priority.
Every offer holds its connector (status ``reserved``) inside the
same transaction that records it, so two operators offering at
once cannot promise one plug to two drivers. An entry that
lets its offers lapse ``max_offers_per_entry`` times closes as
expired instead of blocking the head of the queue forever.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from voltline.domain.common import apply, as_int, as_str, insert, load, require_status
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.specs_queue import QUEUE_PRIORITIES
from voltline.store import Record, transaction, visible_record
from voltline.timeutil import format_ts, parse_ts, resolve_moment

_PRIORITY_RANK = {name: rank for rank, name in enumerate(QUEUE_PRIORITIES)}
_OPEN_ENTRY_STATUSES = ("waiting", "offered", "accepted")
_DEFAULT_TTL_MINUTES = 10
_DEFAULT_MAX_WAITING = 50
_DEFAULT_MAX_OFFERS = 3


def policy_for(conn: sqlite3.Connection, site_id: int) -> Record | None:
    row = conn.execute("SELECT id FROM queue_policies WHERE site_id = ?", (site_id,)).fetchone()
    return load(conn, "queue_policy", int(row["id"])) if row else None


def _policy_value(policy: Record | None, field: str, default: int) -> int:
    return as_int(policy, field) if policy is not None else default


def _require_queue_open(policy: Record | None, site_id: int) -> None:
    if policy is not None and as_str(policy, "status") == "paused":
        raise StateError(f"queue at site {site_id} is paused", code="queue_paused")


def set_queue_policy(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    offer_ttl_minutes: int = _DEFAULT_TTL_MINUTES,
    max_waiting: int = _DEFAULT_MAX_WAITING,
    max_offers_per_entry: int = _DEFAULT_MAX_OFFERS,
    priority_enabled: bool = True,
    status: str = "active",
) -> Record:
    """Create or replace the waiting-list bounds for one site."""
    policy_site = load(conn, "site", site_id)
    if as_str(policy_site, "status") == "decommissioned":
        raise StateError(f"site {site_id} is decommissioned", code="site_decommissioned")
    with transaction(conn):
        existing = policy_for(conn, site_id)
        if existing is None:
            return insert(
                conn,
                "queue_policy",
                actor,
                site_id=site_id,
                status=status,
                offer_ttl_minutes=offer_ttl_minutes,
                max_waiting=max_waiting,
                max_offers_per_entry=max_offers_per_entry,
                priority_enabled=priority_enabled,
            )
        return apply(
            conn,
            "queue_policy",
            as_int(existing, "id"),
            actor,
            status=status,
            offer_ttl_minutes=offer_ttl_minutes,
            max_waiting=max_waiting,
            max_offers_per_entry=max_offers_per_entry,
            priority_enabled=priority_enabled,
        )


def join_queue(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    site_id: int,
    connector_standard: str,
    joined_at: datetime,
    vehicle_id: int | None = None,
    min_power_kw: int = 0,
    priority: str = "standard",
) -> Record:
    """Join a site's waiting list, refusing duplicates and overflow.

    One open entry per customer per site: a second join while the
    first is waiting, offered or accepted would let one driver
    hold two places. The vehicle, when named, must belong to the
    customer and its plug standard must match the request, so an
    offer can never be made for a plug the car cannot use.
    """
    if min_power_kw < 0:
        raise ValidationError("minimum power must not be negative", code="bad_min_power")
    with transaction(conn):
        queueing_customer = load(conn, "customer", customer_id)
        require_status(queueing_customer, "customer", ("active",), "join a queue")
        queued_site = load(conn, "site", site_id)
        require_status(queued_site, "site", ("active",), "join a queue at")
        policy = policy_for(conn, site_id)
        _require_queue_open(policy, site_id)
        if vehicle_id is not None:
            vehicle = load(conn, "vehicle", vehicle_id)
            if as_int(vehicle, "customer_id") != customer_id:
                raise StateError(
                    f"vehicle {vehicle_id} does not belong to customer {customer_id}",
                    code="vehicle_owner",
                )
            if as_str(vehicle, "connector_standard") != connector_standard:
                raise StateError(
                    f"vehicle {vehicle_id} uses"
                    f" {as_str(vehicle, 'connector_standard')}, not"
                    f" {connector_standard}",
                    code="plug_mismatch",
                )
        duplicate = conn.execute(
            "SELECT id FROM queue_entries WHERE customer_id = ? AND site_id = ?"
            " AND status IN ('waiting', 'offered', 'accepted')",
            (customer_id, site_id),
        ).fetchone()
        if duplicate is not None:
            raise ConflictError(
                f"customer {customer_id} already holds queue entry"
                f" {int(duplicate['id'])} at site {site_id}",
                code="queue_duplicate",
            )
        waiting = conn.execute(
            "SELECT COUNT(*) AS n FROM queue_entries WHERE site_id = ? AND status = 'waiting'",
            (site_id,),
        ).fetchone()
        max_waiting = _policy_value(policy, "max_waiting", _DEFAULT_MAX_WAITING)
        if int(waiting["n"]) >= max_waiting:
            raise ConflictError(
                f"queue at site {site_id} already holds {max_waiting} waiting entries",
                code="queue_full",
            )
        return insert(
            conn,
            "queue_entry",
            actor,
            customer_id=customer_id,
            vehicle_id=vehicle_id,
            site_id=site_id,
            connector_standard=connector_standard,
            min_power_kw=min_power_kw,
            priority=priority,
            status="waiting",
            joined_at=format_ts(joined_at),
            offered_count=0,
        )


def waiting_entries(conn: sqlite3.Connection, site_id: int, priority_enabled: bool) -> list[Record]:
    rows = conn.execute(
        "SELECT * FROM queue_entries WHERE site_id = ? AND status = 'waiting'", (site_id,)
    ).fetchall()
    entry_entity = get_entity("queue_entry")
    entries = [visible_record(entry_entity, row) for row in rows]

    def order(entry: Record) -> tuple[int, str, int]:
        rank = _PRIORITY_RANK[as_str(entry, "priority")] if priority_enabled else 0
        return rank, as_str(entry, "joined_at"), as_int(entry, "id")

    return sorted(entries, key=order)


def _free_connectors(conn: sqlite3.Connection, site_id: int) -> list[Record]:
    rows = conn.execute(
        "SELECT c.* FROM connectors c"
        " JOIN charge_points cp ON cp.id = c.charge_point_id"
        " WHERE cp.site_id = ? AND c.status = 'available'"
        " AND cp.status = 'online'"
        " AND NOT EXISTS (SELECT 1 FROM queue_offers o"
        "                 WHERE o.connector_id = c.id AND o.status = 'pending')"
        " ORDER BY c.max_power_kw DESC, c.id",
        (site_id,),
    ).fetchall()
    connector_entity = get_entity("connector")
    return [visible_record(connector_entity, row) for row in rows]


def offer_next(
    conn: sqlite3.Connection, *, actor: str, site_id: int, at: datetime | None = None
) -> Record:
    """Offer a free connector to the earliest entry it can serve.

    Entries are considered in queue order; an entry no free
    connector can serve (wrong standard, too little power) keeps
    its place and does not block later entries a free plug fits.
    The connector is reserved in the same transaction. When no
    offer can be made the result says why instead of failing:
    an empty queue or a full car park is a normal state.
    """
    offered_at = resolve_moment(at)
    with transaction(conn):
        offered_site = load(conn, "site", site_id)
        policy = policy_for(conn, as_int(offered_site, "id"))
        _require_queue_open(policy, site_id)
        priority_enabled = bool(policy["priority_enabled"]) if policy else True
        waiting = waiting_entries(conn, site_id, priority_enabled)
        if not waiting:
            return {"site_id": site_id, "offered": False, "reason": "queue_empty"}
        connectors = _free_connectors(conn, site_id)
        if not connectors:
            return {
                "site_id": site_id,
                "offered": False,
                "reason": "no_connector_available",
                "waiting": len(waiting),
            }
        max_offers = _policy_value(policy, "max_offers_per_entry", _DEFAULT_MAX_OFFERS)
        for entry in waiting:
            if as_int(entry, "offered_count") >= max_offers:
                continue
            for connector in connectors:
                if as_str(connector, "standard") != as_str(entry, "connector_standard"):
                    continue
                if as_int(connector, "max_power_kw") < as_int(entry, "min_power_kw"):
                    continue
                ttl = _policy_value(policy, "offer_ttl_minutes", _DEFAULT_TTL_MINUTES)
                expires = offered_at + timedelta(minutes=ttl)
                offer = insert(
                    conn,
                    "queue_offer",
                    actor,
                    queue_entry_id=as_int(entry, "id"),
                    connector_id=as_int(connector, "id"),
                    status="pending",
                    offered_at=format_ts(offered_at),
                    expires_at=format_ts(expires),
                )
                apply(
                    conn,
                    "queue_entry",
                    as_int(entry, "id"),
                    actor,
                    status="offered",
                    offered_count=as_int(entry, "offered_count") + 1,
                    last_offered_at=format_ts(offered_at),
                )
                apply(conn, "connector", as_int(connector, "id"), actor, status="reserved")
                return {
                    "site_id": site_id,
                    "offered": True,
                    "offer": offer,
                    "queue_entry_id": as_int(entry, "id"),
                    "connector_id": as_int(connector, "id"),
                    "expires_at": format_ts(expires),
                }
        return {
            "site_id": site_id,
            "offered": False,
            "reason": "no_matching_connector",
            "waiting": len(waiting),
        }


def _release_connector(conn: sqlite3.Connection, actor: str, connector_id: int) -> None:
    connector = load(conn, "connector", connector_id)
    if as_str(connector, "status") == "reserved":
        apply(conn, "connector", connector_id, actor, status="available")


def _close_or_requeue(
    conn: sqlite3.Connection, actor: str, entry: Record, moment: datetime, *, exhausted_reason: str
) -> str:
    """Return an entry to waiting, or close it when offers ran out."""
    policy = policy_for(conn, as_int(entry, "site_id"))
    max_offers = _policy_value(policy, "max_offers_per_entry", _DEFAULT_MAX_OFFERS)
    if as_int(entry, "offered_count") >= max_offers:
        apply(
            conn,
            "queue_entry",
            as_int(entry, "id"),
            actor,
            status="expired",
            closed_at=format_ts(moment),
            close_reason=exhausted_reason,
        )
        return "expired"
    apply(conn, "queue_entry", as_int(entry, "id"), actor, status="waiting")
    return "waiting"


def respond_offer(
    conn: sqlite3.Connection, offer_id: int, *, actor: str, accept: bool, at: datetime | None = None
) -> Record:
    """Accept or decline a pending offer before it expires.

    Accepting keeps the connector reserved for the driver to plug
    in; declining frees it and returns the entry to the queue
    unless its offer allowance is exhausted. Answering after the
    expiry instant is refused — the sweep owns that transition,
    so an expired hold is never silently revived.
    """
    responded_at = resolve_moment(at)
    with transaction(conn):
        offer = load(conn, "queue_offer", offer_id)
        require_status(offer, "queue_offer", ("pending",), "respond to")
        if responded_at > parse_ts(as_str(offer, "expires_at")):
            raise StateError(
                f"queue offer {offer_id} expired at {as_str(offer, 'expires_at')}",
                code="offer_expired",
            )
        entry = load(conn, "queue_entry", as_int(offer, "queue_entry_id"))
        if accept:
            answered = apply(
                conn,
                "queue_offer",
                offer_id,
                actor,
                status="accepted",
                responded_at=format_ts(responded_at),
            )
            apply(conn, "queue_entry", as_int(entry, "id"), actor, status="accepted")
            return {
                "offer": answered,
                "queue_entry_id": as_int(entry, "id"),
                "entry_status": "accepted",
                "connector_id": as_int(offer, "connector_id"),
            }
        answered = apply(
            conn,
            "queue_offer",
            offer_id,
            actor,
            status="declined",
            responded_at=format_ts(responded_at),
        )
        _release_connector(conn, actor, as_int(offer, "connector_id"))
        entry_status = _close_or_requeue(
            conn, actor, entry, responded_at, exhausted_reason="declined final offer"
        )
        return {
            "offer": answered,
            "queue_entry_id": as_int(entry, "id"),
            "entry_status": entry_status,
            "connector_id": as_int(offer, "connector_id"),
        }


def expire_offers(
    conn: sqlite3.Connection, *, actor: str, site_id: int, at: datetime | None = None
) -> Record:
    """Sweep pending offers past expiry at one site.

    Each lapsed offer frees its connector; its entry requeues or
    closes as expired once the policy's offer allowance is used
    up, so a driver who never answers cannot hold the head of
    the queue through repeated holds.
    """
    swept_at = resolve_moment(at)
    with transaction(conn):
        expiring_site = load(conn, "site", site_id)
        rows = conn.execute(
            "SELECT o.id FROM queue_offers o"
            " JOIN queue_entries e ON e.id = o.queue_entry_id"
            " WHERE e.site_id = ? AND o.status = 'pending'"
            " AND o.expires_at < ? ORDER BY o.expires_at, o.id",
            (as_int(expiring_site, "id"), format_ts(swept_at)),
        ).fetchall()
        expired_offers: list[int] = []
        requeued: list[int] = []
        closed: list[int] = []
        for row in rows:
            offer = load(conn, "queue_offer", int(row["id"]))
            apply(
                conn,
                "queue_offer",
                as_int(offer, "id"),
                actor,
                status="expired",
                responded_at=format_ts(swept_at),
            )
            _release_connector(conn, actor, as_int(offer, "connector_id"))
            entry = load(conn, "queue_entry", as_int(offer, "queue_entry_id"))
            outcome = _close_or_requeue(
                conn, actor, entry, swept_at, exhausted_reason="offers expired unanswered"
            )
            expired_offers.append(as_int(offer, "id"))
            (closed if outcome == "expired" else requeued).append(as_int(entry, "id"))
        return {
            "site_id": site_id,
            "at": format_ts(swept_at),
            "expired_offer_ids": expired_offers,
            "requeued_entry_ids": requeued,
            "closed_entry_ids": closed,
        }


def cancel_entry(
    conn: sqlite3.Connection,
    entry_id: int,
    *,
    actor: str,
    at: datetime | None = None,
    reason: str | None = None,
) -> Record:
    """Cancel a waiting or offered entry, freeing any held connector."""
    cancelled_at = resolve_moment(at)
    with transaction(conn):
        entry = load(conn, "queue_entry", entry_id)
        require_status(entry, "queue_entry", ("waiting", "offered"), "cancel")
        pending = conn.execute(
            "SELECT id, connector_id FROM queue_offers"
            " WHERE queue_entry_id = ? AND status = 'pending'",
            (entry_id,),
        ).fetchall()
        for row in pending:
            apply(
                conn,
                "queue_offer",
                int(row["id"]),
                actor,
                status="expired",
                responded_at=format_ts(cancelled_at),
            )
            _release_connector(conn, actor, int(row["connector_id"]))
        return apply(
            conn,
            "queue_entry",
            entry_id,
            actor,
            status="cancelled",
            closed_at=format_ts(cancelled_at),
            close_reason=reason or "cancelled by driver",
        )


def fulfil_entry(
    conn: sqlite3.Connection, entry_id: int, *, actor: str, at: datetime | None = None
) -> Record:
    """Mark an accepted entry fulfilled as the driver plugs in.

    The held connector moves to charging; session start remains
    the record of energy delivered, this closes the wait.
    """
    fulfilled_at = resolve_moment(at)
    with transaction(conn):
        entry = load(conn, "queue_entry", entry_id)
        require_status(entry, "queue_entry", ("accepted",), "fulfil")
        accepted = conn.execute(
            "SELECT connector_id FROM queue_offers"
            " WHERE queue_entry_id = ? AND status = 'accepted'"
            " ORDER BY id DESC LIMIT 1",
            (entry_id,),
        ).fetchone()
        if accepted is not None:
            connector = load(conn, "connector", int(accepted["connector_id"]))
            if as_str(connector, "status") == "reserved":
                apply(conn, "connector", int(accepted["connector_id"]), actor, status="charging")
        wait_minutes = int(
            (fulfilled_at - parse_ts(as_str(entry, "joined_at"))).total_seconds() // 60
        )
        closed = apply(
            conn,
            "queue_entry",
            entry_id,
            actor,
            status="fulfilled",
            closed_at=format_ts(fulfilled_at),
            close_reason="plugged in",
        )
        return {"entry": closed, "wait_minutes": wait_minutes}
