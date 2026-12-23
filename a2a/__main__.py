"""Command line interface:  python -m a2a list | run <scenario> | inventory | demo"""
from __future__ import annotations

import argparse
import json
import sys

from . import build_system, export_trace
from .ecommerce import scenario_messages
from .messages import A2AMessage
from .router import Router


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m a2a", description="A2A multi-agent framework CLI")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="list built-in scenarios")
    sub.add_parser("inventory", help="show the capability inventory")
    run = sub.add_parser("run", help="run a built-in scenario or a message from a JSON file")
    run.add_argument("scenario", help="scenario name, or path to an A2A envelope JSON file")
    run.add_argument("--strategy", choices=Router.STRATEGIES, default="priority")
    run.add_argument("--max-hops", type=int, default=10)
    run.add_argument("--trace", help="write the trace log to this JSON file")
    args = p.parse_args(argv)

    scenarios = scenario_messages()
    if args.cmd == "list":
        for name in scenarios:
            print(name)
        return 0
    if args.cmd == "inventory":
        print(build_system().router.show_inventory())
        return 0

    if args.scenario in scenarios:
        msg, name = scenarios[args.scenario], args.scenario
    else:
        try:
            with open(args.scenario, encoding="utf-8") as fh:
                msg, name = A2AMessage.from_json(fh.read()), "custom"
        except (OSError, ValueError) as exc:
            print(f"error: not a scenario and not a valid envelope file: {exc}", file=sys.stderr)
            return 2
    system = build_system(strategy=args.strategy, max_hops=args.max_hops)
    res = system.orchestrator.run(msg, name)
    print(f"{res.workflow_id} scenario={name} status={res.status} hops={res.hops}")
    for e in res.events:
        print(f"  [{e['hop']}] {e['agent'] or e['event']:<12} {e.get('result') or e.get('error')}")
    if args.trace:
        export_trace([res], args.trace)
        print("trace written to", args.trace)
    return 0 if res.status == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
