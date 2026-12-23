"""Optional LLM-backed agent (bonus).

The framework never imports an LLM SDK. You inject any ``Callable[[str], str]``
(e.g. a thin wrapper around the OpenAI or Anthropic SDK). If the callable is
missing or raises, the agent falls back to the deterministic template, so the
pipeline never breaks because a model call failed.
"""
from __future__ import annotations

from typing import Callable, Optional

from .agents import StepOutcome
from .ecommerce import NotificationAgent
from .messages import Message


class LLMNotificationAgent(NotificationAgent):
    """NotificationAgent that asks an LLM to word the customer message."""

    ROLE = "LLM-backed notification"

    def __init__(self, name: str = "notifier_llm", llm: Optional[Callable[[str], str]] = None, **kw) -> None:
        super().__init__(name, **kw)
        self.llm = llm
        self.llm_failures = 0

    def handle(self, msg: Message) -> StepOutcome:
        base = super().handle(msg)                        # deterministic fallback text
        if self.llm is None:
            return base
        ctx = msg.context
        prompt = ("Write one friendly sentence for a customer. Facts only: "
                  f"order={ctx.get('order_id')}, status={ctx.get('status')}, "
                  f"carrier={ctx.get('carrier', 'n/a')}, eta_days={ctx.get('eta_days', 'n/a')}.")
        try:
            text = self.llm(prompt).strip()
        except Exception:                                 # model/network failure must not break the chain
            self.llm_failures += 1
            return base
        self.outbox[-1] = text
        return StepOutcome(f"[Notify/LLM] {text}", None, base.context_updates)
