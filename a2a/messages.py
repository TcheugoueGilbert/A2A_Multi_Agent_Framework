"""Structured messages (Tasks 2, 5 and 6).

Design rule: *intent* says **what to do** (used for routing); *content* says
**what to do it on** (the payload). Keeping them apart lets the router decide
without parsing free text and lets the payload evolve freely.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional

#: Intents known to the e-commerce reference domain.
KNOWN_INTENTS = frozenset({
    "order.placed", "inventory.check", "risk.assess", "payment.charge",
    "shipping.schedule", "notify.customer", "refund.request", "order.status",
})


class InvalidIntentError(ValueError):
    """Raised when a ValidatedMessage is built with an unknown intent."""


class Message:
    """Base message: sender, intent, content and an optional context dict."""

    def __init__(self, sender: str, intent: str, content: Any,
                 context: Optional[Dict[str, Any]] = None) -> None:
        self.sender = sender
        self.intent = intent
        self.content = content
        # ``None`` -> ``{}`` *inside* __init__: a default of ``context={}``
        # would be evaluated once, at function-definition time, and every
        # message would then share one dict (the mutable-default pitfall).
        self.context: Dict[str, Any] = context if context is not None else {}

    def __repr__(self) -> str:
        keys = ",".join(self.context) or "-"
        return (f"{type(self).__name__}(from={self.sender!r}, "
                f"intent={self.intent!r}, content={self.content!r}, ctx=[{keys}])")

    def with_context(self, **new: Any) -> Dict[str, Any]:
        """Return a *new* merged context ``{**old, **new}`` (old is untouched)."""
        return {**self.context, **new}


class ValidatedMessage(Message):
    """Message that only accepts intents from ``VALID_INTENTS``."""

    VALID_INTENTS = KNOWN_INTENTS

    def __init__(self, sender, intent, content, context=None) -> None:
        if intent not in self.VALID_INTENTS:
            raise InvalidIntentError(
                f"unknown intent {intent!r}; valid: {sorted(self.VALID_INTENTS)}")
        super().__init__(sender, intent, content, context)


class TimestampedMessage(Message):
    """Message that stamps its creation time (UTC, ISO-8601) automatically."""

    def __init__(self, sender, intent, content, context=None) -> None:
        super().__init__(sender, intent, content, context)
        self.created_at = datetime.now(timezone.utc).isoformat(timespec="milliseconds")

    def __repr__(self) -> str:
        return f"{super().__repr__()[:-1]}, at={self.created_at})"


class A2AMessage(Message):
    """The standard 5-field A2A envelope: sender, receiver, intent, content, context.

    ``receiver`` may be ``None`` for an *unaddressed* message; the Router then
    resolves it from the capability index and stamps the winner on the message.
    """

    FIELDS = ("sender", "receiver", "intent", "content", "context")

    def __init__(self, sender: str, receiver: Optional[str], intent: str,
                 content: Any, context: Optional[Dict[str, Any]] = None) -> None:
        super().__init__(sender, intent, content, context)
        self.receiver = receiver

    def to_dict(self) -> Dict[str, Any]:
        return {"sender": self.sender, "receiver": self.receiver,
                "intent": self.intent, "content": self.content,
                "context": self.context}

    def to_json(self, indent: Optional[int] = None) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)

    @classmethod
    def from_json(cls, raw: str) -> "A2AMessage":
        data = json.loads(raw)
        missing = [f for f in cls.FIELDS if f not in data]
        if missing:
            raise ValueError(f"A2A envelope is missing fields: {missing}")
        return cls(data["sender"], data["receiver"], data["intent"],
                   data["content"], data["context"])

    def __repr__(self) -> str:
        return (f"A2AMessage({self.sender!r} -> {self.receiver!r} "
                f"[{self.intent}] {self.content!r}, ctx={sorted(self.context)})")

    def __eq__(self, other: object) -> bool:
        return isinstance(other, A2AMessage) and self.to_dict() == other.to_dict()

    __hash__ = None  # mutable object: not hashable


def make_message(sender: str, intent: str, content: Any = "",
                 receiver: Optional[str] = None, **context: Any) -> A2AMessage:
    """Message factory: one place that guarantees a consistent envelope."""
    return A2AMessage(sender, receiver, intent, content, dict(context))
