"""JSON writer. Decimals are already strings by the time they reach here."""

from __future__ import annotations

import json
from pathlib import Path


def dump_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
