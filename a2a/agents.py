"""Agent base class and generic agents (Tasks 1, 2, 4 and 5)."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from .delegation import (DEFAULT_TTL, CircularDelegationError, DelegationError,
                         DelegationLog, TTLExceededError)
from .messages import A2AMessage, Message


class AgentError(RuntimeError):
    """Base class for agent-level failures."""


class MissingContextError(AgentError):
    """A required context key is absent: the agent refuses to process."""

    def __init__(self, agent: str, missing: Sequence[str]) -> None:
        self.agent, self.missing = agent, list(missing)
        super().__init__(f"{agent} refuses to process: missing context keys {self.missing}")


class MisroutedMessageError(AgentError):
    """msg.receiver does not match the agent that received the message."""


@dataclass
class StepOutcome:
    """What one agent hands back after doing its job.

    ``next_intent=None`` marks a *terminal* step: the orchestrator stops.
    """

    content: str
    next_intent: Optional[str] = None
    context_updates: Dict[str, Any] = field(default_factory=dict)
    next_content: Any = None

    def __str__(self) -> str:
        return self.content


def _brief(value: Any, limit: int = 60) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 3] + "..."


class Agent:
    """Base agent: identity (name), declared capabilities, behaviour (handle)."""

    #: Immutable tuples (not lists) so a subclass can never mutate shared state.
    REQUIRED_CONTEXT: tuple = ()
    DEFAULT_CAPABILITIES: tuple = ()
    ROLE = "generic agent"

    def __init__(self, name: str, capabilities: Optional[Sequence[str]] = None,
                 priority: int = 0) -> None:
        self.name = name
        # A *fresh* list per instance (see BuggyAgent below for the pitfall).
        self.capabilities: List[str] = list(
            capabilities if capabilities is not None else self.DEFAULT_CAPABILITIES)
        self.priority = priority
        self.history: List[Dict[str, Any]] = []   # agent-level state
        self.processed_count = 0
        self.last_outcome: Optional[StepOutcome] = None

    # -- identity & capabilities -------------------------------------------
    def can_handle(self, intent: str) -> bool:
        return intent in self.capabilities

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.name!r} caps={self.capabilities}>"

    # -- behaviour: subclasses override handle() ------------------------------
    def handle(self, msg: Message) -> StepOutcome:
        raise NotImplementedError(f"{type(self).__name__} must override handle()")

    def receive(self, msg: Message) -> str:
        """Simple entry point (no envelope checks): handle, remember, return text."""
        outcome = self.handle(msg)
        self._remember(msg, outcome)
        return outcome.content

    # -- pipeline entry point (used by the Orchestrator) ---------------------
    def process(self, msg: A2AMessage) -> Optional[A2AMessage]:
        """Verify receiver, validate context, handle, and build the next message.

        Returns the *next* A2AMessage, or ``None`` if this agent is terminal.
        """
        self._verify_receiver(msg)
        self._validate_context(msg)
        outcome = self.handle(msg)
        self._remember(msg, outcome)
        if outcome.next_intent is None:
            return None
        merged = {**msg.context, **outcome.context_updates}        # context grows
        content = msg.content if outcome.next_content is None else outcome.next_content
        return A2AMessage(self.name, None, outcome.next_intent, content, merged)

    def _verify_receiver(self, msg: A2AMessage) -> None:
        receiver = getattr(msg, "receiver", None)
        if receiver != self.name:
            raise MisroutedMessageError(
                f"{self.name} received a message addressed to {receiver!r}")

    def _validate_context(self, msg: Message) -> None:
        missing = [k for k in self.REQUIRED_CONTEXT if k not in msg.context]
        if missing:
            raise MissingContextError(self.name, missing)

    def _remember(self, msg: Message, outcome: StepOutcome) -> None:
        self.processed_count += 1
        self.last_outcome = outcome
        self.history.append({"ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                             "from": msg.sender, "intent": msg.intent,
                             "summary": _brief(outcome.content)})

    # -- delegation (Task 4) ---------------------------------------------------
    def delegate(self, other: "Agent", msg: Message, *, log: DelegationLog,
                 trail: Optional[Sequence[str]] = None, ttl: int = DEFAULT_TTL) -> List[str]:
        """Actively hand ``msg`` to ``other``; guard against loops and depth."""
        trail = list(trail) if trail else [self.name]
        base = {"from": self.name, "to": other.name, "intent": msg.intent,
                "content": _brief(msg.content), "depth": len(trail), "ttl_left": ttl}
        if other.name in trail:
            log.record(status="blocked_circular", trail=trail + [other.name], **base)
            raise CircularDelegationError(
                "circular delegation: " + " -> ".join(trail + [other.name]))
        if ttl <= 0:
            log.record(status="blocked_ttl", trail=list(trail), **base)
            raise TTLExceededError(f"TTL exhausted after {len(trail)} hops: {trail}")
        log.record(status="delivered", trail=list(trail), **base)
        return other.receive_delegated(msg, log=log, trail=trail + [other.name], ttl=ttl - 1)

    def receive_delegated(self, msg: Message, *, log: DelegationLog,
                          trail: Sequence[str], ttl: int) -> List[str]:
        """What happens when someone delegates to me (default: just handle it)."""
        return [self.receive(msg)]

    def handle_or_delegate(self, msg: Message, candidates: Sequence["Agent"], *,
                           log: DelegationLog) -> List[str]:
        """Conditional delegation: do it myself if capable, otherwise hand off."""
        if self.can_handle(msg.intent):
            log.record(status="handled_locally", trail=[self.name], depth=1, ttl_left=DEFAULT_TTL,
                       content=_brief(msg.content), intent=msg.intent, **{"from": self.name, "to": self.name})
            return [self.receive(msg)]
        for candidate in candidates:
            if candidate is not self and candidate.can_handle(msg.intent):
                return self.delegate(candidate, msg, log=log)
        raise DelegationError(f"{self.name}: nobody can handle {msg.intent!r}")


class RelayAgent(Agent):
    """Agent that does its part and then delegates to a downstream agent."""

    def __init__(self, name: str, capabilities: Sequence[str], role: str,
                 downstream: Optional[Agent] = None, next_intent: Optional[str] = None,
                 priority: int = 0) -> None:
        super().__init__(name, capabilities, priority)
        self.role = role
        self.downstream = downstream
        self.next_intent = next_intent

    def handle(self, msg: Message) -> StepOutcome:
        return StepOutcome(f"{self.name} ({self.role}) processed {_brief(msg.content, 40)!r}")

    def run_chain(self, msg: Message, *, log: DelegationLog, ttl: int = DEFAULT_TTL) -> List[str]:
        """Start a delegation chain with this agent as the origin."""
        return self.receive_delegated(msg, log=log, trail=[self.name], ttl=ttl)

    def receive_delegated(self, msg, *, log, trail, ttl) -> List[str]:
        results = [self.receive(msg)]
        if self.downstream is None:
            return results
        nxt = Message(self.name, self.next_intent or msg.intent, msg.content,
                      {**msg.context, f"{self.name}_done": True})      # context grows
        return results + self.delegate(self.downstream, nxt, log=log, trail=trail, ttl=ttl)


class InboxAgent(Agent):
    """Stores every message it receives and can print an audit trail (Task 2)."""

    ROLE = "audit inbox"

    def __init__(self, name: str = "inbox") -> None:
        super().__init__(name, capabilities=["*"])
        self.messages: List[Message] = []

    def can_handle(self, intent: str) -> bool:      # accepts everything
        return True

    def handle(self, msg: Message) -> StepOutcome:
        self.messages.append(msg)
        return StepOutcome(f"stored message #{len(self.messages)} [{msg.intent}]")

    def audit_trail(self) -> str:
        lines = [f"{'#':>2} {'sender':<12} {'intent':<18} content"]
        for i, m in enumerate(self.messages, 1):
            lines.append(f"{i:>2} {m.sender:<12} {m.intent:<18} {_brief(m.content, 50)}")
        return "\n".join(lines)


# --------------------------------------------------------------------------
# Pitfall demonstration (Task 1): the mutable class attribute.
# --------------------------------------------------------------------------
class BuggyAgent:
    """BUG: ``history`` is a class attribute, so every instance shares one list."""

    history: list = []

    def __init__(self, name: str) -> None:
        self.name = name

    def receive(self, text: str) -> None:
        self.history.append(f"{self.name}:{text}")


class FixedAgent:
    """FIX: create the list per instance inside __init__."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.history: list = []

    def receive(self, text: str) -> None:
        self.history.append(f"{self.name}:{text}")
