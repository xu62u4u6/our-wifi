"""Runtime state (daily mode), stored separately from the user-edited config."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MODE_LOCAL = "local"  # at the office: remind me to use my own hotspot
MODE_REMOTE = "remote"  # working from home: stay quiet


@dataclass
class State:
    mode: str = MODE_LOCAL
    last_prompt_date: str = ""  # ISO date the mode question was last asked
    last_reminded_date: str = ""  # ISO date a connection reminder was sent


def load_state(path: Path) -> State:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return State()
    if not isinstance(data, dict):
        return State()
    mode = data.get("mode")
    return State(
        mode=mode if mode in (MODE_LOCAL, MODE_REMOTE) else MODE_LOCAL,
        last_prompt_date=str(data.get("last_prompt_date", "")),
        last_reminded_date=str(data.get("last_reminded_date", "")),
    )


def save_state(path: Path, state: State) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, delete=False
        ) as stream:
            temporary = Path(stream.name)
            json.dump(asdict(state), stream)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
