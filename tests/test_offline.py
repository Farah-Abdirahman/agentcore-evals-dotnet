"""Offline tests: no AWS calls. A scripted fake Bedrock client drives the real agent loop and the real span recorder."""
import json

import pytest

from agent_evals import genai, usecase
from agent_evals.agent import Agent
from agent_evals.evaluator import ReferenceData, build_reference_inputs, last_turn_trace_id, session_id, tools_called
from agent_evals.telemetry import AgentTelemetry, TelemetryOptions


class FakeBedrock:
    """Replays scripted assistant messages."""

    def __init__(self, script):
        self._script = list(script)

    def converse(self, **kwargs):
        message = self._script.pop(0)
        stop = "tool_use" if any("toolUse" in c for c in message["content"]) else "end_turn"
        return {"output": {"message": message}, "stopReason": stop, "usage": {"inputTokens": 10, "outputTokens": 5}}


def tool_use(name, args, tid):
    return {"role": "assistant", "content": [{"toolUse": {"toolUseId": tid, "name": name, "input": args}}]}


def text(t):
    return {"role": "assistant", "content": [{"text": t}]}


@pytest.mark.parametrize("name", usecase.available())
def test_every_use_case_is_loadable_and_consistent(name):
    uc = usecase.load(name)
    cfg = uc.load_config()
    tool_names = {t.name for t in uc.tools}
    assert set(cfg.tool_descriptions) <= tool_names
    golden = usecase.load_json(uc.golden_path)
    assert set(golden["evaluators"]) <= set(golden["thresholds"])
    for case in golden["cases"]:
        assert case["turns"], case["id"]
        assert set(case.get("expectedTools", [])) <= tool_names, case["id"]
    for variant in (uc.root / "variants").glob("*.json"):
        assert set(uc.load_config(variant).tool_descriptions) <= tool_names
    assert usecase.load_json(uc.traffic_path)


def test_span_shape_matches_what_agentcore_requires():
    uc = usecase.load("refund_desk")
    bedrock = FakeBedrock([
        tool_use("lookup_order", {"order_id": "ORD-1001"}, "t1"),
        tool_use("get_refund_policy", {"category": "electronics"}, "t2"),
        tool_use("issue_refund", {"order_id": "ORD-1001", "amount_usd": 49.99, "reason": "faulty"}, "t3"),
        text("Refunded $49.99."),
    ])
    with AgentTelemetry(TelemetryOptions("refund-desk-agent")) as telemetry:
        agent = Agent(bedrock, uc.load_config(), uc.tools, telemetry.tracer)
        turn = agent.ask("Refund ORD-1001")
        spans = telemetry.recorder.get_session_spans(agent.session_id)

    assert turn.tools_called == ["lookup_order", "get_refund_policy", "issue_refund"]
    assert tools_called(spans) == turn.tools_called
    assert {s["scope"]["name"] for s in spans} == {genai.SCOPE_NAME}
    assert genai.SCOPE_NAME.startswith("opentelemetry.instrumentation.")
    assert all(s["attributes"][genai.SESSION_ID] == agent.session_id for s in spans)
    assert {s["attributes"][genai.OPERATION_NAME] for s in spans} == {"invoke_agent", "chat", "execute_tool"}
    assert len({s["traceId"] for s in spans}) == 1  # one trace per turn
    assert spans[0]["resource"]["attributes"][genai.RESOURCE_SERVICE_TYPE] == "gen_ai_agent"
    invoke = next(s for s in spans if s["attributes"][genai.OPERATION_NAME] == "invoke_agent")
    assert invoke["attributes"][genai.TASK_INPUT] == "Refund ORD-1001"
    assert invoke["attributes"][genai.TASK_OUTPUT] == "Refunded $49.99."
    chat = next(s for s in spans if s["attributes"][genai.OPERATION_NAME] == "chat")
    assert json.loads(chat["attributes"][genai.TOOL_DEFINITIONS])[0]["type"] == "function"
    tool = next(s for s in spans if s["attributes"][genai.OPERATION_NAME] == "execute_tool")
    assert json.loads(tool["attributes"][genai.TOOL_CALL_RESULT])["item"] == "Wireless headphones"
    assert "parentSpanId" in tool


