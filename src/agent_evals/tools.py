"""A minimal tool abstraction shared by every use case."""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Callable


@dataclass(frozen=True)
class Tool:
    name: str
    description: str          # default description; a config file may override it
    schema: dict[str, Any]    # JSON Schema for the input
    handler: Callable[[dict[str, Any]], dict[str, Any]]


def execute(tools: list[Tool], name: str, arguments: dict[str, Any]) -> tuple[str, bool]:
    """Run a tool. Returns (result JSON, ok). A result containing an 'error' key counts as not ok."""
    tool = next((t for t in tools if t.name == name), None)
    if tool is None:
        return json.dumps({"error": f"Unknown tool '{name}'"}), False
    try:
        result = tool.handler(arguments or {})
    except Exception as ex:  # tools must never crash the agent loop
        return json.dumps({"error": str(ex)}), False
    return json.dumps(result), "error" not in result
