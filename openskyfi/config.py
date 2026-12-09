"""Configuration loading.

All configuration lives in YAML files shipped inside the package (``openskyfi/configs``). A user directory
can override any of them: set ``OPENSKYFI_CONFIG_DIR`` or pass ``config_dir`` explicitly. Files are merged
key by key (user values win), so an override file only needs the keys that change.
"""

from __future__ import annotations

import copy
import hashlib
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

PACKAGE_CONFIG_DIR = Path(__file__).parent / "configs"
CONFIG_FILES = ("sources", "cities", "aircraft", "criteria", "scenario")

#: Projected CRS for all metric work in Finland (ETRS89 / TM35FIN).
METRIC_CRS = "EPSG:3067"
WGS84 = "EPSG:4326"


def _deep_merge(base: dict, override: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def _load_yaml(path: Path) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@dataclass
class Config:
    sources: dict[str, Any] = field(default_factory=dict)
    cities: dict[str, Any] = field(default_factory=dict)
    aircraft: dict[str, Any] = field(default_factory=dict)
    criteria: dict[str, Any] = field(default_factory=dict)
    scenario: dict[str, Any] = field(default_factory=dict)

    # convenience accessors -------------------------------------------------
    def city(self, key: str) -> dict:
        try:
            return self.cities["cities"][key]
        except KeyError as exc:
            raise KeyError(f"Unknown city '{key}'. Known: {sorted(self.cities['cities'])}") from exc

    def aircraft_class(self, key: str) -> dict:
        return self.aircraft["aircraft"][key]

    def profile(self, key: str) -> dict:
        try:
            return self.criteria["profiles"][key]
        except KeyError as exc:
            raise KeyError(f"Unknown profile '{key}'. Known: {sorted(self.criteria['profiles'])}") from exc

    def as_dict(self) -> dict:
        return {name: getattr(self, name) for name in CONFIG_FILES}

    def fingerprint(self) -> str:
        """Stable hash of the full configuration, stored with every model run."""
        blob = json.dumps(self.as_dict(), sort_keys=True, default=str).encode()
        return hashlib.sha256(blob).hexdigest()[:16]


def load_config(config_dir: str | os.PathLike | None = None, overrides: dict | None = None) -> Config:
    """Load packaged defaults, then user files from ``config_dir`` / ``OPENSKYFI_CONFIG_DIR``, then overrides."""
    user_dir = config_dir or os.environ.get("OPENSKYFI_CONFIG_DIR")
    parts: dict[str, dict] = {}
    for name in CONFIG_FILES:
        data = _load_yaml(PACKAGE_CONFIG_DIR / f"{name}.yaml")
        if user_dir:
            p = Path(user_dir) / f"{name}.yaml"
            if p.exists():
                data = _deep_merge(data, _load_yaml(p))
        if overrides and name in overrides:
            data = _deep_merge(data, overrides[name])
        parts[name] = data
    return Config(**parts)