def test_reference_inputs():
    uc = usecase.load("claims_intake")
    bedrock = FakeBedrock([text("Hello.")])
    with AgentTelemetry(TelemetryOptions("claims-intake-agent")) as telemetry:
        agent = Agent(bedrock, uc.load_config(), uc.tools, telemetry.tracer)
        agent.ask("hi")
        spans = telemetry.recorder.get_session_spans(agent.session_id)
    ref = ReferenceData("answer", ("a",), ("get_policy",))
    inputs = build_reference_inputs(spans, ref)
    assert inputs[0]["context"]["spanContext"] == {"sessionId": session_id(spans)}
    assert inputs[0]["assertions"] == [{"text": "a"}]
    assert inputs[0]["expectedTrajectory"] == {"toolNames": ["get_policy"]}
    assert inputs[1]["context"]["spanContext"]["traceId"] == last_turn_trace_id(spans)
    assert inputs[1]["expectedResponse"] == {"text": "answer"}
    assert build_reference_inputs(spans, ReferenceData()) == []


def test_gate_fails_when_too_many_scores_errored():
    from agent_evals.gate import EvaluatorSummary

    assert EvaluatorSummary("x", 1.0, scored=6, errors=1, threshold=0.9).passed      # 1 of 7 errored
    assert not EvaluatorSummary("x", 1.0, scored=1, errors=6, threshold=0.9).passed  # mean over one case
    assert not EvaluatorSummary("x", 0.5, scored=7, errors=0, threshold=0.9).passed
    assert EvaluatorSummary("x", None, scored=0, errors=0, threshold=0.9).passed     # not applicable


def test_custom_evaluator_names_resolve():
    from agent_evals.evaluator import AgentCoreEvaluator

    ev = AgentCoreEvaluator(client=object())
    ev._custom_ids = {"RefundPolicyCompliance": "RefundPolicyCompliance-abc123"}
    assert ev._resolve("Custom.RefundPolicyCompliance") == "RefundPolicyCompliance-abc123"
    assert ev._resolve("Builtin.Correctness") == "Builtin.Correctness"
    with pytest.raises(ValueError):
        ev._resolve("Custom.Missing")


def test_throttled_judge_result_is_retried(monkeypatch):
    import agent_evals.evaluator as ev_mod

    monkeypatch.setattr(ev_mod.time, "sleep", lambda s: None)
    replies = [
        {"evaluationResults": [{"evaluatorId": "x", "errorCode": "ThrottlingException", "errorMessage": "slow down"}]},
        {"evaluationResults": [{"evaluatorId": "x", "value": 1.0}]},
    ]

    class Client:
        calls = 0

        def evaluate(self, **kw):
            Client.calls += 1
            return replies.pop(0)

    spans = [{"attributes": {"session.id": "s", "gen_ai.operation.name": "invoke_agent"}, "traceId": "t", "startTimeUnixNano": 1}]
    scores = ev_mod.AgentCoreEvaluator(client=Client()).evaluate("Builtin.Helpfulness", spans)
    assert Client.calls == 2 and scores[0].value == 1.0 and not scores[0].failed


def test_tools_are_deterministic():
    refund = {t.name: t for t in usecase.load("refund_desk").tools}
    assert refund["lookup_order"].handler({"order_id": "ord-1003"})["total_usd"] == 640.0
    assert "error" in refund["lookup_order"].handler({"order_id": "ORD-9999"})
    claims = {t.name: t for t in usecase.load("claims_intake").tools}
    assert claims["check_coverage"].handler({"policy_id": "POL-2002", "incident_type": "flood"})["covered"] is False
    assert claims["check_coverage"].handler({"policy_id": "POL-3003", "incident_type": "collision"})["reason"] == "policy is not active"
