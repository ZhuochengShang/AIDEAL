#!/usr/bin/env python3
"""Paired executable checks for the MDAnalysis batch-0080 alias source."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from MDAnalysis.coordinates.base import range_length


def load_alias(path: Path):
    spec = importlib.util.spec_from_file_location("aideal_aliases_0080", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load installed alias source")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def capture(call):
    try:
        call()
    except BaseException as error:
        return error
    raise AssertionError("expected failure")


def same_failure(left, right) -> None:
    assert type(left) is type(right), (type(left), type(right))
    assert str(left) == str(right), (str(left), str(right))


def forwarding(alias) -> None:
    sentinel = object()
    calls = []
    original = alias._range_length

    def observed(start, stop, step):
        calls.append((start, stop, step))
        return sentinel

    alias._range_length = observed
    try:
        value = alias.calculate_range_length(3, 17, 2)
    finally:
        alias._range_length = original
    assert value is sentinel
    assert calls == [(3, 17, 2)], calls
    print("AIDEAL_FORWARDING_PASS")


def output(alias) -> None:
    cases = [(0, 10, 2), (10, 0, -2), (0, 0, 1), (2, 13, 3)]
    for case in cases:
        assert alias.calculate_range_length(*case) == range_length(*case), case
    print("AIDEAL_OUTPUT_PASS")


def error(alias) -> None:
    alias_error = capture(lambda: alias.calculate_range_length("bad", 10, 1))
    direct_error = capture(lambda: range_length("bad", 10, 1))
    same_failure(alias_error, direct_error)
    print("AIDEAL_ERROR_PASS")


def smoke(alias) -> None:
    assert alias.calculate_range_length(0, 9, 2) == 5
    print("AIDEAL_SMOKE_PASS")


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: Validation0080.py MODE INSTALLED_SOURCE")
    alias = load_alias(Path(sys.argv[2]))
    checks = {"forwarding": forwarding, "output": output,
              "error": error, "smoke": smoke}
    checks[sys.argv[1]](alias)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
