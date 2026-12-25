"""The pull-request quality gate.

Replays a golden dataset against the agent config in the PR, captures spans in memory, scores each session with the
Evaluate API (with ground truth) and fails when an evaluator's mean drops below its threshold.
"""
from __future__ import annotations

import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import boto3
from botocore.config import Config
from rich.console import Console
from rich.table import Table

from .agent import Agent, AgentConfig
from .evaluator import AgentCoreEvaluator, EvaluationScore, ReferenceData, tools_called
from .rendering import colour, fmt, short, truncate
from .telemetry import AgentTelemetry, SpanExport, TelemetryOptions
from .usecase import UseCase, load_json

# Tool-call evaluators score each execute_tool span. With no tool calls there is nothing to score
# (skipping a tool is caught by the trajectory evaluator instead).
TOOL_CALL_EVALUATORS = {"Builtin.ToolSelectionAccuracy", "Builtin.ToolParameterAccuracy"}
# An evaluator fails the gate when more than this share of its scores errored (throttling, failed agent runs).
MAX_ERROR_SHARE = 0.2
console = Console()


@dataclass
class CaseResult:
    case_id: str
    session_id: str
    tools: list[str]
    scores: list[EvaluationScore] = field(default_factory=list)

    def mean(self, evaluator_id: str) -> float | None:
        values = [
            s.value for s in self.scores if s.evaluator_id == evaluator_id and not s.failed and s.value is not None
        ]
        return statistics.fmean(values) if values else None

    def errored(self, evaluator_id: str) -> bool:
        return any(s.evaluator_id == evaluator_id and s.failed for s in self.scores)


@dataclass(frozen=True)
class EvaluatorSummary:
    evaluator_id: str
    mean: float | None
    scored: int
    errors: int
    threshold: float

    @property
    def passed(self) -> bool:
        if self.scored == 0:  # nothing scored and nothing failed = not applicable
            return self.errors == 0
        # Too many errors means the mean covers too little of the dataset to trust.
        if self.errors > MAX_ERROR_SHARE * (self.scored + self.errors):
            return False
        return self.mean >= self.threshold


def _run_case(case: dict, dataset: dict, cfg: AgentConfig, uc: UseCase, bedrock, evaluator, telemetry) -> CaseResult:
    # A throttled run is retried in a fresh session. If it still fails, the case is an evaluation error:
    # the gate fails loudly instead of crashing the build.
    agent = None
    for attempt in range(1, 4):
        agent = Agent(bedrock, cfg, uc.tools, telemetry.tracer)
        try:
            for turn in case["turns"]:
                agent.ask(turn)
            break
        except Exception as ex:
            telemetry.recorder.forget(agent.session_id)
            if attempt == 3:
                console.print(f"  [red]✗[/] {case['id']:<28} agent run failed: {ex}")
                errs = [
                    EvaluationScore(e, None, session_id=agent.session_id, error_code="AgentRunFailed", error_message=str(ex))
                    for e in dataset["evaluators"]
                ]
                return CaseResult(case["id"], agent.session_id, [], errs)
            console.print(f"  [yellow]↻[/] {case['id']:<28} {ex} (retry {attempt})")
            time.sleep(10 * attempt)

    spans = telemetry.recorder.get_session_spans(agent.session_id)
    called = tools_called(spans)
    reference = ReferenceData(
        case.get("expectedResponse"),
        tuple(case.get("assertions", [])),
        tuple(case["expectedTools"]) if "expectedTools" in case else None,
    )
    scores: list[EvaluationScore] = []
    for evaluator_id in dataset["evaluators"]:
        if not called and evaluator_id in TOOL_CALL_EVALUATORS:
            continue
        try:
            scores.extend(evaluator.evaluate(evaluator_id, spans, reference))
        except Exception as ex:
            scores.append(
                EvaluationScore(evaluator_id, None, session_id=agent.session_id, error_code=type(ex).__name__, error_message=str(ex))
            )
    console.print(f"  [green]✓[/] {case['id']:<28} {' → '.join(called) if called else '[red]no tools[/]'}")
    return CaseResult(case["id"], agent.session_id, called, scores)


def summarise(dataset: dict, results: list[CaseResult]) -> list[EvaluatorSummary]:
    out = []
    for evaluator_id in dataset["evaluators"]:
        scores = [s for r in results for s in r.scores if s.evaluator_id == evaluator_id]
        values = [s.value for s in scores if not s.failed and s.value is not None]
        out.append(
            EvaluatorSummary(
                evaluator_id,
                statistics.fmean(values) if values else None,
                len(values),
                sum(1 for s in scores if s.failed),
                dataset["thresholds"].get(evaluator_id, 0.0),
            )
        )
    return out


