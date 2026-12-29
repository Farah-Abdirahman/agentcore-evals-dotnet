"""A use case is a folder: agent.json, tools.py (TOOLS), golden.json, traffic.json, variants/."""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from pathlib import Path

from .agent import AgentConfig
from .jsonc import load_json  # noqa: F401  (re-exported)
from .tools import Tool

USECASES_DIR = Path(__file__).resolve().parents[2] / "usecases"


@dataclass(frozen=True)
class UseCase:
    name: str
    root: Path
    tools: list[Tool]

    @property
    def config_path(self) -> Path:
        return self.root / "agent.json"

    @property
    def golden_path(self) -> Path:
        return self.root / "golden.json"

    @property
    def traffic_path(self) -> Path:
        return self.root / "traffic.json"

    @property
    def service_name(self) -> str:
        return self.name.replace("_", "-") + "-agent"

    def load_config(self, path: str | Path | None = None) -> AgentConfig:
        return AgentConfig.load(path or self.config_path)


def available() -> list[str]:
    return sorted(p.name for p in USECASES_DIR.iterdir() if (p / "tools.py").exists())


def load(name: str) -> UseCase:
    root = USECASES_DIR / name
    if not (root / "tools.py").exists():
        raise SystemExit(f"Unknown use case '{name}'. Available: {', '.join(available())}")
    spec = importlib.util.spec_from_file_location(f"usecase_{name}_tools", root / "tools.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return UseCase(name=name, root=root, tools=list(module.TOOLS))
