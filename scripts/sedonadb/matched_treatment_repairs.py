#!/usr/bin/env python3
"""Enable the shared v3 repair runner for all SedonaDB treatment arms.

The shared runner already implements the matched R0/R1/R2 loop, prompt
isolation, immutable receipts, and native diagnostic feedback.  Its default
condition table contains the four alias-bearing arms.  SedonaDB also needs the
two hint-only arms, which use the same loop without an alias interface.  The
adapter also restores the round instructions delivered in the completed
SedonaDB baselines before the shared runner prepares or executes a condition.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


# The saved input configuration predates the two-repair baseline. Its launcher
# replaced this sentence before sending any prompts. Repeat that exact edit.
R0_ONLY = "No repairs are permitted in this R0 run."
REPAIR_INSTRUCTIONS = (
    "R0 receives no previous failure feedback. R1 and R2 receive only the "
    "immediately preceding program and ordinary public execution feedback "
    "through the matched repair controller."
)


def _match_baseline_instructions(cfg):
    execute = cfg.comprehension["execute"]
    hints = execute["exec_hints"]
    if hints.count(R0_ONLY) == 1 and REPAIR_INSTRUCTIONS not in hints:
        execute["exec_hints"] = hints.replace(R0_ONLY, REPAIR_INSTRUCTIONS)
    elif R0_ONLY in hints or hints.count(REPAIR_INSTRUCTIONS) != 1:
        raise ValueError("SedonaDB execution instructions differ from the measured repair baseline")
    cfg.raw["comprehension"]["execute"]["exec_hints"] = execute["exec_hints"]
    return cfg


def _load_shared_runner():
    path = Path(__file__).with_name("matched_alias_repairs_v3.py").resolve(strict=True)
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location("aideal_sedona_shared_repairs", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    expected = {
        "aliases": ("original", True, False),
        "readme_alias": ("aideal", True, False),
        "alias_error_hints": ("original", True, True),
        "combined": ("aideal", True, True),
    }
    if module.CONDITIONS != expected:
        raise ValueError("Shared v3 runner condition contract changed")
    module.CONDITIONS = {
        **expected,
        "error_hints": ("original", False, True),
        "readme_error_hints": ("aideal", False, True),
    }
    shared_configured = module.configured

    def configured(spec, engine):
        return _match_baseline_instructions(shared_configured(spec, engine))

    module.configured = configured
    return module


def main():
    return _load_shared_runner().main()


if __name__ == "__main__":
    raise SystemExit(main())
