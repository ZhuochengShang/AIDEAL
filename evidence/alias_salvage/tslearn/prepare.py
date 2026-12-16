#!/usr/bin/env python3
"""Freeze the first current-bank tslearn alias validation plan."""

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
    args = parser.parse_args()
    study = args.study.expanduser().resolve(strict=True)
    harness_root = args.harness_root.expanduser().resolve(strict=True)
    output = args.output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(output)
    output.mkdir(parents=True)

    batch = study / ("ablation-2026-11-18/development/aliases-reviewed/"
                     "tslearn/collection/batch-0012")
    proposal_path = batch / "proposal.json"
    proposal = json.loads(proposal_path.read_text())
    source = Path(proposal["artifacts"]["alias"]["path"])
    harness = harness_root / "Validation0012.py"
    selected = study / ("remaining-repairs-2026-11-27/operator-packages/"
                        "tslearn-354-v2-venv1/review/selected_manifest.json")
    ledger = study / "review_snapshot/review/qualified-api/tslearn/ledger.json"
    commands = {
        "import_build": {
            "argv": [str(args.python), "-m", "py_compile", "{source}",
                     f"{{support}}/{harness.name}"],
            "cwd": "workspace", "marker": "",
        },
    }
    for check, mode, marker in (
        ("forwarding_equivalence", "forwarding", "AIDEAL_FORWARDING_PASS"),
        ("output_equivalence", "output", "AIDEAL_OUTPUT_PASS"),
        ("error_equivalence", "error", "AIDEAL_ERROR_PASS"),
        ("runtime_smoke", "smoke", "AIDEAL_SMOKE_PASS"),
    ):
        commands[check] = {
            "argv": [str(args.python), f"{{support}}/{harness.name}", mode, "{source}"],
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
        "support_files": [{"artifact": binding(harness), "target": harness.name}],
        "commands": commands,
        "timeout_seconds": 180,
        "model_calls": 0,
    }
    plan_path = output / "batch-0012.json"
    write_json(plan_path, plan)
    write_json(output / "PACKAGE_MANIFEST.json", {
        "schema": "aideal.tslearn-alias-validation-plans/v1",
        "status": "prepared_no_provider",
        "selected_targets": 354,
        "plans": [{"batch": "batch-0012", "plan": binding(plan_path),
                   "aliases": len(proposal["aliases"])}],
        "model_calls": 0,
    })
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
