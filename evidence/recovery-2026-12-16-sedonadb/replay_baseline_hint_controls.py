"""Run the four recorded hint controls on an independently rebuilt Original wheel.

This development check works before the treatment wheels finish compiling.
Only the formal paired run can validate the embedded message. Run this file
with the pinned study release on PYTHONPATH and the study root as its argument.
"""
import argparse
import concurrent.futures
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from scripts.sedonadb import treatment_control_adapter as adapter
from workflow.native_hints import MARKER, _validation_inputs
from workflow.ablation import bind
from workflow.source_hint_controls import validate_source_hint_controls


def read(path):
    return json.loads(Path(path).read_bytes())


def paired_binary_check(study, variant, output):
    """Repeat the frozen negative-control plan with an identified candidate installation."""
    screen = study / "native-caller-screen"
    original_control = screen / "hint-negative-control-original-binary"
    plan_path = original_control / "negative-plan.json"
    context_path = original_control / "negative-checker-context.json"
    if (bind(plan_path)["sha256"] != "0594674497339efbcafbe90d7f8336bd65e1dffaedbdfd520e7306f6ed5d64ee"
            or bind(context_path)["sha256"] != "055a97a173d4f6a73140dc6cc7f7eac89648656897e77627603a12d5c34acc4f"):
        raise ValueError("Original paired-control inputs changed")
    plan, context = read(plan_path), read(context_path)
    build = screen / "isolated-wheel-builds/admission/build"
    proposal_path = build.parent / "candidates/hint-combined/proposal.json"
    source, = read(proposal_path)["sources"]
    for role, name in (("baseline", "baseline"), ("candidate", variant)):
        manifest = build / "runtime-identity" / (name + "-tree.json")
        preflight = build / "preflight" / (name + ".json")
        site = (build / "site-packages" / name).resolve(strict=True)
        tree, probe = read(manifest), read(preflight)
        expect = source["candidate" if name in ("hint", "combined") else "baseline"]
        if (not probe["ready"] or tree["root"] != str(site)
                or not Path(probe["extension"]["path"]).is_relative_to(site)
                or bind(build / "sources" / name / source["path"])["sha256"] != expect["sha256"]):
            raise ValueError(f"Wheel preflight or compiled source differs for {name}")
        context["runtimes"][role] = {"site_packages": str(site), "tree_sha256": tree["tree_sha256"]}
        context["artifacts"].extend([bind(manifest), bind(preflight)])
    output.mkdir(exist_ok=False)
    control = output / "checker-context.json"
    control.write_text(json.dumps(context, indent=2) + "\n")
    plan["adapter"]["artifacts"] = [ref for ref in plan["adapter"]["artifacts"]
                                    if ref["path"] != str(context_path)] + [bind(control)]
    for row in plan["controls"].values():
        row["checker_context"] = bind(control)
    plan_copy = output / "paired-plan.json"
    plan_copy.write_text(json.dumps(plan, indent=2) + "\n")
    os.environ.update(read(study / "wheel-geos/READY.json")["build_environment"])
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS"):
        os.environ.pop(key, None)
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    validate_source_hint_controls(proposal_path, plan_copy, output / "paired")
    proof = read(output / "paired/validation.json")
    checks = {row["role"]: row["valid"] for row in proof["checks"]}
    expected = {role: role != "trigger" or variant != "alias" for role in
                ("trigger", "corrected", "valid", "nearby_negative")}
    if checks != expected or len(proof["records"]) != 8:
        raise ValueError(f"The {variant} binary did not produce the expected paired results: {checks}")
    print(json.dumps({"variant": variant, "checks": checks, "native_executions": 8,
                      "provider_calls": 0, "validation": bind(output / "paired/validation.json")}))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--paired-variant", choices=("alias", "hint", "combined"),
                        help="Run all four controls against both the baseline and this built variant")
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
    if args.paired_variant:
        return paired_binary_check(study, args.paired_variant, args.output.resolve())
    admission = study / "native-caller-screen/s2-geos-matched-repair-policy/admission"
    build_path = study / "original-wheel-single-builder/BUILD.json"
    proof_path = build_path.with_name("COMPLETE.json")
    proposal_path = admission / "candidates/hint-combined/proposal.json"
    controls_path = admission / "controls/hint/hint-controls.json"
    build, proof = read(build_path), read(proof_path)
    if not proof["same_sql_registry_features_and_smoke_results"] or proof["wheel"] != build["wheel"]:
        raise ValueError("The rebuilt wheel must match the measured Original runtime")
    proposal, controls = read(proposal_path), read(controls_path)
    inputs = read(admission / "build/INPUTS.json")
    scripts = Path(adapter.__file__).resolve().parent
    native_runtime = {"site_packages": build["site_packages"],
                      "tree_sha256": build["site_packages_tree_sha256"]}
    context = {
        "schema_version": 1, "language": "sedonadb-wheel", "python": inputs["python"],
        "source_revision": inputs["source_revision"], "runtimes": {"baseline": native_runtime},
        "runtime_helper": bind(scripts / "sedona_runtime.py"),
        "scaffold": bind(scripts / "treatment_control_scaffold.py"),
        "scaffold_marker": "# AIDEAL_CONTROL_CODE", "timeout_s": 120,
        "allowed_candidate_sources": {},
        "artifacts": [build["extension"], bind(build_path), bind(proof_path),
                      bind(proposal_path), bind(controls_path)],
    }
    command = [inputs["python"]["path"], str(scripts / "treatment_control_adapter.py")]
    environment = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    environment.update(read(study / "wheel-geos/READY.json")["build_environment"])
    for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
        environment.pop(name, None)
    with tempfile.TemporaryDirectory(prefix="sedonadb-original-controls-") as temp:
        scratch = Path(temp)
        context_path = scratch / "context.json"
        context_path.write_text(json.dumps(context))
        plan = {"schema_version": 1, "split": "development",
                "adapter": {"command": command, "timeout_s": 120,
                            "artifacts": [bind(Path(command[1]))]},
                "controls": {key: {**value, "checker_context": bind(context_path)}
                             for key, value in controls["controls"].items()}}
        _, requests = _validation_inputs(proposal, plan)
        def execute(item):
            hint, role, variant, request = item
            assert variant == "baseline"
            directory = scratch / hint["evidence_id"] / role
            directory.mkdir(parents=True)
            proc = subprocess.run(command, input=json.dumps(request), text=True,
                                  cwd=directory, env=environment, capture_output=True,
                                  timeout=150, check=True)
            payload = json.loads(proc.stdout)
            expected_pass = role in {"corrected", "valid"}
            ok = (payload["returncode"] == 0) == expected_pass
            ok &= all(payload[key] == expected_pass for key in
                      ("execution_pass", "oracle_pass", "target_reached"))
            ok &= (not payload["timed_out"] and MARKER not in payload["public_feedback"]
                   and payload["request_sha256"] == adapter.digest(request))
            near = controls["controls"][hint["evidence_id"]]["nearby_locality"]
            if expected_pass:
                ok &= not payload["error_type"] and bool(payload["result_sha256"])
            else:
                prefix = "trigger" if role == "trigger" else "nearby"
                ok &= (payload["error_type"] == near[prefix + "_error_type"]
                       and payload["error_message"] == near[prefix + "_error_message"])
                if role == "trigger":
                    ok &= payload["error_message"] == hint["original_message"]
            return {"case_id": hint["evidence_id"], "role": role, "matches_expected": bool(ok),
                    "code_sha256": hashlib.sha256(request["code"].encode()).hexdigest(),
                    "returncode": payload["returncode"], "error": payload["error_message"],
                    "result_sha256": payload["result_sha256"],
                    "output": (directory / "result.txt").read_text() if expected_pass and
                    (directory / "result.txt").is_file() else ""}

        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            rows = list(pool.map(execute, (item for item in requests if item[2] == "baseline")))
    passed = bool(rows) and all(row["matches_expected"] for row in rows)
    with args.output.open("x") as out:
        json.dump({"scope": "development_original_only", "wheel": build["wheel"],
                   "proposal": bind(proposal_path), "controls": bind(controls_path),
                   "provider_calls": 0, "audience_trials": 0, "passed": passed,
                   "records": rows}, out, indent=2)
        out.write("\n")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
