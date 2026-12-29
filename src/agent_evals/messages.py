"""Map Bedrock Converse messages to the OpenTelemetry GenAI message schema (role + parts)."""
from __future__ import annotations

import json
from typing import Any, Iterable


def _try_parse(text: str) -> Any:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def messages_to_json(messages: Iterable[dict], finish_reason: str | None = None) -> str:
    out = []
    for message in messages:
        content = message.get("content", [])
        is_tool_result = bool(content) and all("toolResult" in c for c in content)
        role = "tool" if is_tool_result else message["role"]
        parts = []
        for block in content:
            if "text" in block:
                parts.append({"type": "text", "content": block["text"]})
            elif "toolUse" in block:
                tu = block["toolUse"]
                parts.append({"type": "tool_call", "id": tu["toolUseId"], "name": tu["name"], "arguments": tu["input"]})
            elif "toolResult" in block:
                tr = block["toolResult"]
                text = "\n".join(c.get("text", "") for c in tr.get("content", []))
                parts.append({"type": "tool_call_response", "id": tr["toolUseId"], "response": _try_parse(text)})
        node: dict = {"role": role, "parts": parts}
        if finish_reason and role == "assistant":
            node["finish_reason"] = finish_reason
        out.append(node)
    return json.dumps(out)


def system_instructions(prompt: str) -> str:
    return json.dumps([{"type": "text", "content": prompt}])


def tool_definitions(tool_specs: list[dict]) -> str:
    return json.dumps([
        {"type": "function", "name": t["name"], "description": t["description"], "parameters": t["inputSchema"]["json"]}
        for t in (spec["toolSpec"] for spec in tool_specs)
    ])
