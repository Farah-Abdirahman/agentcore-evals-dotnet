"""JSON with // line comments (configs and datasets are commented for the reader)."""
import json
import re
from pathlib import Path


def load_json(path: str | Path):
    text = Path(path).read_text()
    return json.loads(re.sub(r"^\s*//.*$", "", text, flags=re.MULTILINE))
