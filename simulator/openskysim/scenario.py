"""Scenario files: where aircraft fly, the fleet, the demand and the weather."""
from __future__ import annotations

import json
from pathlib import Path

FOLDER = Path(__file__).parent / "data" / "scenarios"


def names():
    return sorted(p.stem for p in FOLDER.glob("*.json"))


def load_scenario(source):
    """Load a scenario from a built-in name, a path or a dict. `extends` inherits another one."""
    if isinstance(source, dict):
        data = dict(source)
    else:
        path = FOLDER / f"{source}.json"
        if not path.exists():
            path = Path(source)
        if not path.exists():
            raise FileNotFoundError(f"no scenario '{source}'; built in: {', '.join(names())}")
        data = json.loads(path.read_text(encoding="utf-8"))
    if "extends" in data:
        data = {**load_scenario(data.pop("extends")), **data}
    return data
