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
from scripts.sedonadb.build_treatment_runtimes import bind, sha, tree_digest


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
            or set(value.get("runtimes", {})) !=
            {"baseline", "alias", "hint", "combined"}):
        raise ValueError("Changed or unsupported SedonaDB treatment build")
    for runtime in value["runtimes"].values():
        if (not all(verify_artifact(runtime[key]) for key in
                    ("wheel", "extension", "preflight"))
                or tree_digest(Path(runtime["site_packages"]))
                != runtime["site_packages_tree_sha256"]):
            raise ValueError("Built SedonaDB wheel tree changed")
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
    candidate = load(args.alias_candidate.resolve(strict=True))
    if (candidate.get("schema") != "aideal.registered-sql-alias-candidate/v1"
            or candidate.get("sha256") != build["alias_treatment_sha256"]
            or not all(verify_artifact(ref) for ref in candidate.get("artifacts", []))):
        raise ValueError("Alias candidate differs from the native build")
    plan = load(args.plan.resolve(strict=True))
    if (plan.get("schema") != "aideal.sedonadb_alias_control_plan.v1"
            or plan.get("split") != "development"
            or plan.get("held_out_evidence_included") is not False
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
    for variant, mode in (("baseline", "baseline"), ("alias", "treatment"),
                          ("combined", "treatment")):
        runtime = build["runtimes"][variant]
        request = {**request_base, "mode": mode}
        executions[variant] = invoke(
            args.python.resolve(strict=True), args.worker.resolve(strict=True),
            Path(runtime["site_packages"]), request, output / variant, args.timeout)
    baseline = executions["baseline"]["payload"]
    if any(not row["alias_absent"] for row in baseline["cases"]):
        raise ValueError("One treatment alias already exists in the baseline runtime")
    base_unrelated = {(row["target_function"], row["alias"]): row["unrelated"]
                      for row in baseline["cases"]}
    checks = []
    for variant in ("alias", "combined"):
        rows = executions[variant]["payload"]["cases"]
        for row in rows:
            key = row["target_function"], row["alias"]
            valid = bool(row["source_forwarding"] and row["output_equal"]
                         and row["error_equal"] and row["smoke"]
                         and row["unrelated"] == base_unrelated[key])
            checks.append({"runtime": variant, "target_function": key[0],
                           "alias": key[1], "forwarding": row["source_forwarding"],
                           "output_equal": row["output_equal"],
                           "error_equal": row["error_equal"],
                           "smoke": row["smoke"],
                           "unrelated_unchanged": row["unrelated"] == base_unrelated[key],
                           "valid": valid})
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
    print(json.dumps({"status": status, "checks": len(checks),
                      "validation": bind(output / "VALIDATION.json")}, indent=2))
    return 0 if status == "validated" else 1


if __name__ == "__main__":
    raise SystemExit(main())
