#!/usr/bin/env python3
"""Paired executable checks for the tslearn batch-0012 alias source."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

from tslearn.datasets import CachedDatasets


def load_alias(path: Path):
    spec = importlib.util.spec_from_file_location("aideal_aliases_0012", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load installed alias source")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def same_failure(left, right) -> None:
    assert type(left) is type(right), (type(left), type(right))
    assert str(left) == str(right), (str(left), str(right))


def capture(call):
    try:
        call()
    except BaseException as error:  # evidence must retain the exact public failure
        return error
    raise AssertionError("expected both calls to fail")


def forwarding(alias) -> None:
    original = CachedDatasets.list_datasets
    sentinel = object()
    receivers = []

    def observed(instance):
        receivers.append(type(instance))
        return sentinel

    CachedDatasets.list_datasets = observed
    try:
        alias_value = alias.get_cached_datasets()
        direct_value = CachedDatasets().list_datasets()
    finally:
        CachedDatasets.list_datasets = original
    assert alias_value is sentinel and direct_value is sentinel
    assert receivers == [CachedDatasets, CachedDatasets], receivers
    print("AIDEAL_FORWARDING_PASS")


def output(alias) -> None:
    assert alias.get_cached_datasets() == CachedDatasets().list_datasets()
    print("AIDEAL_OUTPUT_PASS")


def error(alias) -> None:
    original = CachedDatasets.list_datasets

    def rejected(_instance):
        raise RuntimeError("aideal-sentinel-list-datasets")

    CachedDatasets.list_datasets = rejected
    try:
        alias_error = capture(alias.get_cached_datasets)
        direct_error = capture(lambda: CachedDatasets().list_datasets())
    finally:
        CachedDatasets.list_datasets = original
    same_failure(alias_error, direct_error)
    print("AIDEAL_ERROR_PASS")


def smoke(alias) -> None:
    value = alias.get_cached_datasets()
    assert isinstance(value, list)
    assert all(isinstance(item, str) for item in value)
    print("AIDEAL_SMOKE_PASS")


def main() -> int:
    if len(sys.argv) != 3:
        raise SystemExit("usage: Validation0012.py MODE INSTALLED_SOURCE")
    alias = load_alias(Path(sys.argv[2]))
    checks = {"forwarding": forwarding, "output": output,
              "error": error, "smoke": smoke}
    checks[sys.argv[1]](alias)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
