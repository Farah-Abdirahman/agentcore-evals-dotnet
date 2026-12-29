"""Simulated production traffic: realistic conversations exported to CloudWatch for online evaluation."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import boto3
from botocore.config import Config
from rich.console import Console

from .agent import Agent
from .telemetry import AgentTelemetry, SpanExport, TelemetryOptions
from .usecase import UseCase, load_json

console = Console()


def run_traffic(
    uc: UseCase, config_path: str | None, sessions: int, parallel: int, service_name: str | None, log_group: str | None
) -> int:
    cfg = uc.load_config(config_path)
    conversations = load_json(uc.traffic_path)
    service = service_name or uc.service_name
    options = TelemetryOptions(
        service, environment="production", export=SpanExport.CLOUDWATCH, record_in_memory=False, log_group=log_group
    )
    console.rule(f"[bold]Production traffic · {uc.name} · config v{cfg.version} · {cfg.model_id}[/]", align="left")
    console.print(f"spans → CloudWatch OTLP endpoint (Transaction Search, service.name = {service})\n")
    bedrock = boto3.client(
        "bedrock-runtime", config=Config(retries={"mode": "adaptive", "max_attempts": 8}, read_timeout=120)
    )

    with AgentTelemetry(options) as telemetry:

        def one(i: int) -> None:
            conversation = conversations[(i - 1) % len(conversations)]  # round-robin: every batch covers every type
            agent = Agent(bedrock, cfg, uc.tools, telemetry.tracer)
            tools: list[str] = []
            try:
                for turn in conversation:
                    tools += agent.ask(turn).tools_called
                console.print(
                    f"  [green]●[/] session {i:>3}  {agent.session_id}  {len(conversation)} turn(s)  tools: {', '.join(tools) or 'none'}"
                )
            except Exception as ex:
                console.print(f"  [red]●[/] session {i:>3}  {ex}")

        with ThreadPoolExecutor(max_workers=parallel) as pool:
            list(pool.map(one, range(1, sessions + 1)))
        console.print("\n[grey50]Flushing spans to CloudWatch…[/]")

    console.print("[green]Done.[/] Online evaluation scores each session after the configured idle timeout.")
    return 0
