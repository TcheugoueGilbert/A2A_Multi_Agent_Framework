"""Run every task of the assignment end to end and write all artefacts.

Usage:  python examples/run_all_tasks.py
Outputs (in ./outputs): sample_outputs.txt, trace_log.json, metrics.json, charts/*.png
"""
from __future__ import annotations

import io
import json
import os
import sys
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from a2a import (A2AMessage, CircularDelegationError, DelegationLog, InboxAgent,  # noqa: E402
                 InvalidIntentError, Message, MisroutedMessageError, RelayAgent,
                 Router, TTLExceededError, TimestampedMessage, ValidatedMessage,
                 build_system, export_trace, make_message)
from a2a.agents import BuggyAgent, FixedAgent  # noqa: E402
from a2a.ecommerce import (DEMO_ORDER_CONTEXT, BackupPaymentAgent, FraudAgent,  # noqa: E402
                           IntakeAgent, InventoryAgent, NotificationAgent, PaymentAgent,
                           ShippingAgent, SupportAgent, scenario_messages)
from a2a import viz  # noqa: E402

OUT = os.path.join(ROOT, "outputs")
CHARTS = os.path.join(OUT, "charts")


def banner(title: str) -> None:
    print("\n" + "=" * 72 + f"\n{title}\n" + "=" * 72)


def task1() -> dict:
    banner("TASK 1 - Agent design & specialisation")
    msg = Message("customer", "order.placed", "ORD-DEMO", dict(DEMO_ORDER_CONTEXT))
    agents = [IntakeAgent("intake"), InventoryAgent("inventory"), FraudAgent("fraud"),
              PaymentAgent("payment"), ShippingAgent("shipping"), NotificationAgent("notifier")]
    print("Polymorphism: same call receive(msg), different role-specific output")
    for a in agents:
        print(f"  {type(a).__name__:<18} -> {a.receive(msg)}")
    inv = agents[1]
    print("\nStateful agent: inventory history after one call ->", len(inv.history), "entry;",
          "stock SKU-MOUSE =", inv.stock["SKU-MOUSE"])
    print("\nMutable class attribute pitfall")
    a, b = BuggyAgent("A"), BuggyAgent("B")
    a.receive("x"); b.receive("y")
    print("  BUG  : A.history =", a.history, "| B.history =", b.history, "| shared:", a.history is b.history)
    fa, fb = FixedAgent("A"), FixedAgent("B")
    fa.receive("x"); fb.receive("y")
    print("  FIXED: A.history =", fa.history, "| B.history =", fb.history, "| shared:", fa.history is fb.history)
    BuggyAgent.history.clear()
    return {"agents": [type(a).__name__ for a in agents]}


def task2() -> dict:
    banner("TASK 2 - Structured messages")
    msgs = [Message("customer", "order.placed", "ORD-1"), Message("intake", "inventory.check", "ORD-1"),
            Message("fraud", "payment.charge", "ORD-1"), Message("payment", "shipping.schedule", "ORD-1"),
            Message("shipping", "notify.customer", "ORD-1"), Message("customer", "refund.request", "ORD-1")]
    for m in msgs:
        print(" ", m)
    support, inbox = SupportAgent("support"), InboxAgent()
    print("\nIntent-based dispatch (same agent, behaviour depends on msg.intent):")
    for m in (msgs[5], Message("customer", "order.status", "ORD-1", {"status": "shipped"}), msgs[0]):
        inbox.receive(m)
        print(f"  [{m.intent:<14}] {support.receive(m)}")
    print("\nValidatedMessage:")
    try:
        ValidatedMessage("x", "make.coffee", "?")
    except InvalidIntentError as exc:
        print("  rejected ->", exc)
    print("  accepted ->", ValidatedMessage("x", "order.placed", "ORD-1"))
    print("\nTimestampedMessage:", TimestampedMessage("x", "order.placed", "ORD-1"))
    print("\nInboxAgent audit trail:")
    print(inbox.audit_trail())
    return {"intents": sorted({m.intent for m in msgs})}


