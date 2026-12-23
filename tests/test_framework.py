"""Tests for every task of the framework (run: python -m pytest -q)."""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from a2a import (A2AMessage, CircularDelegationError, DelegationLog, InboxAgent,  # noqa: E402
                 InvalidIntentError, Message, MisroutedMessageError, MissingContextError,
                 Orchestrator, RelayAgent, Router, TTLExceededError, TimestampedMessage,
                 ValidatedMessage, build_system, export_trace, make_message)
from a2a.agents import BuggyAgent, FixedAgent  # noqa: E402
from a2a.ecommerce import (BackupPaymentAgent, FraudAgent, InventoryAgent,  # noqa: E402
                           PaymentAgent, ShippingAgent, SupportAgent, scenario_messages)
from a2a.llm import LLMNotificationAgent  # noqa: E402


# ---- Task 1 ---------------------------------------------------------------
def test_polymorphism_gives_different_outputs():
    msg = Message("c", "order.placed", "O", {"order_id": "O", "customer_id": "C", "total": 10.0,
                                             "items": [{"sku": "SKU-MOUSE", "qty": 1, "unit_price": 10.0}]})
    from a2a.ecommerce import IntakeAgent
    outs = {a.receive(msg) for a in (IntakeAgent("i"), InventoryAgent("v"), FraudAgent("f"))}
    assert len(outs) == 3


def test_stateful_agent_keeps_history():
    inv = InventoryAgent("inv")
    msg = Message("c", "inventory.check", "O", {"items": [{"sku": "SKU-MOUSE", "qty": 2, "unit_price": 1}]})
    inv.receive(msg)
    inv.receive(msg)
    assert len(inv.history) == 2 and inv.stock["SKU-MOUSE"] == 46


def test_mutable_class_attribute_bug_and_fix():
    a, b = BuggyAgent("a"), BuggyAgent("b")
    a.receive("x")
    assert b.history == ["a:x"]          # leaked across instances
    BuggyAgent.history.clear()
    fa, fb = FixedAgent("a"), FixedAgent("b")
    fa.receive("x")
    assert fb.history == []


# ---- Task 2 ---------------------------------------------------------------
def test_context_default_is_not_shared():
    a, b = Message("x", "i", "c"), Message("x", "i", "c")
    a.context["k"] = 1
    assert b.context == {}


def test_validated_message_rejects_unknown_intent():
    with pytest.raises(InvalidIntentError):
        ValidatedMessage("x", "nope", "c")
    assert ValidatedMessage("x", "order.placed", "c").intent == "order.placed"


def test_timestamped_message_has_timestamp():
    assert "T" in TimestampedMessage("x", "i", "c").created_at


def test_inbox_stores_everything_and_audits():
    inbox = InboxAgent()
    for i in range(3):
        inbox.receive(Message("s", f"intent{i}", "c"))
    assert len(inbox.messages) == 3 and "intent2" in inbox.audit_trail()


def test_intent_based_dispatch():
    s = SupportAgent("support")
    assert "refund" in s.receive(Message("c", "refund.request", "O"))
    assert "cannot handle" in s.receive(Message("c", "weird", "O"))


# ---- Task 3 ---------------------------------------------------------------
def _router():
    r = Router()
    r.register(BackupPaymentAgent("backup"))      # registered first on purpose
    r.register(PaymentAgent("main"))
    return r


def test_strategies():
    r = _router()
    assert r.route("payment.charge", "first_match").names == ["backup"]
    assert r.route("payment.charge", "priority").names == ["main"]
    assert sorted(r.route("payment.charge", "all_match").names) == ["backup", "main"]


def test_round_robin_and_least_loaded_balance():
    r = _router()
    seen = [r.route("payment.charge", "round_robin").names[0] for _ in range(4)]
    assert seen == ["backup", "main", "backup", "main"]
    a = r.route("payment.charge", "least_loaded").agents[0]
    a.processed_count += 5
    assert r.route("payment.charge", "least_loaded").agents[0] is not a


def test_unroutable_is_graceful_with_hint():
    res = _router().route("payment.charg")
    assert not res.ok and "payment.charge" in res.diagnostics


def test_inventory_and_overlaps():
    r = _router()
    assert r.capability_inventory() == {"payment.charge": ["backup", "main"]}
    assert "payment.charge" in r.overlaps()


def test_duplicate_registration_rejected():
    r = Router()
    r.register(PaymentAgent("p"))
    with pytest.raises(ValueError):
        r.register(PaymentAgent("p"))


def test_unknown_strategy_rejected():
    with pytest.raises(ValueError):
        Router(default_strategy="random")


# ---- Task 4 ---------------------------------------------------------------
def _chain():
    a = RelayAgent("a", ["x"], "first")
    b = RelayAgent("b", ["y"], "second")
    c = RelayAgent("c", ["z"], "third")
    a.downstream, a.next_intent = b, "y"
    b.downstream, b.next_intent = c, "z"
    return a, b, c


def test_multi_hop_chain_and_log():
    a, b, c = _chain()
    log = DelegationLog()
    out = a.run_chain(Message("u", "x", "payload"), log=log)
    assert len(out) == 3 and len(log) == 2
    assert log.entries[0]["from"] == "a" and log.entries[0]["to"] == "b"


def test_circular_delegation_detected():
    a, b, c = _chain()
    c.downstream, c.next_intent = a, "x"
    log = DelegationLog()
    with pytest.raises(CircularDelegationError):
        a.run_chain(Message("u", "x", "p"), log=log)
    assert log.entries[-1]["status"] == "blocked_circular"


