#!/usr/bin/env python3
"""Enable the shared v3 repair runner for all SedonaDB treatment arms.

The shared runner already implements the matched R0/R1/R2 loop, prompt
isolation, immutable receipts, and native diagnostic feedback.  Its default
condition table contains the four alias-bearing arms.  SedonaDB also needs the
two hint-only arms, which use the same loop without an alias interface.  This
small adapter extends only that condition table and then delegates every
operation to the hash-bound shared runner copied beside this file.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
import sys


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
    return module


def main():
    return _load_shared_runner().main()


if __name__ == "__main__":
    raise SystemExit(main())