def task3() -> dict:
    banner("TASK 3 - Capability-based routing")
    system = build_system()
    router = system.router
    print(router.show_registry())
    print("\nCapability inventory (inverted index):")
    print(router.show_inventory())
    for strategy in ("first_match", "all_match", "priority"):
        r = router.route("payment.charge", strategy)
        print(f"\n  {strategy:<12} payment.charge -> {r.names}")
    print("\nOverlap risk: register the backup gateway FIRST")
    rt = Router()
    rt.register(BackupPaymentAgent("payment_backup"))
    rt.register(PaymentAgent("payment"))
    for strategy in ("first_match", "priority"):
        print(f"  {strategy:<12} -> {rt.route('payment.charge', strategy).names}   (first_match depends on registration order)")
    r = router.route("payment.charg")
    print("\nUnroutable intent (typo) ->", r.ok, "\n  diagnostics:", r.diagnostics)

    # load distribution experiment: 30 messages, 3 payment agents
    dist = {}
    for strategy in ("first_match", "priority", "round_robin", "least_loaded"):
        rt = Router()
        pool = [rt.register(PaymentAgent(n, priority=p)) for n, p in (("pay_a", 10), ("pay_b", 5), ("pay_c", 1))]
        m = Message("test", "payment.charge", "ORD-X", {"total": 10.0, "payment_method": "card"})
        for _ in range(30):
            rt.route("payment.charge", strategy).agents[0].receive(m)
        dist[strategy] = {a.name: a.processed_count for a in pool}
        print(f"  load[{strategy:<12}] {dist[strategy]}")
    return {"distribution": dist, "overlaps": router.overlaps()}


def task4() -> dict:
    banner("TASK 4 - Delegation between agents")
    log = DelegationLog()
    coord = RelayAgent("coordinator", ["order.placed"], "plans the order")
    wh = RelayAgent("warehouse", ["inventory.check"], "picks and packs")
    courier = RelayAgent("courier", ["shipping.schedule"], "books carrier")
    coord.downstream, coord.next_intent = wh, "inventory.check"
    wh.downstream, wh.next_intent = courier, "shipping.schedule"
    msg = Message("customer", "order.placed", "ORD-77", {"priority": "high"})
    print("Multi-hop chain (coordinator -> warehouse -> courier):")
    for line in coord.run_chain(msg, log=log):
        print("  ", line)
    print("\nShared delegation log:")
    print(log.table())

    print("\nCircular delegation (courier -> coordinator closes the loop):")
    log2 = DelegationLog()
    courier.downstream, courier.next_intent = coord, "order.placed"
    try:
        coord.run_chain(msg, log=log2)
    except CircularDelegationError as exc:
        print("  blocked ->", exc)
    print(log2.table())
    courier.downstream = None
    print("\nTTL safeguard (ttl=1 on a 3-agent chain):")
    log3 = DelegationLog()
    try:
        coord.run_chain(msg, log=log3, ttl=1)
    except TTLExceededError as exc:
        print("  blocked ->", exc)

    print("\nConditional delegation (support handles refunds, delegates shipping):")
    support, shipping = SupportAgent("support"), ShippingAgent("shipping")
    log4 = DelegationLog()
    print("  ", support.handle_or_delegate(Message("c", "refund.request", "ORD-5"), [shipping], log=log4))
    print("  ", support.handle_or_delegate(
        Message("c", "shipping.schedule", "ORD-5", {"order_id": "ORD-5", "shipping_country": "US"}),
        [shipping], log=log4))
    print(log4.table())

    print("\nSide by side - same message via routing vs delegation:")
    system = build_system()
    shipping_msg = make_message("customer", "shipping.schedule", "ORD-9", order_id="ORD-9", shipping_country="US")
    routed = system.router.dispatch(shipping_msg)
    print(f"  ROUTING   : sender unaware of recipient; router chose {routed.names} by capability")
    log5 = DelegationLog()
    support.delegate(shipping, Message("support", "shipping.schedule", "ORD-9",
                                       {"order_id": "ORD-9", "shipping_country": "US"}), log=log5)
    print(f"  DELEGATION: 'support' explicitly handed the task to 'shipping' (logged: {log5.entries[0]['status']})")
    return {"chain_log": log.entries, "circular_log": log2.entries}


