#!/usr/bin/env python3
"""Run one hash-bound alias validation plan in a fresh isolated workspace."""

from argparse import ArgumentParser
import json
from pathlib import Path

from workflow.alias_validation_runner import run_validation_plan


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run_validation_plan(args.plan, args.output)
    print(json.dumps({"status": result["status"],
                      "covered_alias_ids": result["covered_alias_ids"]}, sort_keys=True))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

