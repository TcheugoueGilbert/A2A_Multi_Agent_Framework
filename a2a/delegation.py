"""Delegation primitives (Task 4): shared log + safeguards against loops."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List

DEFAULT_TTL = 5


class DelegationError(RuntimeError):
    """Base class for delegation failures."""


class CircularDelegationError(DelegationError):
    """The target is already in the delegation trail (A -> B -> A)."""


class TTLExceededError(DelegationError):
    """The chain is deeper than the allowed time-to-live."""


class DelegationLog:
    """Shared, append-only log; every handoff is a structured dictionary."""

    def __init__(self) -> None:
        self.entries: List[Dict[str, Any]] = []

    def record(self, **fields: Any) -> Dict[str, Any]:
        entry = {"step": len(self.entries) + 1,
                 "ts": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
                 **fields}
        self.entries.append(entry)
        return entry

    def __len__(self) -> int:
        return len(self.entries)

    def table(self) -> str:
        rows = [f"{'#':>2} {'from':<12} {'to':<12} {'intent':<18} {'status':<18} content"]
        for e in self.entries:
            rows.append(f"{e['step']:>2} {e['from']:<12} {e['to']:<12} "
                        f"{e['intent']:<18} {e['status']:<18} {e['content']}")
        return "\n".join(rows)
