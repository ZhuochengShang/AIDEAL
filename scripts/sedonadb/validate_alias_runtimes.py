#!/usr/bin/env python3
"""Validate SedonaDB SQL aliases in alias-only and combined wheel runtimes."""
from __future__ import annotations

from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time

from workflow.ablation import digest, load, verify_artifact
from scripts.sedonadb.build_treatment_runtimes import bind, sha, tree_digest, _git
from scripts.sedonadb.python_entrypoint import (
    describe_python_entrypoint,
    python_entrypoint_path,
    verify_python_entrypoint,
)


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def invoke(python: Path, worker: Path, site: Path, request: dict,
           directory: Path, timeout: int) -> dict:
    directory.mkdir(parents=True, exist_ok=False)
    atomic_json(directory / "request.json", request)
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env["PYTHONPATH"] = os.pathsep.join((str(site), str(worker.parent)))
    started = time.monotonic()
    completed = subprocess.run(
        [str(python), str(worker)], input=json.dumps(request), text=True,
        capture_output=True, env=env, cwd=directory, timeout=timeout,
        check=False,
    )
    (directory / "stdout.txt").write_text(completed.stdout)
    (directory / "stderr.txt").write_text(completed.stderr)
    process = {"returncode": completed.returncode,
               "seconds": time.monotonic() - started}
    atomic_json(directory / "process.json", process)
    if completed.returncode:
        raise RuntimeError(completed.stderr)
    try:
        payload = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("SQL alias worker did not return one JSON payload") from exc
    return {"payload": payload, "request": bind(directory / "request.json"),
            "process": bind(directory / "process.json"),
            "stdout": bind(directory / "stdout.txt"),
            "stderr": bind(directory / "stderr.txt")}


def open_build(path: Path) -> dict:
    path = path.resolve(strict=True)
    value = load(path)
    if (value.get("schema") != "aideal.sedonadb_treatment_build.v1"
            or value.get("status") != "built_unvalidated"
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not set(value.get("available_factors", [])) <= {"alias", "hint"}
            or not value.get("available_factors")
            or len(value["available_factors"]) != len(set(value["available_factors"]))):
        raise ValueError("Changed or unsupported SedonaDB treatment build")
    factors = set(value["available_factors"])
    expected_runtimes = {"baseline"}
    if "alias" in factors:
        expected_runtimes.add("alias")
    if "hint" in factors:
        expected_runtimes.add("hint")
    if factors == {"alias", "hint"}:
        expected_runtimes.add("combined")
    if (set(value.get("runtimes", {})) != expected_runtimes
            or set(value.get("sources", {})) != expected_runtimes
            or set(value.get("commands", {})) != expected_runtimes):
        raise ValueError("SedonaDB build contains unjustified treatment runtimes")
    inputs = load(value["inputs"]["path"])
    if (bind(value["inputs"]["path"]) != value["inputs"]
            or inputs.get("schema") != "aideal.sedonadb_treatment_build_inputs.v2"
            or inputs.get("sha256") != digest(
                {key: item for key, item in inputs.items() if key != "sha256"})
            or inputs.get("source_revision") != value.get("source_revision")
            or set(inputs.get("available_factors", [])) != factors
            or inputs.get("baseline_policy") != "compile_from_pinned_worktree"
            or inputs.get("alias_candidate") != value.get("alias_candidate")
            or inputs.get("hint_proposal") != value.get("hint_proposal")):
        raise ValueError("SedonaDB treatment build inputs changed")
    verify_python_entrypoint(inputs.get("python"))
    if not verify_artifact(inputs.get("python_entrypoint_helper", {})):
        raise ValueError("Python entrypoint verifier changed after treatment build")
    cache = inputs.get("build_cache_policy", {})
    expected_cache = str((path.parent / "cargo-target/shared").resolve())
    if cache != {
            "kind": "shared_cargo_target_sequential_builds",
            "path": expected_cache,
            "wheel_outputs_isolated": True,
            "site_packages_isolated": True,
    }:
        raise ValueError("SedonaDB build does not bind the shared Cargo cache policy")
    if (("alias" in factors) != bool(value.get("alias_candidate"))
            or ("alias" in factors) != bool(value.get("alias_map"))
            or ("alias" in factors) != bool(value.get("alias_interfaces"))
            or ("alias" in factors) != bool(value.get("alias_treatment_sha256"))
            or ("hint" in factors) != bool(value.get("hint_proposal"))
            or ("hint" in factors) != bool(value.get("hint_treatment_sha256"))):
        raise ValueError("SedonaDB treatment factors do not match their artifacts")
    for name, source in value.get("sources", {}).items():
        root = Path(source["root"]).resolve(strict=True)
        if (_git(root, "rev-parse", "HEAD").strip() != value["source_revision"]
                or {line[3:] for line in _git(
                    root, "status", "--porcelain=v1", "--untracked-files=all").splitlines()}
                != set(source["modified_files"])
                or any(sha(root / path) != expected
                       for path, expected in source["modified_files"].items())):
            raise ValueError("Built SedonaDB source worktree changed: " + name)
    for runtime in value["runtimes"].values():
        if (not all(verify_artifact(runtime[key]) for key in
                    ("wheel", "extension", "preflight", "site_packages_tree_manifest"))
                or tree_digest(Path(runtime["site_packages"]))
                != runtime["site_packages_tree_sha256"]):
            raise ValueError("Built SedonaDB wheel tree changed")
        tree = load(runtime["site_packages_tree_manifest"]["path"])
        rows = tree.get("files", [])
        keys = [row.get("path") for row in rows if isinstance(row, dict)]
        if (tree.get("schema") != "aideal.runtime_tree.v1"
                or tree.get("root") != runtime["site_packages"]
                or tree.get("tree_sha256") != runtime["site_packages_tree_sha256"]
                or len(keys) != len(rows) or len(set(keys)) != len(keys)
                or any(not isinstance(name, str) or not name
                       or Path(name).is_absolute() or ".." in Path(name).parts
                       or not isinstance(row.get("sha256"), str)
                       for name, row in zip(keys, rows))
                or digest([[row["path"], row["sha256"]] for row in rows])
                != tree["tree_sha256"]):
            raise ValueError("SedonaDB runtime tree manifest changed")
    return value


