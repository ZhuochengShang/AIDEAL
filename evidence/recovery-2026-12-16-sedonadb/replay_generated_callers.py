"""Replay model-authored corrections against the Original SedonaDB wheel.

Run from the evaluation checkout with a development authoring plan and its
measured SedonaDB Python interpreter. Output goes to a fresh JSON file.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from scripts.sedonadb import sedona_runtime
from scripts.sedonadb.prepare_treatment_controls import check_corrected_caller


def load(path):
    return Path(path).read_bytes()


def replay(proposal, target, runtime, helper):
    if proposal["decision"] == "unsupported":
        return {"status": "unsupported", "reason": proposal["reason"]}
    code = proposal["corrected_program"]
    result = {"action": proposal["action"], "caller_sha256": hashlib.sha256(code.encode()).hexdigest()}
    try:
        check_corrected_caller({"action": proposal["action"], "corrected_code": code})
        # The trusted connection observes execution and materialization of the named target.
        setup = ("from sedona_runtime import TrackedContext\n"
                 f"connection = TrackedContext({target.removeprefix('sql:')!r})\nsd = connection\n")
        environment = dict(os.environ, PYTHONPATH=str(helper), PYTHONDONTWRITEBYTECODE="1")
        for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
            environment.pop(name, None)
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "caller.py"
            script.write_text(setup + code + "\nconnection.verify()\n")
            run = subprocess.run([runtime, "-B", script], cwd=tmp, env=environment,
                                 text=True, capture_output=True, timeout=60)
        passed = run.returncode == 0 and any(
            line.startswith(f"__CHECK__ {target} ") for line in run.stdout.splitlines())
        result.update(status="pass" if passed else "fail", stdout=run.stdout.strip()[-800:],
                      diagnostic=run.stderr.strip().splitlines()[-1:])
    except (ValueError, subprocess.TimeoutExpired) as exc:
        result.update(status="fail", diagnostic=[str(exc)])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--authoring-plan", type=Path, required=True)
    parser.add_argument("--runtime-python", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    helper = Path(sedona_runtime.__file__).resolve().parent
    records = []
    for job in json.loads(load(args.authoring_plan))["hints"]:
        package = json.loads(load(job["readiness"]["path"]))
        targets = {c["case_id"]: c["requested_target"]["api_id"] for c in package["candidates"]}
        receipt = Path(job["output"]) / "AUTHORING.json"
        proposals = json.loads(load(receipt.parent / "validated_proposals.json"))["proposals"]
        for proposal in proposals:
            case = proposal["case_id"]
            records.append({"case": case, "target": targets[case], "decision": proposal["decision"],
                            "receipt_sha256": hashlib.sha256(load(receipt)).hexdigest(),
                            **replay(proposal, targets[case], args.runtime_python, helper)})
    with args.output.open("x") as stream:
        json.dump({"records": records, "model_calls_this_check": 0, "audience_trials": 0},
                  stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
