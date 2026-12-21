#!/usr/bin/env python3
"""Record reviewed prior-R0 evidence as adaptive same-bank development input."""
from argparse import ArgumentParser
import json
from pathlib import Path

from workflow.ablation import bind, seal_record
from workflow.execution import atomic_json
from scripts.sedonadb.freeze_treatment_conditions import selected_ids


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, action="append", required=True)
    parser.add_argument("--selected-manifest", type=Path, required=True)
    parser.add_argument("--human-decision-reference", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.human_decision_reference.strip():
        raise ValueError("A reviewed split needs a nonempty decision reference")
    selected = args.selected_manifest.resolve(strict=True)
    if len(selected_ids(selected)) != 217:
        raise ValueError("Development split must use the exact 217-API bank")
    results = [bind(path.resolve(strict=True)) for path in args.result]
    if len(results) != 2 or len({ref["path"] for ref in results}) != 2:
        raise ValueError("Record the exact Original and D1 R0 result files once each")
    value = seal_record({
        "schema": "aideal.sedonadb_development_split.v1", "status": "reviewed",
        "evidence_relation": "adaptive_same_api_bank_prior_r0",
        "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
        "held_out_evidence_included": False,
        "human_decision_reference": args.human_decision_reference.strip(),
        "selected_manifest": bind(selected), "results": results,
        "reporting_note": (
            "Prior R0 outcomes from the same API bank develop and validate treatments. "
            "All treatment conditions require fresh audience programs; results are an "
            "adaptive same-bank comparison, not a task-held-out causal estimate."),
    })
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new development-split output path")
    atomic_json(output, value)
    print(json.dumps({"status": "reviewed", "split": str(output)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