def task5() -> dict:
    banner("TASK 5 - Conversation context")
    a = Message("x", "t", "c")
    b = Message("x", "t", "c")
    a.context["k"] = 1
    print("None -> {} inside __init__: contexts independent ->", a.context, b.context, "| same object:", a.context is b.context)

    class BadMessage:
        def __init__(self, context={}):          # noqa: B006  (deliberate bug for the demo)
            self.context = context
    x, y = BadMessage(), BadMessage()
    x.context["leak"] = True
    print("context={} default (BUG): y.context ->", y.context, "| same object:", x.context is y.context)

    ship = ShippingAgent("shipping")
    base = {"order_id": "O-1", "shipping_country": "US", "shipping_speed": "express"}
    print("\nContext-aware behaviour (shipping reads budget):")
    for budget in (50.0, 10.0):
        print(f"  budget=${budget:>5}: {ship.receive(Message('c', 'shipping.schedule', 'O-1', {**base, 'shipping_budget': budget}))}")

    print("\n3-agent context flow with dict unpacking {**old, **new}:")
    ctx0 = {"order_id": "O-1", "customer_id": "C-1", "items": [{"sku": "SKU-MOUSE", "qty": 1, "unit_price": 25.0}]}
    m0 = make_message("customer", "order.placed", "O-1", receiver="intake", **ctx0)
    intake, inventory, fraud = IntakeAgent("intake"), InventoryAgent("inventory"), FraudAgent("fraud")
    m1 = intake.process(m0)
    m1.receiver = "inventory"
    m2 = inventory.process(m1)
    m2.receiver = "fraud"
    m3 = fraud.process(m2)
    growth = []
    for label, m in (("customer", m0), ("after intake", m1), ("after inventory", m2), ("after fraud", m3)):
        growth.append((label, len(m.context)))
        print(f"  {label:<16} {len(m.context):>2} keys: {sorted(m.context)}")

    print("\nMessage-level context vs agent-level state:")
    print("  msg.context (travels with the message, per order):", {k: m3.context[k] for k in ('order_id', 'risk_score')})
    print("  agent.history (stays inside the agent, across orders):", len(inventory.history), "processed task(s)")

    print("\nContext validation (REQUIRED_CONTEXT):")
    pay = PaymentAgent("payment")
    bad = make_message("fraud", "payment.charge", "O-1", receiver="payment", total=10.0)
    try:
        pay.process(bad)
    except Exception as exc:                                     # MissingContextError
        print("  refused ->", exc)
    return {"growth": growth}


def task6() -> dict:
    banner("TASK 6 - A2A protocol envelope")
    msg = make_message("customer", "order.placed", "ORD-1", receiver="intake", order_id="ORD-1",
                       customer_id="C-1", items=[{"sku": "SKU-MOUSE", "qty": 1, "unit_price": 25.0}])
    print(msg.to_json(indent=2))
    back = A2AMessage.from_json(msg.to_json())
    print("\nLossless round trip (dict equal):", back.to_dict() == msg.to_dict())

    print("\nReceiver verification:")
    intake = IntakeAgent("intake")
    wrong = make_message("customer", "order.placed", "ORD-1", receiver="fraud", **msg.context)
    try:
        intake.process(wrong)
    except MisroutedMessageError as exc:
        print("  rejected ->", exc)

    print("\nDouble-check dispatch in the Router:")
    router = build_system().router
    for label, m in (("unknown receiver", make_message("c", "order.placed", "x", receiver="ghost")),
                     ("wrong capability", make_message("c", "order.placed", "x", receiver="fraud")),
                     ("valid receiver", make_message("c", "order.placed", "x", receiver="intake"))):
        r = router.dispatch(m)
        print(f"  {label:<17} ok={r.ok} {r.diagnostics[:70]}")

    print("\nSerialise -> store -> replay (3-message workflow):")
    store = [make_message("customer", "order.placed", "ORD-2", order_id="ORD-2", customer_id="C-2",
                          items=[{"sku": "SKU-HDMI", "qty": 1, "unit_price": 12.0}], payment_method="card",
                          shipping_country="US", billing_country="US"),
             make_message("intake", "inventory.check", "ORD-2"),
             make_message("inventory", "risk.assess", "ORD-2")]
    path = os.path.join(OUT, "replay_store.json")
    with open(path, "w") as fh:
        json.dump([json.loads(m.to_json()) for m in store], fh, indent=2)
    with open(path) as fh:
        replayed = [A2AMessage.from_json(json.dumps(d)) for d in json.load(fh)]
    identical = all(a.to_dict() == b.to_dict() for a, b in zip(store, replayed))   # before dispatch stamps receivers
    print("  stored copy identical to originals:", identical)
    system = build_system()
    for m in replayed:
        r = system.router.dispatch(m)
        print(f"  replay {m.intent:<16} -> {r.names} (receiver stamped: {m.receiver!r})")
    return {"roundtrip": back.to_dict() == msg.to_dict() and identical}


