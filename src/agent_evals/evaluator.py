"""Thin wrapper over the AgentCore Evaluate API (on-demand, synchronous LLM-as-a-judge scoring)."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import boto3
from botocore.config import Config

from . import genai


@dataclass(frozen=True)
class ReferenceData:
    """Optional ground truth for a session. Evaluators ignore the fields they don't use."""

    expected_response: str | None = None  # last turn's answer -> Builtin.Correctness
    assertions: tuple[str, ...] = ()  # behaviours the session should show -> Builtin.GoalSuccessRate
    expected_tools: tuple[str, ...] | None = None  # tool sequence -> Builtin.Trajectory* evaluators


@dataclass(frozen=True)
class EvaluationScore:
    evaluator_id: str
    value: float | None
    label: str | None = None
    explanation: str | None = None
    session_id: str | None = None
    trace_id: str | None = None
    span_id: str | None = None
    error_code: str | None = None
    error_message: str | None = None

    @property
    def failed(self) -> bool:
        return self.error_code is not None or self.error_message is not None

    @property
    def target(self) -> str:
        """What was scored: the session, one trace (user turn) or one span (tool call)."""
        if self.span_id:
            return f"tool span {self.span_id[:8]}"
        if self.trace_id:
            return f"turn {self.trace_id[:8]}"
        return "session"


def session_id(spans: list[dict]) -> str:
    for s in spans:
        if sid := s["attributes"].get(genai.SESSION_ID):
            return sid
    raise ValueError("Spans carry no session.id attribute.")


def last_turn_trace_id(spans: list[dict]) -> str:
    turns = [s for s in spans if s["attributes"].get(genai.OPERATION_NAME) == genai.OP_INVOKE_AGENT]
    if not turns:
        raise ValueError("No invoke_agent span found.")
    return max(turns, key=lambda s: s["startTimeUnixNano"])["traceId"]


def tools_called(spans: list[dict]) -> list[str]:
    tools = [s for s in spans if s["attributes"].get(genai.OPERATION_NAME) == genai.OP_EXECUTE_TOOL]
    return [s["attributes"][genai.TOOL_NAME] for s in sorted(tools, key=lambda s: s["startTimeUnixNano"])]


def build_reference_inputs(spans: list[dict], ref: ReferenceData) -> list[dict]:
    sid = session_id(spans)
    inputs: list[dict] = []
    # Session-level ground truth: assertions + expected tool trajectory.
    if ref.assertions or ref.expected_tools is not None:
        item: dict[str, Any] = {"context": {"spanContext": {"sessionId": sid}}}
        if ref.assertions:
            item["assertions"] = [{"text": a} for a in ref.assertions]
        if ref.expected_tools is not None:
            item["expectedTrajectory"] = {"toolNames": list(ref.expected_tools)}
        inputs.append(item)
    # Trace-level ground truth: the expected answer to the final user turn.
    if ref.expected_response and ref.expected_response.strip():
        inputs.append(
            {
                "context": {"spanContext": {"sessionId": sid, "traceId": last_turn_trace_id(spans)}},
                "expectedResponse": {"text": ref.expected_response},
            }
        )
    return inputs


class AgentCoreEvaluator:
    def __init__(self, client: Any | None = None, region: str | None = None) -> None:
        self._client = client or boto3.client(
            "bedrock-agentcore",
            region_name=region,
            config=Config(retries={"mode": "adaptive", "max_attempts": 8}),
        )
        self._region = region
        self._custom_ids: dict[str, str] | None = None

    def _resolve(self, evaluator_id: str) -> str:
        """Custom evaluators get a random suffix per account. Datasets name them 'Custom.<Name>'."""
        if not evaluator_id.startswith("Custom."):
            return evaluator_id
        if self._custom_ids is None:
            control = boto3.client("bedrock-agentcore-control", region_name=self._region)
            self._custom_ids = {e["evaluatorName"]: e["evaluatorId"] for e in control.list_evaluators()["evaluators"]}
        name = evaluator_id.removeprefix("Custom.")
        if name not in self._custom_ids:
            raise ValueError(f"Custom evaluator '{name}' not found. Run infra/create_custom_evaluators.py")
        return self._custom_ids[name]

    def evaluate(
        self, evaluator_id: str, spans: list[dict], reference: ReferenceData | None = None
    ) -> list[EvaluationScore]:
        if not spans:
            raise ValueError("No spans to evaluate.")
        request: dict[str, Any] = {"evaluatorId": self._resolve(evaluator_id), "evaluationInput": {"sessionSpans": spans}}
        if reference is not None and (inputs := build_reference_inputs(spans, reference)):
            request["evaluationReferenceInputs"] = inputs
        # A throttled judge model comes back as a result with errorCode, not as an API error,
        # so the SDK's own retries never see it. Retry those here.
        for attempt in range(5):
            response = self._client.evaluate(**request)
            throttled = any(r.get("errorCode") == "ThrottlingException" for r in response.get("evaluationResults", []))
            if not throttled or attempt == 4:
                break
            time.sleep(5 * 2**attempt)
        scores = []
        for r in response.get("evaluationResults", []):
            ctx = r.get("context", {}).get("spanContext", {})
            scores.append(
                EvaluationScore(
                    evaluator_id=evaluator_id,
                    value=r.get("value"),
                    label=r.get("label"),
                    explanation=r.get("explanation"),
                    session_id=ctx.get("sessionId"),
                    trace_id=ctx.get("traceId"),
                    span_id=ctx.get("spanId"),
                    error_code=r.get("errorCode"),
                    error_message=r.get("errorMessage"),
                )
            )
        return scores
