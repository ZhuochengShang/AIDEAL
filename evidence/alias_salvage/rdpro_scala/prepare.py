#!/usr/bin/env python3
"""Freeze the first current-bank RDPro Scala alias validation plan."""

from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path

from workflow.alias_validation_runner import PLAN_SCHEMA


def binding(path):
    path = Path(path).expanduser().resolve(strict=True)
    data = path.read_bytes()
    return {"path": str(path), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--harness-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--java", type=Path, required=True)
    args = parser.parse_args()
    study = args.study.expanduser().resolve(strict=True)
    harness_root = args.harness_root.expanduser().resolve(strict=True)
    output = args.output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)

    batch = study / ("ablation-2026-11-18/development/aliases-reviewed/"
                     "rdpro_scala/collection/batch-0004")
    proposal_path = batch / "proposal.json"
    proposal = json.loads(proposal_path.read_text())
    source = Path(proposal["artifacts"]["alias"]["path"])
    harness = harness_root / "Validation0004.scala"
    driver = harness_root / "scala_validation.py"
    selected = study / ("rdpro-repair-2026-11-25/"
                        "native-original-d1-r0-r2-selector-v2-1/rdpro_scala/original/LAUNCH.json")
    ledger = study / "review_snapshot/review/qualified-api/rdpro/ledger.json"
    classpath = study / "review_snapshot/review/qualified-plan/runtime/rdpro-classpath.json"
    base = [str(args.python), f"{{support}}/{driver.name}"]
    common = ["--java", str(args.java), "--classpath", "{support}/rdpro-classpath.json",
              "--classes", "{classes}"]
    commands = {
        "import_build": {
            "argv": [*base, "compile", *common, "--source", "{source}",
                     "--harness", f"{{support}}/{harness.name}"],
            "cwd": "workspace", "marker": "AIDEAL_IMPORT_BUILD_PASS",
        },
    }
    for check, mode, marker in (
        ("forwarding_equivalence", "forwarding", "AIDEAL_FORWARDING_PASS"),
        ("output_equivalence", "output", "AIDEAL_OUTPUT_PASS"),
        ("error_equivalence", "error", "AIDEAL_ERROR_PASS"),
        ("runtime_smoke", "smoke", "AIDEAL_SMOKE_PASS"),
    ):
        commands[check] = {
            "argv": [*base, mode, *common], "cwd": "workspace", "marker": marker,
        }
    plan = {
        "schema": PLAN_SCHEMA, "proposal": binding(proposal_path),
        "selected_manifest": binding(selected), "ledger": binding(ledger),
        "source_artifact": binding(source),
        "source_target": proposal["artifacts"]["alias"]["target"],
        "covered_alias_ids": sorted(row["alias_id"] for row in proposal["aliases"]),
        "support_files": [
            {"artifact": binding(harness), "target": harness.name},
            {"artifact": binding(driver), "target": driver.name},
            {"artifact": binding(classpath), "target": "rdpro-classpath.json"},
        ],
        "commands": commands, "timeout_seconds": 600, "model_calls": 0,
    }
    plan_path = output / "batch-0004.json"
    write_json(plan_path, plan)
    write_json(output / "PACKAGE_MANIFEST.json", {
        "schema": "aideal.rdpro-scala-alias-validation-plans/v1",
        "status": "prepared_no_provider", "selected_targets": 261,
        "plans": [{"batch": "batch-0004", "plan": binding(plan_path),
                   "aliases": len(proposal["aliases"])}], "model_calls": 0,
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
