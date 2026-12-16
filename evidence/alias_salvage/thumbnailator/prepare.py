#!/usr/bin/env python3
"""Freeze the four reviewed Thumbnailator alias validation plans."""

from argparse import ArgumentParser
import hashlib
import json
from pathlib import Path

from workflow.alias_validation_runner import COMMAND_CHECKS, PLAN_SCHEMA


BATCHES = ("0026", "0027", "0028", "0029")


def binding(path):
    path = Path(path).expanduser().resolve(strict=True)
    data = path.read_bytes()
    return {"path": str(path), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def write_json(path, value):
    path.write_text(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--harness-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--jdk-bin", type=Path, required=True)
    args = parser.parse_args()
    study = args.study.expanduser().resolve(strict=True)
    harness_root = args.harness_root.expanduser().resolve(strict=True)
    output = args.output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)
    proposal_root = study / "ablation-2026-11-18/development/aliases-reviewed/thumbnailator/collection"
    selected = study / ("remaining-repairs-2026-11-27/operator-packages/"
                        "thumbnailator-221-v4-receiver-invocations/review/selected_manifest.json")
    ledger = study / "review_snapshot/review/qualified-api/thumbnailator/ledger.json"
    jar = study / "runtime/jars/thumbnailator-0.4.21.jar"
    javac = args.jdk_bin / "javac"
    java = args.jdk_bin / "java"
    rows = []
    for number in BATCHES:
        batch = proposal_root / f"batch-{number}"
        proposal_path = batch / "proposal.json"
        proposal = json.loads(proposal_path.read_text())
        source = Path(proposal["artifacts"]["alias"]["path"])
        harness = harness_root / f"Validation{number}.java"
        class_name = f"Validation{number}"
        commands = {
            "import_build": {
                "argv": [str(javac), "--release", "8", "-cp",
                         "{support}/lib/thumbnailator.jar", "-d", "{classes}",
                         "{source}", f"{{support}}/{harness.name}"],
                "cwd": "workspace", "marker": "",
            },
        }
        markers = {
            "forwarding_equivalence": ("forwarding", "AIDEAL_FORWARDING_PASS"),
            "output_equivalence": ("output", "AIDEAL_OUTPUT_PASS"),
            "error_equivalence": ("error", "AIDEAL_ERROR_PASS"),
            "runtime_smoke": ("smoke", "AIDEAL_SMOKE_PASS"),
        }
        for check, (mode, marker) in markers.items():
            commands[check] = {
                "argv": [str(java), "-Djava.awt.headless=true", "-cp",
                         "{classes}:{support}/lib/thumbnailator.jar", class_name, mode],
                "cwd": "workspace", "marker": marker,
            }
        plan = {
            "schema": PLAN_SCHEMA,
            "proposal": binding(proposal_path),
            "selected_manifest": binding(selected),
            "ledger": binding(ledger),
            "source_artifact": binding(source),
            "source_target": proposal["artifacts"]["alias"]["target"],
            "covered_alias_ids": sorted(row["alias_id"] for row in proposal["aliases"]),
            "support_files": [
                {"artifact": binding(harness), "target": harness.name},
                {"artifact": binding(jar), "target": "lib/thumbnailator.jar"},
            ],
            "commands": commands,
            "timeout_seconds": 180,
            "model_calls": 0,
        }
        plan_path = output / f"batch-{number}.json"
        write_json(plan_path, plan)
        rows.append({"batch": f"batch-{number}", "plan": binding(plan_path),
                     "aliases": len(proposal["aliases"])})
    manifest = {"schema": "aideal.thumbnailator-alias-validation-plans/v1",
                "status": "prepared_no_provider", "plans": rows, "model_calls": 0}
    write_json(output / "PACKAGE_MANIFEST.json", manifest)


if __name__ == "__main__":
    main()
