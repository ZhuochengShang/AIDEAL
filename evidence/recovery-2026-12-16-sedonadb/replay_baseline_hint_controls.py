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


def read(path):
    return json.loads(Path(path).read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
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
