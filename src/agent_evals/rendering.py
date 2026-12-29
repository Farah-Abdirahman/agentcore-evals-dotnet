from __future__ import annotations


def fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def colour(value: float | None) -> str:
    if value is None:
        return "grey50"
    return "green" if value >= 0.8 else "yellow" if value >= 0.5 else "red"


def truncate(text: str, n: int) -> str:
    return text if len(text) <= n else text[: n - 1] + "…"


def short(evaluator_id: str) -> str:
    return evaluator_id.removeprefix("Builtin.")
