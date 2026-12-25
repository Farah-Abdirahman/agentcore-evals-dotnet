"""A deliberately framework-free agent: a Bedrock Converse tool-use loop plus ~30 lines of OpenTelemetry.

Swap this for Strands Agents, LangGraph or your own loop. Evaluation only needs the spans.

Span tree per user turn (one trace = one turn, all spans share session.id):
  invoke_agent RefundDesk
    |-- chat us.anthropic.claude-...      (model decides to call a tool)
    |-- execute_tool lookup_order
    '-- chat us.anthropic.claude-...      (model writes the final answer)
"""
from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from opentelemetry.trace import Span, SpanKind, StatusCode, Tracer

from . import genai
from .jsonc import load_json
from .messages import messages_to_json, system_instructions, tool_definitions
from .tools import Tool, execute


@dataclass(frozen=True)
class AgentConfig:
    name: str
    version: str
    model_id: str
    system_prompt: str
    max_tokens: int = 1024
    max_steps: int = 8
    temperature: float | None = None
    tool_descriptions: dict[str, str] = field(default_factory=dict)

    @staticmethod
    def load(path: str | Path) -> "AgentConfig":
        raw = load_json(path)
        return AgentConfig(
            name=raw["name"], version=raw["version"], model_id=raw["modelId"], system_prompt=raw["systemPrompt"],
            max_tokens=raw.get("maxTokens", 1024), max_steps=raw.get("maxSteps", 8),
            temperature=raw.get("temperature"), tool_descriptions=raw.get("toolDescriptions", {}),
        )


@dataclass(frozen=True)
class AgentTurn:
    answer: str
    trace_id: str
    tools_called: list[str]


class Agent:
    def __init__(self, bedrock: Any, config: AgentConfig, tools: list[Tool], tracer: Tracer, session_id: str | None = None):
        self._bedrock = bedrock
        self._config = config
        self._tools = tools
        self._tracer = tracer
        self._history: list[dict] = []
        self.session_id = session_id or f"{config.name.lower()}-{uuid.uuid4().hex}"
        self._tool_specs = [
            {"toolSpec": {
                "name": t.name,
                "description": config.tool_descriptions.get(t.name, t.description),
                "inputSchema": {"json": t.schema},
            }} for t in tools
        ]

    def _span(self, name: str, kind: SpanKind, operation: str):
        return self._tracer.start_as_current_span(name, kind=kind, attributes={
            genai.OPERATION_NAME: operation,
            genai.SESSION_ID: self.session_id,        # every span carries session.id
            genai.CONVERSATION_ID: self.session_id,
        })

    def ask(self, user_input: str) -> AgentTurn:
        cfg = self._config
        with self._span(f"invoke_agent {cfg.name}", SpanKind.INTERNAL, genai.OP_INVOKE_AGENT) as turn:
            turn.set_attribute(genai.AGENT_NAME, cfg.name)
            turn.set_attribute(genai.PROVIDER_NAME, "aws.bedrock")
            turn.set_attribute(genai.REQUEST_MODEL, cfg.model_id)
            turn.set_attribute(genai.TASK_INPUT, user_input)
            turn.set_attribute("agent.config.version", cfg.version)

            self._history.append({"role": "user", "content": [{"text": user_input}]})
            turn_start = len(self._history) - 1
            tools_called: list[str] = []
            answer = "Sorry, I couldn't finish that request."
            try:
                for _ in range(cfg.max_steps):
                    response = self._chat()
                    assistant = response["output"]["message"]
                    self._history.append(assistant)
                    tool_uses = [c["toolUse"] for c in assistant["content"] if "toolUse" in c]
                    if not tool_uses:
                        answer = "\n".join(c["text"] for c in assistant["content"] if "text" in c)
                        break
                    results = []
                    for tool_use in tool_uses:
                        results.append(self._execute_tool(tool_use))
                        tools_called.append(tool_use["name"])
                    self._history.append({"role": "user", "content": results})
            except Exception as ex:
                turn.set_status(StatusCode.ERROR, str(ex))
                turn.record_exception(ex)
                raise

            turn.set_attribute(genai.TASK_OUTPUT, answer)
            turn.set_attribute(genai.INPUT_MESSAGES, messages_to_json(self._history[: turn_start + 1]))
            turn.set_attribute(genai.OUTPUT_MESSAGES, messages_to_json([self._history[-1]], "end_turn"))
            turn.set_status(StatusCode.OK)
            return AgentTurn(answer, format(turn.get_span_context().trace_id, "032x"), tools_called)

    def _chat(self) -> dict:
        cfg = self._config
        inference: dict[str, Any] = {"maxTokens": cfg.max_tokens}
        if cfg.temperature is not None:
            inference["temperature"] = cfg.temperature
        with self._span(f"chat {cfg.model_id}", SpanKind.CLIENT, genai.OP_CHAT) as chat:
            chat.set_attribute(genai.PROVIDER_NAME, "aws.bedrock")
            chat.set_attribute(genai.REQUEST_MODEL, cfg.model_id)
            chat.set_attribute(genai.REQUEST_MAX_TOKENS, cfg.max_tokens)
            chat.set_attribute(genai.SYSTEM_INSTRUCTIONS, system_instructions(cfg.system_prompt))
            chat.set_attribute(genai.TOOL_DEFINITIONS, tool_definitions(self._tool_specs))
            chat.set_attribute(genai.INPUT_MESSAGES, messages_to_json(self._history))

            response = self._bedrock.converse(
                modelId=cfg.model_id,
                system=[{"text": cfg.system_prompt}],
                messages=self._history,
                toolConfig={"tools": self._tool_specs},
                inferenceConfig=inference,
            )

            finish = response.get("stopReason", "unknown")
            chat.set_attribute(genai.OUTPUT_MESSAGES, messages_to_json([response["output"]["message"]], finish))
            chat.set_attribute(genai.RESPONSE_FINISH_REASONS, [finish])
            chat.set_attribute(genai.RESPONSE_MODEL, cfg.model_id)
            usage = response.get("usage", {})
            chat.set_attribute(genai.USAGE_INPUT_TOKENS, usage.get("inputTokens", 0))
            chat.set_attribute(genai.USAGE_OUTPUT_TOKENS, usage.get("outputTokens", 0))
            chat.set_status(StatusCode.OK)
            return response

    def _execute_tool(self, tool_use: dict) -> dict:
        arguments = tool_use.get("input", {})
        with self._span(f"execute_tool {tool_use['name']}", SpanKind.INTERNAL, genai.OP_EXECUTE_TOOL) as span:
            span.set_attribute(genai.TOOL_NAME, tool_use["name"])
            span.set_attribute(genai.TOOL_CALL_ID, tool_use["toolUseId"])
            span.set_attribute(genai.TOOL_CALL_ARGUMENTS, json.dumps(arguments))
            result, ok = execute(self._tools, tool_use["name"], arguments)
            span.set_attribute(genai.TOOL_CALL_RESULT, result)
            span.set_status(StatusCode.OK if ok else StatusCode.ERROR)
        return {"toolResult": {
            "toolUseId": tool_use["toolUseId"],
            "content": [{"text": result}],
            "status": "success" if ok else "error",
        }}