def task7() -> dict:
    banner("TASK 7 - Full system integration & orchestration")
    results = []
    for name, msg in scenario_messages().items():
        system = build_system()
        res = system.orchestrator.run(msg, name)
        results.append(res)
        print(viz.ascii_trace(res))
        final = res.events[-1]
        print(f"     -> {final.get('result') or final.get('error')}\n")
    print("Scenario comparison")
    print(f"{'scenario':<20} {'status':<10} {'hops':>4} {'business status':<18} {'ctx keys':>8}")
    for r in results:
        print(f"{r.scenario:<20} {r.status:<10} {r.hops:>4} {str(r.final_context.get('status')):<18} {len(r.final_context):>8}")
    print("\nmax_hops safety: re-running happy_path with max_hops=3")
    short = build_system(max_hops=3).orchestrator.run(scenario_messages()["happy_path"], "happy_path_max3")
    print("  status =", short.status, "|", short.error)
    results.append(short)
    export_trace(results, os.path.join(OUT, "trace_log.json"), domain="e-commerce order processing")
    print("\ntrace_log.json written with", len(results), "workflows")
    return {"results": results}


def bonus(results, dist) -> None:
    banner("BONUS - strategies, visual trace, LLM adapter")
    print("round_robin / least_loaded implemented in Router (see load distribution in Task 3).")
    viz.plot_trace_diagram(results[0], os.path.join(CHARTS, "trace_happy_path.png"))
    viz.plot_trace_diagram(results[2], os.path.join(CHARTS, "trace_fraud_hold.png"))
    viz.plot_context_growth(results[:6], os.path.join(CHARTS, "context_growth.png"))
    viz.plot_scenario_outcomes(results[:6], os.path.join(CHARTS, "scenario_outcomes.png"))
    viz.plot_strategy_distribution(dist, os.path.join(CHARTS, "strategy_distribution.png"))
    viz.plot_architecture(os.path.join(CHARTS, "architecture.png"))
    print("charts written to outputs/charts")
    from a2a.llm import LLMNotificationAgent
    stub = lambda prompt: "Great news! Your order is on its way - thanks for shopping with us."   # offline stub
    llm_agent = LLMNotificationAgent("notifier_llm", llm=stub)
    msg = Message("shipping", "notify.customer", "ORD-1", {"order_id": "ORD-1", "status": "shipped", "carrier": "FastShip", "eta_days": 5})
    print("LLM-backed agent (stub callable):", llm_agent.receive(msg))
    broken = LLMNotificationAgent("notifier_llm2", llm=lambda p: 1 / 0)
    print("LLM failure falls back to template:", broken.receive(msg))


def main() -> None:
    os.makedirs(CHARTS, exist_ok=True)
    buf = io.StringIO()
    with redirect_stdout(buf):
        task1(); task2()
        t3 = task3()
        t4 = task4()
        t5 = task5()
        t6 = task6()
        t7 = task7()
        bonus(t7["results"], t3["distribution"])
    text = buf.getvalue()
    with open(os.path.join(OUT, "sample_outputs.txt"), "w", encoding="utf-8") as fh:
        fh.write(text)
    res = t7["results"]
    metrics = {
        "scenarios": [{"scenario": r.scenario, "status": r.status, "hops": r.hops,
                       "business_status": r.final_context.get("status"),
                       "context_keys": len(r.final_context), "duration_ms": r.duration_ms,
                       "path": r.path, "error": r.error,
                       "context_growth": [e["context_size"] for e in r.events if e["agent"]]} for r in res],
        "distribution": t3["distribution"], "overlaps": t3["overlaps"],
        "roundtrip_lossless": t6["roundtrip"],
        "framework": {"agents": 8, "intents": 8, "strategies": 5, "tasks": 7},
    }
    with open(os.path.join(OUT, "metrics.json"), "w", encoding="utf-8") as fh:
        json.dump(metrics, fh, indent=2)
    print(text)


if __name__ == "__main__":
    main()
