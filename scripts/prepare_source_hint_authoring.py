#!/usr/bin/env python3
"""Prepare or verify zero-call source-hint authoring packages."""

import argparse
import json

from workflow.source_hint_authoring import (prepare_source_hint_authoring,
                                             verify_source_hint_authoring)


def main():
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--manifest")
    group.add_argument("--verify")
    parser.add_argument("--output")
    args = parser.parse_args()
    if args.manifest:
        if not args.output:
            parser.error("--manifest requires --output")
        result = prepare_source_hint_authoring(args.manifest, args.output)
    else:
        result = verify_source_hint_authoring(args.verify)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
