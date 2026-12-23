"""Reference domain: e-commerce order processing.

Six specialist agents (+ a backup payment agent and a support agent) wired
through the generic framework. Everything is deterministic and offline.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .agents import Agent, InboxAgent, StepOutcome
from .messages import A2AMessage, Message, make_message
from .orchestrator import Orchestrator
from .router import Router

DEFAULT_STOCK = {"SKU-LAPTOP": 5, "SKU-MOUSE": 50, "SKU-MONITOR": 3,
                 "SKU-DESK": 0, "SKU-HDMI": 100}

#: Sample context so every agent can run on a plain Message (Task 1 demo).
DEMO_ORDER_CONTEXT: Dict[str, Any] = {
    "order_id": "ORD-DEMO", "customer_id": "C-1",
    "items": [{"sku": "SKU-MOUSE", "qty": 2, "unit_price": 25.0}],
    "total": 50.0, "payment_method": "card", "shipping_country": "US",
    "billing_country": "US", "status": "paid",
}


def _tx(order_id: str, total: float) -> str:
    return "TX-" + uuid.uuid5(uuid.NAMESPACE_URL, f"{order_id}:{total}").hex[:10].upper()


class IntakeAgent(Agent):
    """Validates the basket and computes the order total."""

    ROLE = "order intake"
    DEFAULT_CAPABILITIES = ("order.placed",)
    REQUIRED_CONTEXT = ("order_id", "customer_id", "items")

    def handle(self, msg: Message) -> StepOutcome:
        ctx = msg.context
        items = ctx.get("items", [])
        oid = ctx.get("order_id", msg.content)
        if not items:
            return StepOutcome(f"[Intake] {oid} rejected: empty basket", "notify.customer",
                               {"status": "rejected", "reason": "empty_basket"})
        total = round(sum(i["qty"] * i["unit_price"] for i in items), 2)
        return StepOutcome(f"[Intake] {oid} validated: {len(items)} line(s), total ${total:,.2f}",
                           "inventory.check",
                           {"total": total, "item_count": sum(i["qty"] for i in items),
                            "status": "validated"})


class InventoryAgent(Agent):
    """Stateful: owns a stock table and reserves units."""

    ROLE = "inventory"
    DEFAULT_CAPABILITIES = ("inventory.check",)
    REQUIRED_CONTEXT = ("order_id", "items")

    def __init__(self, name: str = "inventory", stock: Optional[Dict[str, int]] = None,
                 **kw: Any) -> None:
        super().__init__(name, **kw)
        self.stock: Dict[str, int] = dict(stock if stock is not None else DEFAULT_STOCK)

    def handle(self, msg: Message) -> StepOutcome:
        items = msg.context.get("items", [])
        short = [i["sku"] for i in items if self.stock.get(i["sku"], 0) < i["qty"]]
        if short:
            return StepOutcome(f"[Inventory] insufficient stock for {', '.join(short)}",
                               "notify.customer",
                               {"status": "rejected", "reason": "out_of_stock", "out_of_stock": short})
        reserved = {i["sku"]: i["qty"] for i in items}
        for sku, qty in reserved.items():
            self.stock[sku] -= qty
        wh = "WH-EAST" if msg.context.get("shipping_country", "US") == "US" else "WH-GLOBAL"
        return StepOutcome(f"[Inventory] reserved {sum(reserved.values())} unit(s) at {wh}",
                           "risk.assess", {"reserved": reserved, "warehouse": wh, "status": "reserved"})


class FraudAgent(Agent):
    """Rule-based risk scoring; orders at or above the threshold are held."""

    ROLE = "fraud screening"
    DEFAULT_CAPABILITIES = ("risk.assess",)
    REQUIRED_CONTEXT = ("total", "customer_id")

    def __init__(self, name: str = "fraud", threshold: int = 60, **kw: Any) -> None:
        super().__init__(name, **kw)
        self.threshold = threshold

    def handle(self, msg: Message) -> StepOutcome:
        ctx, score, flags = msg.context, 0, []
        if ctx.get("total", 0) > 1000:
            score += 35; flags.append("high_value")
        if ctx.get("customer_is_new", False):
            score += 25; flags.append("new_customer")
        if ctx.get("billing_country", "US") != ctx.get("shipping_country", "US"):
            score += 30; flags.append("country_mismatch")
        updates = {"risk_score": score, "risk_flags": flags}
        if score >= self.threshold:
            updates.update(status="held_for_review", reason="risk_score_over_threshold")
            return StepOutcome(f"[Fraud] score {score} >= {self.threshold}: held for review {flags}",
                               "notify.customer", updates)
        updates["status"] = "risk_cleared"
        return StepOutcome(f"[Fraud] score {score} < {self.threshold}: cleared {flags}",
                           "payment.charge", updates)


class PaymentAgent(Agent):
    """Captures payment unless the amount exceeds the card limit."""

    ROLE = "payment"
    DEFAULT_CAPABILITIES = ("payment.charge",)
    REQUIRED_CONTEXT = ("total", "payment_method")

    def __init__(self, name: str = "payment", priority: int = 10, **kw: Any) -> None:
        super().__init__(name, priority=priority, **kw)

    def handle(self, msg: Message) -> StepOutcome:
        ctx = msg.context
        total, limit = ctx.get("total", 0.0), ctx.get("card_limit")
        if limit is not None and total > limit:
            return StepOutcome(f"[Payment:{self.name}] declined: ${total:,.2f} exceeds limit ${limit:,.2f}",
                               "notify.customer",
                               {"payment_status": "declined", "status": "payment_declined",
                                "reason": "limit_exceeded", "gateway": self.name})
        txn = _tx(ctx.get("order_id", str(msg.content)), total)
        return StepOutcome(f"[Payment:{self.name}] captured ${total:,.2f} ({ctx.get('payment_method', 'card')}) {txn}",
                           "shipping.schedule",
                           {"payment_status": "captured", "transaction_id": txn,
                            "gateway": self.name, "status": "paid"})


class BackupPaymentAgent(PaymentAgent):
    """Same capability, lower priority: the deliberate overlap for Task 3."""

    ROLE = "backup payment"

    def __init__(self, name: str = "payment_backup", priority: int = 1, **kw: Any) -> None:
        super().__init__(name, priority=priority, **kw)


class ShippingAgent(Agent):
    """Context-aware: honours speed and budget, adds an international surcharge."""

    ROLE = "shipping"
    DEFAULT_CAPABILITIES = ("shipping.schedule",)
    REQUIRED_CONTEXT = ("order_id", "shipping_country")
    RATES = {"standard": (5.99, 5), "express": (19.99, 2)}

    def handle(self, msg: Message) -> StepOutcome:
        ctx = msg.context
        speed, budget = ctx.get("shipping_speed", "standard"), ctx.get("shipping_budget")
        downgraded = False
        if speed == "express" and budget is not None and budget < self.RATES["express"][0]:
            speed, downgraded = "standard", True                   # context changes behaviour
        cost, days = self.RATES.get(speed, self.RATES["standard"])
        intl = ctx.get("shipping_country", "US") != "US"
        if intl:
            cost, days = cost + 15.0, days + 3
        carrier = "GlobalPost" if intl else "FastShip"
        tracking = "TRK-" + uuid.uuid5(uuid.NAMESPACE_URL, str(ctx.get("order_id"))).hex[:8].upper()
        note = " (express downgraded: budget too low)" if downgraded else ""
        return StepOutcome(f"[Shipping] {carrier} {speed}, ETA {days}d, ${cost:.2f}{note}",
                           "notify.customer",
                           {"carrier": carrier, "shipping_speed": speed, "eta_days": days,
                            "shipping_cost": round(cost, 2), "tracking_id": tracking,
                            "downgraded": downgraded, "status": "shipped"})


class NotificationAgent(Agent):
    """Terminal agent: writes the customer message and ends the chain."""

    ROLE = "notification"
    DEFAULT_CAPABILITIES = ("notify.customer",)
    REQUIRED_CONTEXT = ("order_id", "status")
    TEMPLATES = {
        "shipped": "Your order {oid} is on its way ({carrier}, ETA {eta} days).",
        "rejected": "Sorry, order {oid} could not be accepted ({reason}).",
        "held_for_review": "Order {oid} needs a quick manual review; we will email you shortly.",
        "payment_declined": "Payment for order {oid} was declined ({reason}).",
    }

    def __init__(self, name: str = "notifier", **kw: Any) -> None:
        super().__init__(name, **kw)
        self.outbox: List[str] = []

    def handle(self, msg: Message) -> StepOutcome:
        ctx = msg.context
        tpl = self.TEMPLATES.get(ctx.get("status", ""), "Order {oid} status: {status}.")
        text = tpl.format(oid=ctx.get("order_id", "?"), carrier=ctx.get("carrier", "-"),
                          eta=ctx.get("eta_days", "-"), reason=ctx.get("reason", "-"),
                          status=ctx.get("status", "?"))
        self.outbox.append(text)
        return StepOutcome(f"[Notify] {text}", None,
                           {"notification_sent": True, "channel": ctx.get("channel", "email")})


class SupportAgent(Agent):
    """Intent-based dispatch (Task 2): branches on ``msg.intent``."""

    ROLE = "customer support"
    DEFAULT_CAPABILITIES = ("refund.request", "order.status")

    def handle(self, msg: Message) -> StepOutcome:
        if msg.intent == "refund.request":
            return StepOutcome(f"[Support] refund opened for {msg.content}")
        if msg.intent == "order.status":
            return StepOutcome(f"[Support] status of {msg.content}: {msg.context.get('status', 'unknown')}")
        return StepOutcome(f"[Support] cannot handle intent {msg.intent!r}")


# --------------------------------------------------------------------------
@dataclass
class System:
    router: Router
    orchestrator: Orchestrator
    agents: Dict[str, Agent]
    inbox: InboxAgent


def build_system(*, stock: Optional[Dict[str, int]] = None, fraud_threshold: int = 60,
                 strategy: str = "priority", max_hops: int = 10) -> System:
    """Create a fresh, isolated system (no shared state between calls)."""
    router = Router(default_strategy=strategy)
    inbox = InboxAgent()
    agents = {a.name: router.register(a) for a in (
        IntakeAgent("intake"), InventoryAgent("inventory", stock=stock),
        FraudAgent("fraud", threshold=fraud_threshold), PaymentAgent("payment"),
        BackupPaymentAgent("payment_backup"), ShippingAgent("shipping"),
        NotificationAgent("notifier"), SupportAgent("support"))}
    orch = Orchestrator(router, max_hops=max_hops, strategy=strategy, audit=inbox)
    return System(router, orch, agents, inbox)


# --------------------------------------------------------------------------
def _order(oid: str, cust: str, items: List[Dict[str, Any]], **ctx: Any) -> A2AMessage:
    base = {"order_id": oid, "customer_id": cust, "items": items,
            "payment_method": "card", "shipping_country": "US", "billing_country": "US"}
    base.update(ctx)
    return make_message("customer", "order.placed", oid, **base)


def scenario_messages() -> Dict[str, A2AMessage]:
    """Six named input scenarios used by the demo, the tests and the dashboard."""
    laptop = {"sku": "SKU-LAPTOP", "qty": 1, "unit_price": 1200.0}
    mouse = {"sku": "SKU-MOUSE", "qty": 2, "unit_price": 25.0}
    monitor = {"sku": "SKU-MONITOR", "qty": 2, "unit_price": 450.0}
    desk = {"sku": "SKU-DESK", "qty": 1, "unit_price": 320.0}
    hdmi = {"sku": "SKU-HDMI", "qty": 1, "unit_price": 12.0}
    ctx_missing = _order("ORD-1006", "C-77", [hdmi])
    del ctx_missing.context["payment_method"]
    return {
        "happy_path": _order("ORD-1001", "C-42", [laptop, mouse], card_limit=5000),
        "out_of_stock": _order("ORD-1002", "C-43", [desk]),
        "fraud_hold": _order("ORD-1003", "C-99", [monitor, laptop], customer_is_new=True,
                             shipping_country="BR", card_limit=9000),
        "payment_declined": _order("ORD-1004", "C-44", [laptop], card_limit=300),
        "express_low_budget": _order("ORD-1005", "C-45", [mouse, hdmi], shipping_speed="express",
                                     shipping_budget=10.0, card_limit=500),
        "missing_context": ctx_missing,
    }
