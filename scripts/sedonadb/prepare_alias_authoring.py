#!/usr/bin/env python3
"""Freeze one source-bound SedonaDB alias request from exact development evidence."""

from __future__ import annotations

from argparse import ArgumentParser
import json
from pathlib import Path

from workflow.sql_aliases import prepare_alias_authoring


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--origin", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--development-failures", type=Path, required=True)
    parser.add_argument("--expected-revision", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model", default="gemini-3.1-flash-lite")
    parser.add_argument("--max-output-tokens", type=int, default=4096)
    parser.add_argument("--temperature", type=float, default=0)
    args = parser.parse_args()

    failure_path = args.development_failures.resolve(strict=True)
    failures = json.loads(failure_path.read_text())
    if not isinstance(failures, list):
        raise ValueError("Development-failure evidence must be a JSON list")
    result = prepare_alias_authoring(
        args.origin, args.source_root, failures, args.output,
        expected_revision=args.expected_revision,
        model=args.model,
        max_output_tokens=args.max_output_tokens,
        temperature=args.temperature,
        development_failures_path=failure_path,
    )
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
