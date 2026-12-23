"""Build notebook.ipynb from the task functions + written analysis, then execute it.

Usage: python examples/build_notebook.py
"""
import inspect
import os
import re
import sys
import textwrap

import nbformat
from nbformat.v4 import new_code_cell, new_markdown_cell, new_notebook

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
import run_all_tasks as demo  # noqa: E402


def body(fn) -> str:
    """Source of a task function as top-level notebook code (no def/return)."""
    src = textwrap.dedent(inspect.getsource(fn))
    lines = src.splitlines()[1:]                         # drop 'def taskN() -> dict:'
    lines = textwrap.dedent("\n".join(lines)).splitlines()
    out, skip = [], False
    for ln in lines:
        if re.match(r"\s*return\b", ln):
            continue
        out.append(ln)
    return "\n".join(out).strip()


ANALYSIS = {
    1: """### Agent hierarchy
`Agent` (identity = `name`, behaviour = `handle`, capabilities, `history`) is the single base class.
Eight subclasses specialise it: `IntakeAgent`, `InventoryAgent`, `FraudAgent`, `PaymentAgent`
(+ `BackupPaymentAgent`), `ShippingAgent`, `NotificationAgent`, `SupportAgent`, plus generic `RelayAgent`
and `InboxAgent`. Each overrides only `handle()`; the base class owns receiver checks, context validation,
history and delegation, so a new agent is ~15 lines (Open/Closed Principle, Single Responsibility).

**Pitfall.** A class-level `history = []` is created once and shared by every instance, so agent B sees agent A's
tasks. The fix is to build the list inside `__init__`. The same reasoning is why `capabilities` is copied with
`list(...)` and `REQUIRED_CONTEXT` is a tuple.""",
    2: """### Why intent and content must be separate fields
* **Routing without parsing.** The router reads one short, closed-vocabulary field; if intent were buried in free
  text, routing would need NLP or regexes and would break on rephrasing.
* **Independent evolution.** Payloads change shape (an order today, a refund tomorrow) while the intent vocabulary
  stays small and versionable.
* **Validation and audit.** `ValidatedMessage` can reject unknown intents at the boundary; the audit trail can be
  grouped and counted by intent.
* **Security.** Untrusted content can never change *what the system does*, only the data it acts on.""",
    3: """### Strategy comparison
| Strategy | Returns | Best when | Risk |
|---|---|---|---|
| first_match | first capable agent | one owner per intent, tiny systems | silently depends on registration order |
| all_match | every capable agent | broadcast, voting, redundancy | duplicated side effects (double charge) |
| priority | highest priority | primary + fallback agents | needs priorities kept in sync; starves low priority |
| round_robin (bonus) | rotates | identical stateless workers | ignores real load |
| least_loaded (bonus) | lowest `processed_count` | uneven task cost | load metric must be accurate |

The experiment above sends 30 messages to three payment agents: first_match and priority put all 30 on one agent,
round_robin and least_loaded spread them 10/10/10.

### Risks of overlapping capabilities
Non-determinism (which agent ran?), duplicated side effects with `all_match`, hidden dependence on registration order
(shown above when the backup is registered first), and inconsistent behaviour between two agents that *claim* the same
skill. Mitigate with explicit priorities, `Router.overlaps()` checks at start-up and idempotency keys.""",
    4: """### Routing vs delegation
*Routing* is a decision by a neutral third party (the router) based on declared capabilities; the sender does not
know the receiver. *Delegation* is a decision by an agent that knowingly hands work to a named peer, so the handoff
creates accountability ("who passed it to whom") and a visible trail. Routing scales discovery; delegation expresses
workflow.

### Risks of deep chains
**Latency** adds up hop by hop; **accountability** blurs (which agent owns a failure?); **debugging** needs the
shared log and trail; and cycles can loop forever. The framework therefore carries a trail (circular detection) and
a TTL (depth limit), and records blocked handoffs in the log.""",
    5: """### What belongs in context (5+ examples)
`order_id`, `customer_id`, `total`, `shipping_speed` / `shipping_budget`, `risk_score`, `transaction_id`, `locale`,
correlation / trace id.

### What does not (5+ examples)
Secrets (API keys, raw card numbers/CVV), large blobs (PDFs, images, full catalogues), agent-private state
(`history`, stock tables), unbounded transcripts, and values derivable on demand (`total` can be recomputed from
items, so keep only one source of truth).

### Message-level context vs agent-level state
`msg.context` travels with one order and is gone when the chain ends; `agent.history` stays inside the agent across
orders. The demo prints both.

### Managing context bloat in production
Whitelist keys per hop (`REQUIRED_CONTEXT` plus an allow-list), store large artefacts by reference (ids/URLs), keep
a size budget and warn above it, summarise or prune keys no later agent needs, and namespace keys per agent
(`risk.score`) to avoid collisions.

### Why `context=None` and not `context={}`
Default values are evaluated once, when the function is defined. A `{}` default would be one dict shared by every
message that omits the argument (the demo shows `same object: True`).""",
    6: """### Envelope comparison
| Aspect | HTTP | SMTP | A2A envelope |
|---|---|---|---|
| Purpose | client-server request/response | store-and-forward mail | agent-to-agent task handoff |
| Addressing | URL + Host header | `To:` / `From:` | `receiver`, `sender` |
| Semantics (verb) | method (GET/POST) | none (free text) | `intent` |
| Payload | body | body + attachments | `content` |
| Metadata | headers | headers | `context` |
| Delivery | synchronous | asynchronous queue | pluggable (in-process here) |

### Why keep `receiver` when we already have routing?
Routing answers *who should get this*; `receiver` records *who was meant to get it*. It lets an agent detect
misdelivery, lets the router double-check (name **and** capability), makes stored/replayed messages self-describing
and enables point-to-point messages that bypass capability discovery.""",
    7: """### Observations
Six scenarios share one pipeline but diverge on data: success (6 hops), out-of-stock (3), fraud hold (4), payment
declined (5), express downgraded by budget (6), and a hard failure when `payment_method` is missing (agent refuses at
hop 4). The trace log (`outputs/trace_log.json`) holds timestamps, events and workflow metadata for all runs.

### What would change in production
* **Async queues** (Kafka/RabbitMQ/SQS) instead of a synchronous loop, with retries and dead-letter queues.
* **Service registry** (Consul/etcd) with health checks instead of in-memory registration; agents become services.
* **LLM-backed agents** behind the same `handle()` contract (see `a2a/llm.py`): timeouts, fallbacks, cost limits,
  prompt-injection hygiene for `content`.
* **Sagas / compensation**: stock reserved before a fraud hold is not released today.
* **Idempotency keys, persistence, authentication/signing of envelopes, metrics and distributed tracing.**""",
}