def _rows(payload: dict, expected: set[tuple[str, str]], mode: str) -> dict:
    if (payload.get("schema") != "aideal.sedonadb_alias_control_payload.v1"
            or payload.get("mode") != mode or not isinstance(payload.get("cases"), list)):
        raise ValueError("Changed SQL alias control payload")
    keyed = {}
    for row in payload["cases"]:
        key = row.get("target_function"), row.get("alias")
        if key in keyed or key not in expected:
            raise ValueError("Alias control has duplicate or unexpected coverage")
        keyed[key] = row
    if set(keyed) != expected:
        raise ValueError("Alias control coverage is incomplete")
    return keyed


def calculate_checks(candidate: dict, baseline_payload: dict,
                     treatment_payloads: dict[str, dict]) -> list[dict]:
    proposed = {(row["target_function"], row["name"]) for row in candidate["aliases"]}
    if len(proposed) != len(candidate["aliases"]):
        raise ValueError("Alias candidate contains duplicate target/name pairs")
    proofs = {(row["target_function"], alias)
              for row in candidate["proofs"] for alias in row["aliases"]}
    if proofs != proposed:
        raise ValueError("Alias source-forwarding proof coverage changed")
    baseline = _rows(baseline_payload, proposed, "baseline")
    if any(not row["alias_absent"] or not row["canonical_output"].get("ok")
           or row["canonical_error"].get("ok") for row in baseline.values()):
        raise ValueError("Baseline alias absence/canonical controls did not hold")
    checks = []
    for variant in sorted(treatment_payloads):
        rows = _rows(treatment_payloads[variant], proposed, "treatment")
        for key in sorted(proposed):
            base, row = baseline[key], rows[key]
            canonical_unchanged = (
                row["canonical_output"] == base["canonical_output"]
                and row["canonical_error"] == base["canonical_error"])
            unrelated_unchanged = row["unrelated"] == base["unrelated"]
            valid = bool(row["source_forwarding"] and row["output_equal"]
                         and row["error_equal"] and row["smoke"]
                         and canonical_unchanged and unrelated_unchanged)
            checks.append({
                "runtime": variant, "target_function": key[0], "alias": key[1],
                "forwarding": row["source_forwarding"],
                "output_equal": row["output_equal"],
                "error_equal": row["error_equal"], "smoke": row["smoke"],
                "canonical_unchanged_from_baseline": canonical_unchanged,
                "unrelated_unchanged": unrelated_unchanged, "valid": valid,
            })
    return checks