def test_ttl_blocks_deep_chain():
    a, _, _ = _chain()
    with pytest.raises(TTLExceededError):
        a.run_chain(Message("u", "x", "p"), log=DelegationLog(), ttl=1)


def test_conditional_delegation():
    s, ship, log = SupportAgent("s"), ShippingAgent("sh"), DelegationLog()
    s.handle_or_delegate(Message("c", "refund.request", "O"), [ship], log=log)
    s.handle_or_delegate(Message("c", "shipping.schedule", "O", {"order_id": "O", "shipping_country": "US"}),
                         [ship], log=log)
    assert [e["status"] for e in log.entries] == ["handled_locally", "delivered"]


# ---- Task 5 ---------------------------------------------------------------
def test_context_changes_behaviour():
    ship = ShippingAgent("s")
    base = {"order_id": "O", "shipping_country": "US", "shipping_speed": "express"}
    rich = ship.receive(Message("c", "shipping.schedule", "O", {**base, "shipping_budget": 50}))
    poor = ship.receive(Message("c", "shipping.schedule", "O", {**base, "shipping_budget": 5}))
    assert "express" in rich and "downgraded" in poor


def test_context_validation_refuses():
    msg = make_message("f", "payment.charge", "O", receiver="payment", total=5.0)
    with pytest.raises(MissingContextError) as err:
        PaymentAgent("payment").process(msg)
    assert err.value.missing == ["payment_method"]


def test_context_grows_with_unpacking():
    system = build_system()
    res = system.orchestrator.run(scenario_messages()["happy_path"], "happy")
    sizes = [e["context_size"] for e in res.events if e["agent"]]
    assert sizes == sorted(sizes) and sizes[-1] > sizes[0]


# ---- Task 6 ---------------------------------------------------------------
def test_envelope_has_exactly_five_fields_and_round_trips():
    m = make_message("a", "order.placed", "O", receiver="intake", k=[1, 2], nested={"x": 1})
    assert sorted(m.to_dict()) == sorted(A2AMessage.FIELDS)
    assert A2AMessage.from_json(m.to_json()).to_dict() == m.to_dict()


def test_from_json_rejects_incomplete_envelope():
    with pytest.raises(ValueError):
        A2AMessage.from_json(json.dumps({"sender": "a"}))


def test_receiver_verification():
    m = make_message("c", "order.placed", "O", receiver="fraud", order_id="O", customer_id="C", items=[])
    from a2a.ecommerce import IntakeAgent
    with pytest.raises(MisroutedMessageError):
        IntakeAgent("intake").process(m)


def test_router_double_check():
    r = build_system().router
    assert not r.dispatch(make_message("c", "order.placed", "x", receiver="ghost")).ok
    assert not r.dispatch(make_message("c", "order.placed", "x", receiver="fraud")).ok
    ok = make_message("c", "order.placed", "x")
    assert r.dispatch(ok).ok and ok.receiver == "intake"


# ---- Task 7 ---------------------------------------------------------------
@pytest.mark.parametrize("name,status,business", [
    ("happy_path", "completed", "shipped"),
    ("out_of_stock", "completed", "rejected"),
    ("fraud_hold", "completed", "held_for_review"),
    ("payment_declined", "completed", "payment_declined"),
    ("express_low_budget", "completed", "shipped"),
    ("missing_context", "failed", "risk_cleared"),
])
def test_scenarios(name, status, business):
    res = build_system().orchestrator.run(scenario_messages()[name], name)
    assert res.status == status
    assert res.final_context["status"] == business


def test_express_downgrade_in_pipeline():
    res = build_system().orchestrator.run(scenario_messages()["express_low_budget"], "e")
    assert res.final_context["downgraded"] is True and res.final_context["eta_days"] == 5


def test_max_hops_safety():
    res = build_system(max_hops=3).orchestrator.run(scenario_messages()["happy_path"], "h")
    assert res.status == "aborted_max_hops" and res.hops == 3


def test_unroutable_in_orchestrator():
    res = build_system().orchestrator.run(make_message("c", "teleport", "x"), "bad")
    assert res.status == "unroutable" and "teleport" in res.error


def test_orchestrator_rejects_bad_max_hops():
    with pytest.raises(ValueError):
        Orchestrator(Router(), max_hops=0)


def test_trace_export(tmp_path):
    system = build_system()
    results = [system.orchestrator.run(m, n) for n, m in list(scenario_messages().items())[:2]]
    path = tmp_path / "trace.json"
    doc = export_trace(results, str(path), domain="test")
    loaded = json.loads(path.read_text())
    assert loaded["workflow_count"] == 2 and doc["workflows"][0]["events"][0]["timestamp"]


def test_audit_inbox_records_all_hops():
    system = build_system()
    res = system.orchestrator.run(scenario_messages()["happy_path"], "h")
    assert len(system.inbox.messages) == res.hops


def test_systems_are_isolated():
    s1, s2 = build_system(), build_system()
    s1.orchestrator.run(scenario_messages()["happy_path"], "h")
    assert s2.agents["inventory"].stock["SKU-LAPTOP"] == 5


# ---- Bonus ----------------------------------------------------------------
def test_llm_agent_uses_callable_and_falls_back():
    msg = Message("s", "notify.customer", "O", {"order_id": "O", "status": "shipped"})
    assert "hello" in LLMNotificationAgent("n", llm=lambda p: "hello").receive(msg)
    broken = LLMNotificationAgent("n2", llm=lambda p: 1 / 0)
    assert "[Notify]" in broken.receive(msg) and broken.llm_failures == 1
