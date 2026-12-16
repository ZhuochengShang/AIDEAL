#!/usr/bin/env python3
"""Run or verify four paired controls for a source-hint candidate."""

import argparse
import json

from workflow.source_hint_controls import (
    validate_source_hint_controls,
    verify_source_hint_controls,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--run", action="store_true")
    group.add_argument("--verify")
    parser.add_argument("--proposal")
    parser.add_argument("--plan")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.run:
        if not all((args.proposal, args.plan, args.output)):
            parser.error("--run requires --proposal, --plan, and --output")
        result = validate_source_hint_controls(args.proposal, args.plan, args.output)
    else:
        if any((args.proposal, args.plan, args.output)):
            parser.error("--verify cannot be combined with run arguments")
        proposal = verify_source_hint_controls(args.verify)
        result = {"status": "validated", "hint_count": len(proposal["hints"])}
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