def verify_alias_static_evidence(value: dict, candidate_path: Path) -> tuple[dict, dict]:
    """Verify the candidate, control plan, worker, and all bound development evidence."""
    candidate_path = Path(candidate_path).resolve(strict=True)
    candidate = load(candidate_path)
    if (candidate.get("schema") != "aideal.registered-sql-alias-candidate/v1"
            or candidate.get("status") != "unvalidated"
            or candidate.get("sha256") != digest(
                {key: item for key, item in candidate.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in candidate.get("artifacts", []))):
        raise ValueError("Alias validation candidate changed")
    for key in ("plan", "worker"):
        ref = value.get(key, {})
        if (not isinstance(ref, dict) or set(ref) != {"path", "sha256"}
                or bind(ref.get("path", "")) != ref):
            raise ValueError("Alias validation plan or worker changed")
    plan = load(value["plan"]["path"])
    if (plan.get("schema") != "aideal.sedonadb_alias_control_plan.v1"
            or plan.get("split") != "development"
            or plan.get("held_out_evidence_included") is not False
            or plan.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or plan.get("causal_scope") != "adaptive_same_bank"
            or plan.get("fresh_evaluation_required") is not True
            or plan.get("sha256") != digest(
                {key: item for key, item in plan.items() if key != "sha256"})
            or not isinstance(plan.get("cases"), list) or not plan["cases"]
            or not all(verify_artifact(ref)
                       for rows in plan.get("evidence", {}).values()
                       for ref in rows.values())
            or not all(verify_artifact(plan.get(key, {}))
                       for key in ("candidate", "ledger", "selected_manifest"))
            or not all(verify_artifact(ref)
                       for ref in plan.get("development_results", []))):
        raise ValueError("Alias validation control plan changed")
    plan_candidate = plan["candidate"]
    if (plan_candidate.get("path") != str(candidate_path)
            or plan_candidate.get("sha256") != bind(candidate_path)["sha256"]):
        raise ValueError("Alias control plan belongs to another candidate")
    return candidate, plan


def verify_alias_validation(path: Path, build_path: Path, candidate_path: Path) -> dict:
    """Replay saved alias controls, coverage, and baseline comparisons."""
    path, build_path, candidate_path = (Path(item).resolve(strict=True)
                                        for item in (path, build_path, candidate_path))
    value = load(path)
    if (value.get("schema") != "aideal.sedonadb_alias_runtime_validation.v1"
            or value.get("status") != "validated"
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or value.get("build") != bind(build_path)
            or value.get("candidate") != bind(candidate_path)):
        raise ValueError("Changed or incomplete SQL alias validation")
    build = open_build(build_path)
    treatment_variants = [name for name in ("alias", "combined")
                          if name in build["runtimes"]]
    expected_executions = {"baseline", *treatment_variants}
    if not treatment_variants or set(value.get("executions", {})) != expected_executions:
        raise ValueError("Changed or incomplete SQL alias validation")
    candidate, plan = verify_alias_static_evidence(value, candidate_path)
    proposed = {(row["target_function"], row["name"]) for row in candidate["aliases"]}
    planned = {(row["target_function"], row["alias"]) for row in plan["cases"]}
    if proposed != planned or len(planned) != len(plan["cases"]):
        raise ValueError("Saved alias plan coverage differs from candidate")
    payloads = {}
    for variant, execution in value["executions"].items():
        for ref in execution.values():
            if sha(Path(ref["path"])) != ref["sha256"]:
                raise ValueError("Alias validation execution artifact changed")
        request = load(execution["request"]["path"])
        expected_request = {
            "schema": "aideal.sedonadb_alias_control_request.v1",
            "cases": plan["cases"],
            "mode": "baseline" if variant == "baseline" else "treatment",
        }
        if request != expected_request:
            raise ValueError("Alias validation request changed")
        payloads[variant] = json.loads(Path(execution["stdout"]["path"]).read_text())
    checks = calculate_checks(candidate, payloads["baseline"],
                              {name: payloads[name] for name in treatment_variants})
    if checks != value.get("checks") or not all(row["valid"] for row in checks):
        raise ValueError("Alias validation verdict does not replay")
    return value


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--alias-candidate", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--worker", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new alias-validation output directory")
    build = open_build(args.build)
    build_inputs = load(build["inputs"]["path"])
    python = describe_python_entrypoint(args.python)
    if python != build_inputs["python"]:
        raise ValueError("Alias validation Python differs from the treatment build")
    candidate = load(args.alias_candidate.resolve(strict=True))
    if (candidate.get("schema") != "aideal.registered-sql-alias-candidate/v1"
            or candidate.get("sha256") != build["alias_treatment_sha256"]
            or not all(verify_artifact(ref) for ref in candidate.get("artifacts", []))):
        raise ValueError("Alias candidate differs from the native build")
    plan = load(args.plan.resolve(strict=True))
    if (plan.get("schema") != "aideal.sedonadb_alias_control_plan.v1"
            or plan.get("split") != "development"
            or plan.get("held_out_evidence_included") is not False
            or plan.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or plan.get("causal_scope") != "adaptive_same_bank"
            or plan.get("fresh_evaluation_required") is not True
            or plan.get("sha256") != digest(
                {key: item for key, item in plan.items() if key != "sha256"})
            or not isinstance(plan.get("cases"), list) or not plan["cases"]
            or not all(verify_artifact(ref) for rows in plan.get("evidence", {}).values()
                       for ref in rows.values())):
        raise ValueError("Invalid SQL alias control plan")
    proposed = {(row["target_function"], row["name"]) for row in candidate["aliases"]}
    planned = {(row.get("target_function"), row.get("alias")) for row in plan["cases"]}
    if planned != proposed or len(planned) != len(plan["cases"]):
        raise ValueError("Control plan must cover every proposed alias exactly once")
    proof = {(row["target_function"], alias)
             for row in candidate["proofs"] for alias in row["aliases"]}
    if proof != proposed:
        raise ValueError("Alias source proof does not cover the planned aliases")
    output.mkdir(parents=True)
    request_base = {"schema": "aideal.sedonadb_alias_control_request.v1",
                    "cases": plan["cases"]}
    executions = {}
    treatment_variants = [name for name in ("alias", "combined")
                          if name in build["runtimes"]]
    if not treatment_variants:
        raise ValueError("Alias validation requires an alias runtime")
    for variant, mode in [("baseline", "baseline"), *[
            (name, "treatment") for name in treatment_variants]]:
        runtime = build["runtimes"][variant]
        request = {**request_base, "mode": mode}
        executions[variant] = invoke(
            python_entrypoint_path(python), args.worker.resolve(strict=True),
            Path(runtime["site_packages"]), request, output / variant, args.timeout)
    checks = calculate_checks(
        candidate, executions["baseline"]["payload"],
        {name: executions[name]["payload"] for name in treatment_variants})
    status = "validated" if checks and all(row["valid"] for row in checks) else "rejected"
    receipt = {
        "schema": "aideal.sedonadb_alias_runtime_validation.v1",
        "status": status, "build": bind(args.build),
        "candidate": bind(args.alias_candidate), "plan": bind(args.plan),
        "worker": bind(args.worker), "checks": checks,
        "executions": {name: {key: row[key] for key in
                               ("request", "process", "stdout", "stderr")}
                       for name, row in executions.items()},
        "provider_calls": 0, "evaluation_trials": 0,
    }
    receipt["sha256"] = digest(receipt)
    atomic_json(output / "VALIDATION.json", receipt)
    verify_alias_validation(output / "VALIDATION.json", args.build,
                            args.alias_candidate)
    print(json.dumps({"status": status, "checks": len(checks),
                      "validation": bind(output / "VALIDATION.json")}, indent=2))
    return 0 if status == "validated" else 1


if __name__ == "__main__":
    raise SystemExit(main())
