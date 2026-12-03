#!/usr/bin/env python3
"""Prepare or replay an offline source-embedded-hint readiness package."""

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from workflow.source_hint_salvage import (prepare_source_hint_salvage,
                                          verify_source_hint_salvage)


def main():
    parser = argparse.ArgumentParser()
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--prepare", metavar="MANIFEST")
    action.add_argument("--verify", metavar="READINESS")
    parser.add_argument("--output", help="Fresh package directory for --prepare")
    args = parser.parse_args()
    if args.prepare:
        if not args.output:
            parser.error("--prepare requires --output")
        result = prepare_source_hint_salvage(args.prepare, args.output)
    else:
        if args.output:
            parser.error("--output is only valid with --prepare")
        result = verify_source_hint_salvage(args.verify)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
