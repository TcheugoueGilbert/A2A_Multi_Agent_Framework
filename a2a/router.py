"""Capability-based routing (Task 3, double-check dispatch of Task 6, bonus strategies)."""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .agents import Agent
from .messages import Message


@dataclass
class RoutingResult:
    """Outcome of a routing decision (never raises: failure is a value)."""

    ok: bool
    intent: str
    strategy: str
    agents: List[Agent] = field(default_factory=list)
    diagnostics: str = ""

    @property
    def names(self) -> List[str]:
        return [a.name for a in self.agents]


class Router:
    """Mediator between senders and agents.

    Senders only know *intents*; the router knows which agents declare which
    capabilities. Strategies: first_match, all_match, priority (default),
    round_robin and least_loaded.
    """

    STRATEGIES = ("first_match", "all_match", "priority", "round_robin", "least_loaded")

    def __init__(self, default_strategy: str = "priority") -> None:
        self._check_strategy(default_strategy)
        self.default_strategy = default_strategy
        self._agents: Dict[str, Agent] = {}
        self._rr: Dict[str, int] = {}
        self.log: List[Dict[str, Any]] = []

    def _check_strategy(self, strategy: str) -> None:
        if strategy not in self.STRATEGIES:
            raise ValueError(f"unknown strategy {strategy!r}; choose from {self.STRATEGIES}")

    # -- registry ---------------------------------------------------------
    def register(self, agent: Agent) -> Agent:
        if agent.name in self._agents:
            raise ValueError(f"agent name {agent.name!r} is already registered")
        self._agents[agent.name] = agent
        return agent

    def get(self, name: str) -> Optional[Agent]:
        return self._agents.get(name)

    @property
    def agents(self) -> List[Agent]:
        return list(self._agents.values())

    def capable_agents(self, intent: str) -> List[Agent]:
        return [a for a in self._agents.values() if a.can_handle(intent)]

    def capability_inventory(self) -> Dict[str, List[str]]:
        """Inverted index: intent -> [agent names] (built live, never stale)."""
        index: Dict[str, List[str]] = {}
        for agent in self._agents.values():
            for intent in agent.capabilities:
                index.setdefault(intent, []).append(agent.name)
        return dict(sorted(index.items()))

    def overlaps(self) -> Dict[str, List[str]]:
        """Intents declared by more than one agent (overlapping capabilities)."""
        return {i: n for i, n in self.capability_inventory().items() if len(n) > 1}

    def show_registry(self) -> str:
        rows = [f"{'agent':<16} {'prio':>4} {'load':>4}  capabilities"]
        for a in self._agents.values():
            rows.append(f"{a.name:<16} {a.priority:>4} {a.processed_count:>4}  {', '.join(a.capabilities)}")
        return "\n".join(rows)

    def show_inventory(self) -> str:
        rows = [f"{'intent':<20} agents"]
        for intent, names in self.capability_inventory().items():
            flag = "  <- overlap" if len(names) > 1 else ""
            rows.append(f"{intent:<20} {', '.join(names)}{flag}")
        return "\n".join(rows)

    # -- routing ------------------------------------------------------------
    def route(self, intent: str, strategy: Optional[str] = None) -> RoutingResult:
        strategy = strategy or self.default_strategy
        self._check_strategy(strategy)
        capable = self.capable_agents(intent)
        if not capable:
            known = list(self.capability_inventory())
            close = difflib.get_close_matches(intent, known, n=3, cutoff=0.5)
            hint = f" Did you mean {close}?" if close else ""
            result = RoutingResult(False, intent, strategy, [],
                                   f"no agent declares capability {intent!r}. Known intents: {known}.{hint}")
        else:
            result = RoutingResult(True, intent, strategy, self._select(capable, intent, strategy))
        self.log.append({"intent": intent, "strategy": strategy, "ok": result.ok,
                         "agents": result.names})
        return result

    def _select(self, capable: List[Agent], intent: str, strategy: str) -> List[Agent]:
        if strategy == "all_match":
            return list(capable)
        if strategy == "first_match":
            return [capable[0]]
        if strategy == "priority":
            return [sorted(capable, key=lambda a: -a.priority)[0]]   # stable: ties -> first registered
        if strategy == "round_robin":
            i = self._rr.get(intent, 0)
            self._rr[intent] = i + 1
            return [capable[i % len(capable)]]
        return [min(capable, key=lambda a: a.processed_count)]       # least_loaded

    def dispatch(self, msg: Message, strategy: Optional[str] = None) -> RoutingResult:
        """Route an envelope and *double-check*: receiver name AND capability.

        * Addressed message (receiver set): verify the receiver exists and
          really declares the intent; do not silently re-route.
        * Unaddressed message (receiver None): resolve via the strategy, stamp
          the winner on ``msg.receiver``, then verify it again.
        """
        strategy = strategy or self.default_strategy
        receiver = getattr(msg, "receiver", None)
        if receiver:
            agent = self._agents.get(receiver)
            if agent is None:
                return RoutingResult(False, msg.intent, strategy, [],
                                     f"receiver {receiver!r} is not registered; known: {list(self._agents)}")
            if not agent.can_handle(msg.intent):
                return RoutingResult(False, msg.intent, strategy, [],
                                     f"receiver {receiver!r} does not declare capability {msg.intent!r}")
            return RoutingResult(True, msg.intent, "addressed", [agent])
        result = self.route(msg.intent, strategy)
        if result.ok and strategy != "all_match":
            chosen = result.agents[0]
            msg.receiver = chosen.name                                  # stamp
            assert msg.receiver == chosen.name and chosen.can_handle(msg.intent)   # double-check
        return result
