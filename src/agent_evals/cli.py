"""agent-evals chat | gate | traffic | drift"""
from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from rich.console import Console

from . import usecase
from .agent import Agent
from .drift import run_drift
from .evaluator import AgentCoreEvaluator, ReferenceData, tools_called
from .gate import TOOL_CALL_EVALUATORS, run_gate
from .rendering import colour, fmt, short, truncate
from .telemetry import AgentTelemetry, SpanExport, TelemetryOptions
from .traffic import run_traffic

console = Console()
CHAT_EVALUATORS = [
    "Builtin.GoalSuccessRate",
    "Builtin.Correctness",
    "Builtin.Helpfulness",
    "Builtin.ToolSelectionAccuracy",
    "Builtin.ToolParameterAccuracy",
]


def chat(uc: usecase.UseCase, config_path: str | None, export: str) -> int:
    """Loop 1: talk to the agent, then score that session with built-in evaluators (no ground truth needed)."""
    cfg = uc.load_config(config_path)
    options = TelemetryOptions(uc.service_name, export=SpanExport.CLOUDWATCH if export == "cloudwatch" else SpanExport.NONE)
    bedrock = boto3.client("bedrock-runtime", config=Config(retries={"mode": "adaptive", "max_attempts": 8}))
    with AgentTelemetry(options) as telemetry:
        agent = Agent(bedrock, cfg, uc.tools, telemetry.tracer)
        console.print(f"[bold]{cfg.name}[/] v{cfg.version} · session {agent.session_id}\n/spans  /eval  /exit\n")
        while True:
            try:
                line = input("you> ").strip()
            except EOFError:
                break
            if not line:
                continue
            if line == "/exit":
                break
            if line == "/spans":
                for s in telemetry.recorder.get_session_spans(agent.session_id):
                    console.print(f"{s['name']}  trace={s['traceId'][:8]}")
                continue
            if line == "/eval":
                spans = telemetry.recorder.get_session_spans(agent.session_id)
                called = tools_called(spans)
                evaluator = AgentCoreEvaluator()
                ids = [e for e in CHAT_EVALUATORS if called or e not in TOOL_CALL_EVALUATORS]
                with ThreadPoolExecutor(max_workers=len(ids)) as pool:
                    for scores in pool.map(lambda e: evaluator.evaluate(e, spans, ReferenceData()), ids):
                        for s in scores:
                            console.print(
                                f"[{colour(s.value)}]{fmt(s.value)}[/] {short(s.evaluator_id)} ({s.target}) "
                                f"{truncate(s.explanation or s.error_message or '', 160)}"
                            )
                continue
            turn = agent.ask(line)
            if turn.tools_called:
                console.print(f"[grey50]tools → {', '.join(turn.tools_called)}[/]")
            console.print(f"[bold]agent>[/] {turn.answer}\n")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="agent-evals")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp: argparse.ArgumentParser) -> None:
        sp.add_argument("--usecase", "-u", required=True, help=f"one of: {', '.join(usecase.available())}")
        sp.add_argument("--config", help="agent config (default: usecases/<name>/agent.json)")

    c = sub.add_parser("chat", help="loop 1: chat, then /eval the session")
    common(c)
    c.add_argument("--export", choices=["none", "cloudwatch"], default="none")

    g = sub.add_parser("gate", help="loop 2: score the golden dataset, exit 1 below threshold")
    common(g)
    g.add_argument("--dataset")
    g.add_argument("--report")
    g.add_argument("--parallel", type=int, default=3)

    t = sub.add_parser("traffic", help="loop 3: send simulated production traffic to CloudWatch")
    common(t)
    t.add_argument("--sessions", type=int, default=10)
    t.add_argument("--parallel", type=int, default=2)
    t.add_argument("--service-name")
    t.add_argument("--log-group")

    d = sub.add_parser("drift", help="loop 3: compare recent online scores with a baseline, exit 2 on drift")
    d.add_argument("--results-log-group", required=True)
    d.add_argument("--service-name")
    d.add_argument("--recent-minutes", type=int, default=30)
    d.add_argument("--baseline-hours", type=int, default=24)
    d.add_argument("--max-drop", type=float, default=0.15)

    a = p.parse_args(argv)
    if a.cmd == "drift":
        return run_drift(a.results_log_group, a.service_name, a.recent_minutes, a.baseline_hours, a.max_drop)
    uc = usecase.load(a.usecase)
    if a.cmd == "chat":
        return chat(uc, a.config, a.export)
    if a.cmd == "gate":
        return run_gate(uc, a.config, a.dataset, a.report, a.parallel)
    return run_traffic(uc, a.config, a.sessions, a.parallel, a.service_name, a.log_group)


if __name__ == "__main__":
    sys.exit(main())
