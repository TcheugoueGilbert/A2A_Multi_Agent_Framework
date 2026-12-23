"""A2A Framework - a from-scratch multi-agent collaboration framework.

Standard library only for the core (json, datetime, typing, dataclasses,
difflib, uuid). matplotlib is an optional extra used only by ``a2a.viz``.
"""
from .messages import (A2AMessage, InvalidIntentError, Message,
                       TimestampedMessage, ValidatedMessage, make_message)
from .delegation import (CircularDelegationError, DelegationError,
                         DelegationLog, TTLExceededError)
from .agents import (Agent, AgentError, InboxAgent, MisroutedMessageError,
                     MissingContextError, RelayAgent, StepOutcome)
from .router import Router, RoutingResult
from .orchestrator import Orchestrator, WorkflowResult, export_trace
from .ecommerce import build_system

__version__ = "1.0.0"
__all__ = [n for n in dir() if not n.startswith("_")]
