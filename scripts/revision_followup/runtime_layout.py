"""Resolve study-owner dependencies only inside a staged research release.

The public checkout contains no runtime manifest. Offline tests provide fake
adapters and fixture paths. A privately staged copy must bind a reviewed
runtime.local.json to the same release as the runner, before development.
"""

import json
from pathlib import Path

LAYOUT = Path(__file__).resolve().with_name("runtime.local.json")


def directory(name):
    """Require an explicit local path. Never guess a home or data directory."""
    if not LAYOUT.is_file() or LAYOUT.is_symlink():
        raise RuntimeError(
            "No private runtime manifest. See scripts/revision_followup/README.md for offline checks."
        )
    paths = json.loads(LAYOUT.read_bytes())
    if not isinstance(paths, dict):
        raise ValueError("Expected a JSON object of runtime paths")
    value = paths.get(name)
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"Missing absolute runtime path for {name}")
    path = Path(value)
    if not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError(f"Review the runtime directory for {name}")
    return path
