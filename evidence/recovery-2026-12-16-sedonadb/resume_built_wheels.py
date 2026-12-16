"""Validate the existing four wheels and start the matched audience after admission."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from scripts.sedonadb.build_treatment_runtimes import bind, build_cache_policy
from scripts.sedonadb.prepare_hint_controls import verified_entrypoint_helpers
from scripts.sedonadb.run_treatment_admission import validate_built_treatments
from scripts.sedonadb.run_treatment_evaluation_controller import load_plan, verify_admission
from scripts.sedonadb.python_entrypoint import verify_python_entrypoint
from workflow.execution import atomic_json

PLAN = "3ef53709c69122bfd8ca2c59b0d9e071d46d1f00c1931d91e1abd5f94b21b549"
INPUTS = "d6c0e27fd0bff8ec49ded6391f77c8fe4b4f5e4472934bd25ca682180a69bf01"
READY = "d58bc5b33302c9074a2480e8b1eb70d79c57fd438f41a5b5adebd2de2a65c87f"
TOOLS = "a30af236368437d3571aa358ca94175c88ff77abdb8e0c6ef5d35410d5e3476a"


def read(path):
    return json.loads(path.read_bytes())


def checked(ref):
    path = Path(ref["path"])
    if bind(path)["sha256"] != ref["sha256"]:
        raise ValueError(f"Changed study evidence at {path}")
    return path


def frozen(path, expected):
    checked({"path": str(path), "sha256": expected})
    return read(path)


def after_old_driver(old):
    """Start only after the prior driver stops for its obsolete cache-policy check."""
    while not (old / "admission-status.json").exists():
        time.sleep(30)
    if (read(old / "admission-status.json")["returncode"] == 0
            or (old / "admission/COMPLETE.json").exists()
            or (old / "evaluation-results").exists()
            or (old / "evaluation-controller/STATE.json").exists()):
        raise ValueError("Prior driver advanced or is eligible to start an audience")
    step = read(old / "admission/steps/01-build.json")
    if step["returncode"] != 0:
        raise ValueError("Wheel build failed; inspect the build receipt")
    failure = read(old / "admission/steps/02-alias-validation.json")
    if (failure["returncode"] == 0 or failure["stderr"].strip().splitlines()[-1]
            != "ValueError: SedonaDB build does not bind the shared Cargo cache policy"):
        raise ValueError("Prior admission stopped for another reason")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    args = parser.parse_args()
    old = args.previous.resolve(strict=True)
    release = Path(__file__).resolve().parents[2]
    root = old.parent / "validated-isolated-wheels"
    # Exclusive creation also prevents a duplicate audience or a post-crash silent replay.
    root.mkdir(exist_ok=False)
    def status(stage):
        atomic_json(root / "STATE.json", {"stage": stage, "time_unix": time.time()})
    try:
        status("verifying_inputs")
        old_file = old / "evaluation-plan.json"
        plan = frozen(old_file, PLAN)
        old_release = Path(plan["release_root"])
        for name, ref in plan["release_files"].items():
            fresh = bind(release / checked(ref).relative_to(old_release))
            if (fresh["sha256"] != ref["sha256"]) != (name in {
                    "build_treatment_runtimes", "validate_alias_runtimes"}):
                raise ValueError(f"Unexpected release change for {name}")
            plan["release_files"][name] = fresh
        plan.update(release_root=str(release), controller_root=str(root / "evaluation-controller"),
                    admission_complete=str(root / "admission/COMPLETE.json"),
                    base_specs_root=str(root / "base-specs"), package=str(root / "evaluation-package"),
                    output_root=str(root / "evaluation-results"))
        plan_file = root / "evaluation-plan.json"
        atomic_json(plan_file, plan)
        load_plan(plan_file)
        base = old / "admission"
        inputs_path = base / "build/INPUTS.json"
        inputs = frozen(inputs_path, INPUTS)
        runtime = Path(verify_python_entrypoint(inputs["python"])["path"])
        if inputs["build_cache_policy"] != build_cache_policy(inputs_path.parent):
            raise ValueError("Wheel build did not use the expected isolated directories")
        helpers = verified_entrypoint_helpers(inputs["python_entrypoint_helper"],
                                                release / "scripts/sedonadb/python_entrypoint.py")
        ready = frozen(old.parent / "READY.json", READY)
        tools = frozen(old.parent / "vendored-s2-matched-repair-policy/toolchain.json", TOOLS)
        original_ref = tools["original_runtime"]
        charged = [checked(ref) for ref in ready["authoring_cost_receipts"]]
        if len(set(charged)) != 5:
            raise ValueError("Expected five separate authoring receipts")
        geos = read(checked(tools["geos"]))
        for ref in geos["libraries"].values():
            checked(ref)
        os.environ.update(geos["build_environment"])
        for name in ("GOOGLE_API_KEY", "GEMINI_API_KEY"):
            os.environ.pop(name, None)
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
        os.environ["PYTHONPATH"] = os.pathsep.join((str(release), str(release / "vendor/aideal_engine/src")))
        alias_plan = base / "controls/alias/alias-plan.json"
        hint_controls = base / "controls/hint/hint-controls.json"
        previous_refs = [bind(p) for p in (old_file, inputs_path, alias_plan, hint_controls)]
        atomic_json(root / "HANDOFF.json", {"previous": previous_refs,
                    "plan": bind(plan_file), "verifier_files": helpers,
                    "authoring": [bind(path) for path in charged]})
        status("waiting_for_four_wheels_and_prior_driver_exit")
        after_old_driver(old)
        for ref in previous_refs:
            checked(ref)
        status("validating_wheels_and_sql_controls")
        validate_built_treatments(
            base / "build/BUILD.json", runtime, alias_plan, hint_controls,
            checked(ready["development_ledger"]), checked(plan["selected_manifest"]),
            root / "admission")
        complete = Path(plan["admission_complete"])
        verify_admission(complete, read(complete))
        baseline = base / "build/preflight/baseline.json"
        original, rebuilt = read(checked(original_ref)), read(baseline)
        for key in ("features", "scalar_names", "aggregate_names", "operator_smokes"):
            if key not in original or original[key] != rebuilt[key]:
                raise ValueError(f"Rebuilt baseline differs on {key}")
        atomic_json(root / "BASELINE_COMPARISON.json", {"rebuilt": bind(baseline), "original": original_ref})
        python = plan["controller_python"]["path"]
        def execute(stage, module, args):
            status(stage)
            start = time.monotonic()
            with (root / (stage + ".log")).open("x") as log:
                process = subprocess.run([python, "-Bu", "-m", module, *map(str, args)],
                                         cwd=release, stdout=log, stderr=subprocess.STDOUT)
            atomic_json(root / (stage + "-status.json"),
                        {"returncode": process.returncode, "seconds": time.monotonic() - start})
            process.check_returncode()
        execute("evaluation", "scripts.sedonadb.run_treatment_evaluation_controller", ["--plan", plan_file])
        execute("report", "scripts.sedonadb.summarize_treatment_results",
                ["--controller-completion", root / "evaluation-controller/COMPLETION.json",
                 *[item for path in charged for item in ("--authoring", path)],
                 "--input-price", "0.25", "--output-price", "1.50", "--output", root / "final-report"])
        status("complete")
    except Exception as exc:
        atomic_json(root / "STOPPED.json", {"stage": read(root / "STATE.json")["stage"],
                                            "error": str(exc), "time_unix": time.time()})
        raise


if __name__ == "__main__":
    main()
