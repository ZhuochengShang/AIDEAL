#!/usr/bin/env python3
"""Bind an externally completed baseline wheel build to its source revision."""
from argparse import ArgumentParser
import json
from pathlib import Path

from workflow.ablation import seal_record
from workflow.execution import atomic_json
from scripts.sedonadb.build_treatment_runtimes import bind, verify_clean_baseline


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--build-script", type=Path, required=True)
    parser.add_argument("--build-log", type=Path, required=True)
    parser.add_argument("--status-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    source = args.source.resolve(strict=True)
    verify_clean_baseline(source, args.source_revision)
    status = args.status_file.resolve(strict=True).read_text().strip()
    if status != "0":
        raise ValueError("Baseline build did not record a successful exit status")
    wheel = args.wheel.resolve(strict=True)
    if wheel.suffix != ".whl" or not wheel.is_file():
        raise ValueError("Expected one completed baseline wheel")
    receipt = seal_record({
        "schema": "aideal.sedonadb_baseline_wheel.v1", "status": "built",
        "source_revision": args.source_revision, "source_root": str(source),
        "wheel": bind(wheel), "build_script": bind(args.build_script.resolve(strict=True)),
        "build_log": bind(args.build_log.resolve(strict=True)),
        "status_file": bind(args.status_file.resolve(strict=True)),
        "artifacts": [bind(wheel), bind(args.build_script), bind(args.build_log),
                      bind(args.status_file)],
        "provider_calls": 0, "evaluation_trials": 0,
    })
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new baseline-wheel receipt path")
    atomic_json(output, receipt)
    print(json.dumps({"status": "built", "receipt": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
