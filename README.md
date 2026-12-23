# A2A Framework: Multi-Agent Collaboration from Scratch

[![Python](https://img.shields.io/badge/python-3.9%2B-blue)](#requirements)
[![Dependencies](https://img.shields.io/badge/runtime%20dependencies-0-brightgreen)](#requirements)
[![Tests](https://img.shields.io/badge/tests-39%20passing-brightgreen)](#testing)

A small, readable, **standard-library-only** framework in which software agents with distinct roles talk through
structured messages, are discovered by **capability-based routing**, hand work to each other through **delegation
chains**, carry **conversation context**, speak a **5-field A2A protocol envelope**, and are driven end to end by an
**orchestrator** that writes a full **trace log**.

The reference domain is **e-commerce order processing**: intake → inventory → fraud screening → payment → shipping →
customer notification, with six input scenarios (success, out of stock, fraud hold, declined payment, express
downgrade, missing data).

> No LangChain, AutoGen, CrewAI or any other agent library is used. The core imports only `json`, `datetime`,
> `typing`, `dataclasses`, `difflib` and `uuid`. `matplotlib` is an optional extra used for charts only.

---

## Table of contents
1. [Why this project](#why-this-project)
2. [Architecture](#architecture)
3. [Quick start](#quick-start)
4. [Usage](#usage)
5. [Results](#results)
6. [Project structure](#project-structure)
7. [Task coverage](#task-coverage)
8. [Testing](#testing)
9. [Deployment](#deployment)
10. [Extending the framework](#extending-the-framework)
11. [Limitations and production notes](#limitations-and-production-notes)
12. [Documentation](#documentation)

## Why this project
Multi-agent systems fail in boring ways: a message is misrouted, two agents claim the same job, a delegation loops
forever, or one agent silently lacks the data it needs. This framework makes each of those failure modes explicit,
testable and visible in a trace.

| Concept | Where it lives | Failure it prevents |
|---|---|---|
| Intent separate from content | `a2a/messages.py` | routing by parsing free text |
| Capability index + 5 strategies | `a2a/router.py` | hard-coded recipients, silent overlap |
| Delegation log, trail, TTL | `a2a/delegation.py` | infinite A→B→A loops |
| `REQUIRED_CONTEXT` validation | `a2a/agents.py` | agents running on missing data |
| Receiver verification + double-check dispatch | `agents.py`, `router.py` | misdelivered messages |
| `max_hops` + JSON trace | `a2a/orchestrator.py` | runaway pipelines, no audit trail |

## Architecture

```mermaid
flowchart LR
    C[Customer<br/>A2AMessage] --> O[Orchestrator<br/>max_hops + trace]
    O -->|dispatch| R[Router<br/>capability index]
    R -->|stamps receiver| A1[intake]
    R --> A2[inventory]
    R --> A3[fraud]
    R --> A4[payment]
    R --> A5[shipping]
    R --> A6[notifier]
    A1 & A2 & A3 & A4 & A5 -->|next A2AMessage| O
    A6 -->|None = terminal| O
    O --> I[Inbox<br/>audit trail]
    O --> T[(trace_log.json)]
```

![Architecture](outputs/charts/architecture.png)

**One hop** = the orchestrator hands the envelope to the router → the router picks an agent by declared capability
and stamps `receiver` → the agent verifies the receiver, validates required context, runs `handle()` and returns the
*next* message with the context grown by `{**old, **new}` → repeat until a terminal agent returns `None`, the router
cannot route, an agent refuses, or `max_hops` is reached.

## Quick start

### Requirements
* Python 3.9+ (tested on 3.12). **No runtime dependencies.**
* Optional: `matplotlib` (charts), `pytest` (tests), `jupyter` (notebook).

### Install and run
```bash
git clone <your-repo-url> a2a_framework && cd a2a_framework
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"                                 # or: pip install -e .  (core only)

python -m a2a list                       # built-in scenarios
python -m a2a run happy_path             # run one scenario
python -m a2a run fraud_hold --trace trace.json
python -m a2a inventory                  # capability inventory

python examples/run_all_tasks.py         # all 7 tasks, charts, trace_log.json, metrics.json
python -m pytest -q                      # 39 tests
```

## Usage

### Run a pipeline in five lines
```python
from a2a import build_system
from a2a.ecommerce import scenario_messages

system = build_system(strategy="priority", max_hops=10)
result = system.orchestrator.run(scenario_messages()["happy_path"], "happy_path")
print(result.status, result.hops, result.path)
# completed 6 ['intake', 'inventory', 'fraud', 'payment', 'shipping', 'notifier']
```

### Create your own agent
```python
from a2a import Agent, StepOutcome

class TaxAgent(Agent):
    DEFAULT_CAPABILITIES = ("tax.compute",)
    REQUIRED_CONTEXT = ("total", "shipping_country")

    def handle(self, msg):
        tax = round(msg.context["total"] * 0.2, 2)
        return StepOutcome(f"[Tax] {tax}", next_intent="payment.charge",
                           context_updates={"tax": tax})

system.router.register(TaxAgent("tax"))
```

### Send and replay messages
```python
from a2a import make_message, A2AMessage

msg = make_message("customer", "order.placed", "ORD-1", receiver=None, order_id="ORD-1",
                   customer_id="C-1", items=[{"sku": "SKU-MOUSE", "qty": 1, "unit_price": 25.0}])
raw = msg.to_json()                         # serialise
assert A2AMessage.from_json(raw) == msg     # lossless round trip
```

### Routing strategies
`first_match`, `all_match`, `priority` (default), `round_robin`, `least_loaded`:
```python
system.router.route("payment.charge", "all_match").names   # ['payment', 'payment_backup']
```

## Results
Output of `python examples/run_all_tasks.py` (full text in `outputs/sample_outputs.txt`):

| Scenario | Run status | Hops | Final business status | Why |
|---|---|---:|---|---|
| happy_path | completed | 6 | shipped | all checks pass |
| out_of_stock | completed | 3 | rejected | desk has 0 stock, pipeline short-circuits |
| fraud_hold | completed | 4 | held_for_review | risk score 90 ≥ 60 |
| payment_declined | completed | 5 | payment_declined | total exceeds card limit |
| express_low_budget | completed | 6 | shipped | express downgraded to standard (budget) |
| missing_context | **failed** | 3 | n/a | payment refuses: `payment_method` missing |
| happy_path (max_hops=3) | aborted_max_hops | 3 | n/a | safety limit reached |

Load distribution for 30 payment messages over 3 agents: `first_match` and `priority` → 30/0/0;
`round_robin` and `least_loaded` → 10/10/10.

| | |
|---|---|
| ![Outcomes](outputs/charts/scenario_outcomes.png) | ![Context](outputs/charts/context_growth.png) |
| ![Trace](outputs/charts/trace_happy_path.png) | ![Strategies](outputs/charts/strategy_distribution.png) |

An interactive HTML dashboard is in `dashboard/index.html` (open it in any browser; no server needed).

## Project structure
```
a2a_framework/
├── a2a/
│   ├── messages.py        Message, ValidatedMessage, TimestampedMessage, A2AMessage, make_message
│   ├── agents.py          Agent base, InboxAgent, RelayAgent, StepOutcome, pitfall demo classes
│   ├── router.py          Router (5 strategies, inventory, double-check dispatch)
│   ├── delegation.py      DelegationLog, circular / TTL errors
│   ├── orchestrator.py    Orchestrator, WorkflowResult, export_trace
│   ├── ecommerce.py       reference domain agents, build_system(), scenarios
│   ├── llm.py             optional LLM-backed agent (callable injection + fallback)
│   ├── viz.py             ASCII trace + matplotlib charts (optional)
│   └── __main__.py        CLI: python -m a2a ...
├── examples/              run_all_tasks.py, build_notebook.py, build_dashboard.py
├── tests/test_framework.py   39 tests
├── notebook.ipynb         executed notebook, all 7 tasks with analysis
├── outputs/               sample_outputs.txt, trace_log.json, metrics.json, charts/
├── dashboard/index.html   self-contained dashboard
├── docs/                  technical report, user guide (Word), blog post
├── Dockerfile  Makefile  pyproject.toml  requirements.txt
```

## Task coverage

| # | Task | Delivered |
|---|---|---|
| 1 | Agent design | `Agent` + 4+ specialised subclasses, polymorphism loop, stateful `history`, mutable-class-attribute bug + fix |
| 2 | Structured messages | `Message` (`repr`), 6 intents, intent dispatch, `ValidatedMessage`, `TimestampedMessage`, `InboxAgent` audit trail |
| 3 | Capability routing | `capabilities`, `can_handle`, first/all/priority (+ round-robin, least-loaded), `Router.register/route/show_registry`, unroutable diagnostics, overlap demo, capability inventory |
| 4 | Delegation | `delegate()`, 3-hop chain, shared log, circular + TTL detection, conditional delegation, routing-vs-delegation comparison |
| 5 | Context | `context=None → {}`, context-aware shipping, 3-agent growth with `{**old, **new}`, message vs agent state, `REQUIRED_CONTEXT` |
| 6 | A2A envelope | 5-field `A2AMessage`, receiver verification, double-check dispatch, `to_json/from_json`, round trip, factory, serialise→store→replay |
| 7 | Integration | `Orchestrator` with `max_hops`, context accumulation, JSON trace log, 6 scenarios compared, production discussion |
| + | Bonus | round-robin, least-loaded, matplotlib/ASCII trace diagrams, LLM adapter (stub-tested) |

## Testing
```bash
python -m pytest -q          # 39 passed
```
Tests cover polymorphism, state, the class-attribute pitfall, validation, every routing strategy, unroutable intents,
delegation loops and TTL, context validation, envelope round-trip, misrouting, all six scenarios, `max_hops`,
trace export, system isolation and the LLM fallback.

## Deployment
**Library:** `pip install .` (zero dependencies), then `from a2a import build_system`.

**CLI / container:**
```bash
docker build -t a2a-framework .
docker run --rm a2a-framework run fraud_hold
docker run --rm -v "$PWD/traces:/traces" a2a-framework run happy_path --trace /traces/trace.json
```

**CI (GitHub Actions sketch):**
```yaml
- uses: actions/setup-python@v5
  with: { python-version: "3.12" }
- run: pip install -e ".[dev]" && python -m pytest -q
```
See `docs/Technical_Report.docx` for production deployment guidance (queues, registry, observability).

## Extending the framework
1. Subclass `Agent`, set `DEFAULT_CAPABILITIES` and `REQUIRED_CONTEXT`, override `handle()`.
2. Register it: `router.register(MyAgent("name"))`. No other code changes (Open/Closed Principle).
3. Return `StepOutcome(next_intent=...)` to continue the chain or `next_intent=None` to end it.
4. Add intents to `KNOWN_INTENTS` if you use `ValidatedMessage`.
5. To use an LLM, inject a callable: `LLMNotificationAgent("n", llm=my_function)`. Failures fall back to the template.

## Limitations and production notes
* The orchestrator is **synchronous and in-process**; production needs queues, retries and dead-letter handling.
* **No compensation:** stock reserved before a fraud hold is not released (use a saga pattern).
* `all_match` is supported by the router but the orchestrator follows a single path (no fan-out/join).
* Agents are in-memory objects: there is no persistence, authentication or envelope signing.
* The LLM adapter has been exercised with a stub callable only; no external model API is called by this repository.
* Payment, fraud and shipping logic are deterministic simulations, not real integrations.

## Documentation
| File | Audience |
|---|---|
| `docs/Technical_Report.docx` | engineering team: aims, design, operation, deployment |
| `docs/User_Guide.docx` | operators and integrators |
| `notebook.ipynb` | assignment notebook with per-task analysis |

## License
MIT (add a `LICENSE` file before publishing).
