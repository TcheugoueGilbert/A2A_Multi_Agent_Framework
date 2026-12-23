"""Orchestrator (Task 7): drives a workflow hop by hop and records a trace."""
from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from .agents import (AgentError, InboxAgent, MisroutedMessageError,
                     MissingContextError)
from .messages import A2AMessage
from .router import Router


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass
class WorkflowResult:
    workflow_id: str
    scenario: str
    status: str
    hops: int
    final_context: Dict[str, Any]
    events: List[Dict[str, Any]]
    started_at: str
    finished_at: str
    duration_ms: float
    strategy: str
    max_hops: int
    error: Optional[str] = None

    @property
    def path(self) -> List[str]:
        return [e["agent"] for e in self.events if e.get("agent")]

    def to_dict(self) -> Dict[str, Any]:
        return {"workflow_id": self.workflow_id, "scenario": self.scenario,
                "status": self.status, "hops": self.hops, "strategy": self.strategy,
                "max_hops": self.max_hops, "started_at": self.started_at,
                "finished_at": self.finished_at, "duration_ms": self.duration_ms,
                "error": self.error, "final_context": self.final_context,
                "events": self.events}


class Orchestrator:
    """Accept a message, dispatch it through the Router and chain the answers.

    The loop ends when (a) a terminal agent returns ``None`` (completed),
    (b) the router cannot find an agent (unroutable), (c) an agent refuses the
    message (failed) or (d) ``max_hops`` is reached (aborted).
    """

    def __init__(self, router: Router, max_hops: int = 10, strategy: Optional[str] = None,
                 audit: Optional[InboxAgent] = None) -> None:
        if max_hops < 1:
            raise ValueError("max_hops must be >= 1")
        self.router = router
        self.max_hops = max_hops
        self.strategy = strategy or router.default_strategy
        self.audit = audit

    def run(self, initial: A2AMessage, scenario: str = "default") -> WorkflowResult:
        wf_id = "WF-" + uuid.uuid4().hex[:8].upper()
        started, t0 = _now(), time.perf_counter()
        events: List[Dict[str, Any]] = []
        msg: Optional[A2AMessage] = initial
        context: Dict[str, Any] = dict(initial.context)
        status, error, hops = "completed", None, 0

        while msg is not None:
            if hops >= self.max_hops:
                status, error = "aborted_max_hops", f"max_hops={self.max_hops} reached"
                events.append(self._event(hops + 1, "max_hops", None, msg, context, error=error))
                break
            if self.audit is not None:
                self.audit.receive(msg)
            routing = self.router.dispatch(msg, self.strategy)
            if not routing.ok:
                status, error = "unroutable", routing.diagnostics
                events.append(self._event(hops + 1, "routing_failed", None, msg, context, error=error))
                break
            agent = routing.agents[0]
            ctx_in = len(msg.context)
            try:
                nxt = agent.process(msg)
            except (MissingContextError, MisroutedMessageError, AgentError) as exc:
                status, error = "failed", str(exc)
                events.append(self._event(hops + 1, "agent_refused", agent.name, msg, context, error=error))
                break
            hops += 1
            outcome = agent.last_outcome
            if outcome is not None:
                context = {**msg.context, **outcome.context_updates}
            events.append(self._event(hops, "agent_processed", agent.name, msg, context,
                                      result=outcome.content if outcome else "",
                                      ctx_in=ctx_in, strategy=routing.strategy,
                                      terminal=nxt is None))
            msg = nxt

        duration = round((time.perf_counter() - t0) * 1000, 3)
        return WorkflowResult(wf_id, scenario, status, hops, context, events, started,
                              _now(), duration, self.strategy, self.max_hops, error)

    @staticmethod
    def _event(hop: int, kind: str, agent: Optional[str], msg: A2AMessage,
               context: Dict[str, Any], **extra: Any) -> Dict[str, Any]:
        event = {"timestamp": _now(), "hop": hop, "event": kind, "agent": agent,
                 "sender": msg.sender, "intent": msg.intent,
                 "context_keys": sorted(context), "context_size": len(context)}
        event.update(extra)
        return event


def export_trace(results: List[WorkflowResult], path: str, **metadata: Any) -> Dict[str, Any]:
    """Write all workflow traces to a JSON file and return the document."""
    doc = {"generated_at": _now(), "framework": "a2a-framework", "version": "1.0.0",
           "metadata": metadata, "workflow_count": len(results),
           "workflows": [r.to_dict() for r in results]}
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, ensure_ascii=False)
    return doc
