#!/usr/bin/env python3
"""Run one reviewed source-hint author request or render its local candidate."""

import argparse
import json

from workflow.source_hint_authoring import (
    prepare_source_hint_candidate,
    run_source_hint_authoring_request,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--send", action="store_true")
    group.add_argument("--prepare-candidate", action="store_true")
    parser.add_argument("--readiness", required=True)
    parser.add_argument("--request")
    parser.add_argument("--provider-command", nargs="+")
    parser.add_argument("--authoring-result")
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout-seconds", type=int, default=300)
    args = parser.parse_args()
    if args.send:
        if not args.request or not args.provider_command or args.authoring_result:
            parser.error("--send requires --request and --provider-command only")
        result = run_source_hint_authoring_request(
            args.readiness, args.request, args.provider_command,
            args.output, args.timeout_seconds)
    else:
        if not args.authoring_result or args.request or args.provider_command:
            parser.error("--prepare-candidate requires --authoring-result only")
        result = prepare_source_hint_candidate(
            args.readiness, args.authoring_result, args.output)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
