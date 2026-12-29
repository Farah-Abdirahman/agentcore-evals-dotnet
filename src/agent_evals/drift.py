"""Drift check over online-evaluation results (CloudWatch Logs Insights).

Online evaluation writes one "gen_ai.evaluation.result" record per score into its results log group. This compares
the mean score per evaluator in a recent window with a baseline window and exits 2 when any evaluator drops more
than --max-drop.
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import boto3
from rich.console import Console
from rich.table import Table

from .rendering import colour, fmt, short, truncate

console = Console()
SCORE = "attributes.gen_ai.evaluation.score.value"
NAME = "attributes.gen_ai.evaluation.name"
WHY = "attributes.gen_ai.evaluation.explanation"
SESSION = "attributes.session.id"

STATS = (
    f'filter name = "gen_ai.evaluation.result" and ispresent({SCORE}){{svc}}\n'
    f"| stats avg({SCORE}) as avg_score, count(*) as n by {NAME}"
)
WORST = (
    f'filter name = "gen_ai.evaluation.result" and ispresent({SCORE}){{svc}}\n'
    f"| fields @timestamp, {NAME}, {SCORE}, {SESSION}, {WHY}\n"
    f"| sort {SCORE} asc\n| limit 5"
)


def _created_at(logs, log_group: str) -> datetime:
    groups = logs.describe_log_groups(logGroupNamePrefix=log_group, limit=5)["logGroups"]
    group = next(g for g in groups if g["logGroupName"] == log_group)
    return datetime.fromtimestamp(group["creationTime"] / 1000, tz=timezone.utc)


def _query(logs, log_group: str, query: str, start: datetime, end: datetime) -> list[dict[str, str]]:
    # Logs Insights rejects a window that ends before the log group existed. A young group has no baseline yet.
    start = max(start, _created_at(logs, log_group))
    if end <= start:
        return []
    qid = logs.start_query(
        logGroupNames=[log_group], queryString=query, startTime=int(start.timestamp()), endTime=int(end.timestamp())
    )["queryId"]
    while True:
        time.sleep(1)
        result = logs.get_query_results(queryId=qid)
        if result["status"] == "Complete":
            return [{f["field"]: f["value"] for f in row} for row in result["results"]]
        if result["status"] in ("Failed", "Cancelled", "Timeout"):
            raise RuntimeError(f"Logs Insights query {result['status']}")


def run_drift(
    results_log_group: str, service_name: str | None, recent_minutes: int, baseline_hours: int, max_drop: float
) -> int:
    svc = f' and resource.attributes.service.name = "{service_name}"' if service_name else ""
    stats, worst_q = STATS.format(svc=svc), WORST.format(svc=svc)
    now = datetime.now(timezone.utc)
    recent_start = now - timedelta(minutes=recent_minutes)
    baseline_start = now - timedelta(hours=baseline_hours)
    logs = boto3.client("logs")

    console.rule("[bold]Production drift check · online evaluation results[/]", align="left")
    console.print(f"log group [bold]{results_log_group}[/]")
    console.print(f"baseline  {baseline_start:%H:%M %d %b} → {recent_start:%H:%M %d %b} UTC")
    console.print(f"recent    {recent_start:%H:%M %d %b} → {now:%H:%M %d %b} UTC\n")

    def to_stats(rows):
        return {r[NAME]: (float(r["avg_score"]), int(r["n"])) for r in rows}

    baseline = to_stats(_query(logs, results_log_group, stats, baseline_start, recent_start))
    recent = to_stats(_query(logs, results_log_group, stats, recent_start, now))
    worst = _query(logs, results_log_group, worst_q, recent_start, now)

    evaluators = sorted(set(baseline) | set(recent))
    if not evaluators:
        console.print("[yellow]No evaluation results in these windows yet. Generate traffic and wait for the session timeout.[/]")
        return 0

    drifted = False
    table = Table()
    for col in ("Evaluator", "Baseline", "Recent", "Δ", "Scores (base/recent)", "Status"):
        table.add_column(col)
    for e in evaluators:
        b = baseline.get(e, (None, 0))
        r = recent.get(e, (None, 0))
        delta = r[0] - b[0] if b[0] is not None and r[0] is not None else None
        is_drift = delta is not None and delta < -max_drop
        drifted |= is_drift
        table.add_row(
            short(e),
            f"[{colour(b[0])}]{fmt(b[0])}[/]",
            f"[bold {colour(r[0])}]{fmt(r[0])}[/]",
            "-" if delta is None else f"[{'red' if delta < 0 else 'green'}]{delta:+.2f}[/]",
            f"{b[1]} / {r[1]}",
            "[bold red]DRIFT[/]" if is_drift else "[green]ok[/]",
        )
    console.print(table)

    if worst:
        wt = Table(title="Lowest recent scores")
        for col in ("Evaluator", "Score", "Session", "Why"):
            wt.add_column(col)
        for row in worst:
            score = float(row[SCORE]) if row.get(SCORE) else None
            wt.add_row(short(row.get(NAME, "")), f"[{colour(score)}]{fmt(score)}[/]", row.get(SESSION, ""), truncate(row.get(WHY, ""), 120))
        console.print(wt)

    console.print(
        f"\n[bold red]Quality drift detected[/] (an evaluator dropped by more than {max_drop:.2f})."
        if drifted
        else "\n[bold green]No drift.[/]"
    )
    return 2 if drifted else 0
