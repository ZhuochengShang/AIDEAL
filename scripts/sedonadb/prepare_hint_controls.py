#!/usr/bin/env python3
"""Freeze paired-control plans for every available hint-bearing runtime."""
from __future__ import annotations

from argparse import ArgumentParser
import json
import os
from pathlib import Path

from workflow.ablation import bind, digest, load, verify_artifact
from scripts.sedonadb.build_treatment_runtimes import bind as bind_build_file, tree_digest
from scripts.sedonadb.python_entrypoint import (
    describe_python_entrypoint,
    python_entrypoint_artifacts,
    python_entrypoint_path,
    verify_python_entrypoint,
)
from scripts.sedonadb.validate_alias_runtimes import open_build


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def verified_entrypoint_helpers(build_ref: dict, current_path: Path) -> list[dict]:
    """Bind both copies when validation moves to a release with the same verifier."""
    built_path = Path(build_ref["path"])
    current = bind(current_path)
    if bind_build_file(built_path) != build_ref or current["sha256"] != build_ref["sha256"]:
        raise ValueError("Python entrypoint verifier differs from the treatment build")
    return [current] if current["path"] == str(built_path) else [current, bind(built_path)]


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--proposal", type=Path, required=True)
    parser.add_argument("--independent-controls", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--runtime-helper", type=Path, required=True)
    parser.add_argument("--scaffold", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new SedonaDB hint-control package directory")
    build = open_build(args.build)
    build_inputs = load(build["inputs"]["path"])
    python = describe_python_entrypoint(args.python)
    if python != build_inputs["python"]:
        raise ValueError("Hint-control Python differs from the treatment build")
    helpers = verified_entrypoint_helpers(build_inputs["python_entrypoint_helper"],
                                          Path(__file__).with_name("python_entrypoint.py"))
    proposal = load(args.proposal.resolve(strict=True))
    if (proposal.get("schema_version") != 2 or proposal.get("status") != "unvalidated"
            or proposal.get("sha256") != build["hint_treatment_sha256"]
            or not all(verify_artifact(ref) for ref in proposal.get("artifacts", []))):
        raise ValueError("Hint proposal differs from the built native wheel")
    controls = load(args.independent_controls.resolve(strict=True))
    if (controls.get("schema") != "aideal.sedonadb_hint_independent_controls.v1"
            or controls.get("split") != "development"
            or controls.get("held_out_evidence_included") is not False
            or controls.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or controls.get("causal_scope") != "adaptive_same_bank"
            or controls.get("fresh_evaluation_required") is not True
            or controls.get("sha256") != digest(
                {key: item for key, item in controls.items() if key != "sha256"})
            or set(controls.get("controls", {}))
            != {row["evidence_id"] for row in proposal["hints"]}
            or not all(verify_artifact(row.get(key, {}))
                       for row in controls.get("controls", {}).values()
                       for key in ("valid_code", "nearby_code"))):
        raise ValueError("Independent controls must cover every source hint exactly once")
    output.mkdir(parents=True)
    candidate_sources = {row["path"]: row["candidate"] for row in proposal["sources"]}
    common_artifacts = [
        bind(args.build), bind(args.proposal), bind(args.independent_controls),
        *python_entrypoint_artifacts(python), *helpers,
        bind(args.adapter.resolve(strict=True)),
        bind(args.runtime_helper.resolve(strict=True)), bind(args.scaffold.resolve(strict=True)),
    ]
    plans = {}
    plan_variants = [("hint", "baseline", "hint")]
    if "combined" in build["runtimes"]:
        plan_variants.append(("combined", "alias", "combined"))
    for label, baseline_name, candidate_name in plan_variants:
        context_path = output / f"{label}-checker-context.json"
        runtime_values = {}
        for role, name in (("baseline", baseline_name), ("candidate", candidate_name)):
            runtime = build["runtimes"][name]
            site = Path(runtime["site_packages"])
            if tree_digest(site) != runtime["site_packages_tree_sha256"]:
                raise ValueError("Built SedonaDB wheel tree changed")
            runtime_values[role] = {
                "site_packages": str(site.resolve(strict=True)),
                "tree_sha256": runtime["site_packages_tree_sha256"],
            }
        context = {
            "schema_version": 1, "language": "sedonadb-wheel",
            "python": verify_python_entrypoint(python),
            "source_revision": build["source_revision"],
            "runtimes": runtime_values,
            "runtime_helper": bind(args.runtime_helper.resolve(strict=True)),
            "scaffold": bind(args.scaffold.resolve(strict=True)),
            "scaffold_marker": "# AIDEAL_CONTROL_CODE",
            "timeout_s": args.timeout,
            "allowed_candidate_sources": candidate_sources,
            "artifacts": [
                *common_artifacts,
                *[runtime[key] for name in (baseline_name, candidate_name)
                  for runtime in (build["runtimes"][name],)
                  for key in ("wheel", "extension", "preflight")],
            ],
        }
        atomic_json(context_path, context)
        plan_controls = {}
        for hint in proposal["hints"]:
            row = controls["controls"][hint["evidence_id"]]
            if set(row) != {"valid_code", "nearby_code", "nearby_locality"}:
                raise ValueError(
                    "Independent hint control needs bound programs and locality")
            locality = row["nearby_locality"]
            if (not isinstance(locality, dict)
                    or locality.get("scope") !=
                    "same_api_native_runtime_different_diagnostic"
                    or not isinstance(locality.get("api_id"), str)
                    or not locality["api_id"].startswith("sql:")
                    or locality.get("trigger_error_type") !=
                    "sedonadb._lib.SedonaError"
                    or locality.get("nearby_error_type") !=
                    "sedonadb._lib.SedonaError"
                    or not locality.get("trigger_error_message")
                    or not locality.get("nearby_error_message")
                    or locality["trigger_error_message"] ==
                    locality["nearby_error_message"]):
                raise ValueError("Nearby-negative locality is missing exact native evidence")
            valid, nearby = Path(row["valid_code"]["path"]).resolve(strict=True), \
                Path(row["nearby_code"]["path"]).resolve(strict=True)
            if not valid.is_file() or not nearby.is_file() or valid.read_text() == nearby.read_text():
                raise ValueError("Hint controls must be two distinct program files")
            plan_controls[hint["evidence_id"]] = {
                "valid_code": bind(valid), "nearby_code": bind(nearby),
                "checker_context": bind(context_path),
                "nearby_locality": locality,
            }
        plan = {
            "schema_version": 1, "split": "development",
            "adapter": {
                "command": [str(python_entrypoint_path(python)),
                            str(args.adapter.resolve(strict=True))],
                "timeout_s": args.timeout,
                "artifacts": [*python_entrypoint_artifacts(python),
                              bind(args.adapter.resolve(strict=True)),
                              bind(context_path), *common_artifacts],
            },
            "controls": plan_controls,
        }
        plan_path = output / f"{label}-plan.json"
        atomic_json(plan_path, plan)
        plans[label] = bind(plan_path)
    package = {
        "schema": "aideal.sedonadb_hint_control_plans.v1",
        "status": "prepared_not_executed", "build": bind(args.build),
        "proposal": bind(args.proposal), "plans": plans,
        "provider_calls": 0, "evaluation_trials": 0,
    }
    package["sha256"] = digest(package)
    atomic_json(output / "PLANS.json", package)
    print(json.dumps({"status": package["status"], "plans": plans}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
