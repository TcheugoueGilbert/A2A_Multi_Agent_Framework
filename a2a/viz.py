"""Visual helpers (bonus): ASCII trace + optional matplotlib charts.

matplotlib is imported lazily so the core framework stays stdlib-only.
"""
from __future__ import annotations

from typing import Dict, List, Sequence

from .orchestrator import WorkflowResult

PALETTE = {"ok": "#2E7D6B", "warn": "#D98E04", "bad": "#C0392B", "blue": "#2F5D8C",
           "grey": "#8A94A0", "ink": "#1F2933"}
STATUS_COLOR = {"shipped": PALETTE["ok"], "rejected": PALETTE["bad"],
                "held_for_review": PALETTE["warn"], "payment_declined": PALETTE["bad"]}


def ascii_trace(result: WorkflowResult) -> str:
    """One-line-per-hop text diagram of a workflow."""
    lines = [f"{result.workflow_id}  scenario={result.scenario}  status={result.status}  hops={result.hops}"]
    prev = "customer"
    for e in result.events:
        who = e["agent"] or f"<{e['event']}>"
        lines.append(f"  [{e['hop']}] {prev:>10} --{e['intent']}--> {who}")
        prev = who
    return "\n".join(lines)


def _plt():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "figure.dpi": 150})
    return plt


def plot_trace_diagram(result: WorkflowResult, path: str) -> str:
    plt = _plt()
    events = [e for e in result.events if e["agent"]]
    fig, ax = plt.subplots(figsize=(10, 2.6))
    ax.axis("off")
    n = len(events)
    for i, e in enumerate(events):
        x = i * 1.6
        color = PALETTE["bad"] if e["event"] == "agent_refused" else PALETTE["blue"]
        ax.text(x, 0, e["agent"], ha="center", va="center", color="white", fontsize=9, fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.5", fc=color, ec="none"))
        ax.text(x, -0.55, f"ctx: {e['context_size']} keys", ha="center", fontsize=8, color=PALETTE["grey"])
        if i < n - 1:
            ax.annotate("", xy=(x + 1.15, 0), xytext=(x + 0.45, 0),
                        arrowprops=dict(arrowstyle="->", color=PALETTE["ink"]))
            nxt = events[i + 1]["intent"]
            ax.text(x + 0.8, 0.28, nxt, ha="center", fontsize=7, color=PALETTE["ink"])
    ax.set_xlim(-0.8, max(n - 1, 1) * 1.6 + 0.8)
    ax.set_ylim(-0.9, 0.7)
    ax.set_title(f"Message flow: {result.scenario} ({result.status})", loc="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_context_growth(results: Sequence[WorkflowResult], path: str) -> str:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8, 4))
    for r in results:
        evs = [e for e in r.events if e["agent"] and e["event"] == "agent_processed"]
        ax.plot([e["hop"] for e in evs], [e["context_size"] for e in evs], marker="o", label=r.scenario)
    ax.set_xlabel("hop")
    ax.set_ylabel("context keys")
    ax.set_title("Context accumulation across the pipeline", loc="left")
    ax.legend(fontsize=7, frameon=False)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_scenario_outcomes(results: Sequence[WorkflowResult], path: str) -> str:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(8, 4))
    names = [r.scenario for r in results]
    colors = [STATUS_COLOR.get(r.final_context.get("status"), PALETTE["grey"]) if r.status == "completed"
              else PALETTE["bad"] for r in results]
    ax.barh(names, [r.hops for r in results], color=colors)
    for i, r in enumerate(results):
        label = r.final_context.get("status", "-") if r.status == "completed" else r.status
        ax.text(r.hops + 0.08, i, label, va="center", fontsize=8)
    ax.invert_yaxis()
    ax.set_xlabel("hops")
    ax.set_xlim(0, max(r.hops for r in results) + 2.5)
    ax.set_title("Hops and final status per scenario", loc="left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_strategy_distribution(dist: Dict[str, Dict[str, int]], path: str) -> str:
    plt = _plt()
    strategies = list(dist)
    agents = sorted({a for d in dist.values() for a in d})
    fig, ax = plt.subplots(figsize=(8, 4))
    width = 0.8 / len(agents)
    cols = [PALETTE["blue"], PALETTE["ok"], PALETTE["warn"], PALETTE["grey"]]
    for j, a in enumerate(agents):
        ax.bar([i + j * width for i in range(len(strategies))], [dist[s].get(a, 0) for s in strategies],
               width, label=a, color=cols[j % len(cols)])
    ax.set_xticks([i + width * (len(agents) - 1) / 2 for i in range(len(strategies))])
    ax.set_xticklabels(strategies)
    ax.set_ylabel("messages handled (of 30)")
    ax.set_title("Load distribution by routing strategy", loc="left")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path


def plot_architecture(path: str) -> str:
    plt = _plt()
    fig, ax = plt.subplots(figsize=(10, 4.6))
    ax.axis("off")
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5)

    def box(x, y, w, h, text, color):
        ax.text(x + w / 2, y + h / 2, text, ha="center", va="center", color="white", fontsize=9,
                fontweight="bold", bbox=dict(boxstyle="round,pad=0.45", fc=color, ec="none"))

    box(0.3, 3.9, 1.6, 0.6, "Customer\n(A2AMessage)", PALETTE["grey"])
    box(3.4, 3.9, 2.4, 0.6, "Orchestrator\nmax_hops, trace", PALETTE["ink"])
    box(3.4, 2.4, 2.4, 0.6, "Router\ncapability index", PALETTE["blue"])
    box(7.3, 3.9, 2.2, 0.6, "Inbox\n(audit trail)", PALETTE["grey"])
    names = ["intake", "inventory", "fraud", "payment", "shipping", "notifier"]
    for i, n in enumerate(names):
        box(0.2 + i * 1.6, 0.5, 1.3, 0.5, n, PALETTE["ok"])
        ax.annotate("", xy=(0.85 + i * 1.6, 1.15), xytext=(4.6, 2.3),
                    arrowprops=dict(arrowstyle="->", color=PALETTE["grey"], lw=0.8))
    for a, b in (((1.9, 4.2), (3.3, 4.2)), ((4.6, 3.8), (4.6, 3.1)), ((5.9, 4.2), (7.2, 4.2))):
        ax.annotate("", xy=b, xytext=a, arrowprops=dict(arrowstyle="->", color=PALETTE["ink"], lw=1.2))
    ax.text(0.2, 2.6, "1. orchestrator sends the envelope to the router\n2. router picks an agent by capability\n"
            "3. agent returns the next message (or None)\n4. loop until terminal agent / max_hops",
            fontsize=8, va="center", color=PALETTE["ink"])
    ax.set_title("A2A framework architecture", loc="left", fontsize=11)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path