def main() -> None:
    nb = new_notebook()
    cells = [
        new_markdown_cell(
            "# A2A Multi-Agent Collaboration Framework\n"
            "Domain: **e-commerce order processing**. Seven tasks, standard library only (matplotlib only for charts).\n\n"
            "Run all cells top to bottom. Source code lives in the `a2a/` package; each task cell below "
            "exercises it and prints its output."),
        new_code_cell("import os, sys\nsys.path.insert(0, os.path.abspath('examples'))\n"
                      "sys.path.insert(0, os.path.abspath('.'))\nfrom run_all_tasks import *\n"
                      "os.makedirs(CHARTS, exist_ok=True)"),
    ]
    titles = {1: "Agent design & specialisation", 2: "Structured messages", 3: "Capability-based routing",
              4: "Delegation between agents", 5: "Conversation context", 6: "A2A protocol envelope",
              7: "Full system integration & orchestration"}
    fns = {1: demo.task1, 2: demo.task2, 3: demo.task3, 4: demo.task4, 5: demo.task5, 6: demo.task6, 7: demo.task7}
    for n in range(1, 8):
        cells.append(new_markdown_cell(f"# Task {n}: {titles[n]}"))
        cells.append(new_code_cell(f"# Task {n}\n" + body(fns[n])))
        cells.append(new_markdown_cell(ANALYSIS[n]))
    cells.append(new_markdown_cell("# Bonus: visual trace, strategies, LLM adapter"))
    cells.append(new_code_cell(
        "bonus(results, dist)\nfrom IPython.display import Image, display\n"
        "display(Image(os.path.join(CHARTS, 'trace_happy_path.png')))\n"
        "display(Image(os.path.join(CHARTS, 'strategy_distribution.png')))"))
    nb.cells = cells
    nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
    path = os.path.join(ROOT, "notebook.ipynb")
    nbformat.write(nb, path)
    print("written", path)


if __name__ == "__main__":
    main()