def markdown_report(config_path: str, cfg: AgentConfig, uc: UseCase, summaries, results, passed: bool) -> str:
    lines = [
        "## ✅ Agent quality gate passed" if passed else "## ❌ Agent quality gate failed",
        "",
        f"Use case `{uc.name}` · config `{config_path}` · version `{cfg.version}` · model `{cfg.model_id}` · "
        "scored by Amazon Bedrock AgentCore Evaluations",
        "",
        "| Evaluator | Mean | Threshold | Scored | Errors | Result |",
        "|---|---:|---:|---:|---:|---|",
    ]
    for s in summaries:
        lines.append(
            f"| {short(s.evaluator_id)} | {fmt(s.mean)} | {s.threshold:.2f} | {s.scored} | {s.errors} | {'✅' if s.passed else '❌'} |"
        )
    lines += [
        "",
        "<details><summary>Per-case results</summary>",
        "",
        "| Case | Tools called | " + " | ".join(short(s.evaluator_id) for s in summaries) + " |",
        "|---|---|" + "---:|" * len(summaries),
    ]
    for r in results:
        lines.append(
            f"| {r.case_id} | {' → '.join(r.tools) or '_none_'} | "
            + " | ".join(fmt(r.mean(s.evaluator_id)) for s in summaries)
            + " |"
        )
    lines += ["", "</details>"]
    errors = [(r.case_id, s) for r in results for s in r.scores if s.failed]
    if errors:
        lines += ["", "### Evaluation errors"]
        for case_id, s in errors[:10]:
            lines.append(f"- **{case_id}** · {short(s.evaluator_id)}: {s.error_code}: {truncate(s.error_message or '', 200)}")
    worst = sorted(
        ((r.case_id, s) for r in results for s in r.scores if not s.failed and s.value is not None and s.value < 0.7),
        key=lambda x: x[1].value,
    )[:5]
    if worst:
        lines += ["", "### Lowest scores: what the judge said"]
        for case_id, s in worst:
            explanation = truncate((s.explanation or "").replace("\n", " "), 400)
            lines.append(f"- **{case_id}** · {short(s.evaluator_id)} = {fmt(s.value)}: {explanation}")
    return "\n".join(lines) + "\n"


def run_gate(uc: UseCase, config_path: str | None, dataset_path: str | None, report: str | None, parallel: int = 3) -> int:
    cfg = uc.load_config(config_path)
    dataset = load_json(dataset_path or uc.golden_path)
    label = str(config_path or uc.config_path)

    console.rule(f"[bold]Agent quality gate · {uc.name} · AgentCore Evaluations[/]", align="left")
    console.print(f"config  [bold]{label}[/]  v{cfg.version}  model {cfg.model_id}")
    console.print(f"dataset {len(dataset['cases'])} cases × {len(dataset['evaluators'])} evaluators\n")

    bedrock = boto3.client(
        "bedrock-runtime", config=Config(retries={"mode": "adaptive", "max_attempts": 8}, read_timeout=120)
    )
    evaluator = AgentCoreEvaluator()
    with AgentTelemetry(TelemetryOptions(uc.service_name, environment="ci", export=SpanExport.NONE)) as telemetry:
        with ThreadPoolExecutor(max_workers=parallel) as pool:
            futures = [pool.submit(_run_case, c, dataset, cfg, uc, bedrock, evaluator, telemetry) for c in dataset["cases"]]
            results = [f.result() for f in futures]  # same order as the dataset

    summaries = summarise(dataset, results)
    case_table = Table(title="Per case")
    case_table.add_column("Case")
    case_table.add_column("Tools called")
    for s in summaries:
        case_table.add_column(short(s.evaluator_id), justify="center")
    for r in results:
        cells = [r.case_id, " → ".join(r.tools) or "[red]none[/]"]
        for s in summaries:
            m = r.mean(s.evaluator_id)
            cells.append("[red]err[/]" if r.errored(s.evaluator_id) else f"[{colour(m)}]{fmt(m)}[/]")
        case_table.add_row(*cells)

    gate_table = Table(title="Gate")
    for col in ("Evaluator", "Mean", "Threshold", "Scored", "Errors", "Result"):
        gate_table.add_column(col)
    for s in summaries:
        gate_table.add_row(
            short(s.evaluator_id),
            f"[bold {colour(s.mean)}]{fmt(s.mean)}[/]",
            f"{s.threshold:.2f}",
            str(s.scored),
            str(s.errors),
            "[green]pass[/]" if s.passed else "[bold red]FAIL[/]",
        )
    console.print()
    console.print(case_table)
    console.print(gate_table)

    passed = all(s.passed for s in summaries)
    console.print(
        "\n[bold green]PASS[/] agent quality is within thresholds."
        if passed
        else "\n[bold red]FAIL[/] agent quality dropped below threshold. Blocking merge."
    )
    md = markdown_report(label, cfg, uc, summaries, results, passed)
    if report:
        Path(report).write_text(md)
    if step_summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(step_summary, "a") as f:
            f.write(md)
    return 0 if passed else 1
