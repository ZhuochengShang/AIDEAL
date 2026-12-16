"""Reuse the checked native builds and start the six fresh audience conditions."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def read(path):
    return json.loads(path.read_bytes())


def binding(path):
    return {"path": str(path.resolve(strict=True)), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def checked(ref):
    path = Path(ref["path"])
    if binding(path)["sha256"] != ref["sha256"]:
        raise ValueError("A recorded input changed: " + str(path))
    return path


def record(path, data):
    with path.open("x") as output:
        json.dump(data, output, indent=2)
        output.write("\n")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build_run", type=Path)
    p.add_argument("release", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--admission-pid", type=int, required=True)
    args = p.parse_args()
    build, release, out = (path.resolve() for path in (args.build_run, args.release, args.output))
    out.mkdir()
    lock = (out / "pipeline.lock").open("a+")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    old_plan = build / "evaluation-plan.json"
    plan = read(old_plan)
    if any((build / name).exists() for name in ("evaluation-controller", "evaluation-package", "evaluation-results")):
        raise ValueError("The predecessor already started preparing audience runs")
    old_release = Path(plan["release_root"])
    for name, ref in plan["release_files"].items():
        new = binding(release / checked(ref).relative_to(old_release))
        changed = new["sha256"] != ref["sha256"]
        if changed != (name in {"freezer", "build_treatment_runtimes"}):
            raise ValueError("Unexpected release difference: " + name)
        plan["release_files"][name] = new
    plan.update(release_root=str(release), controller_root=str(out / "evaluation-controller"),
                base_specs_root=str(out / "base-specs"), package=str(out / "evaluation-package"),
                output_root=str(out / "evaluation-results"))
    plan_path = out / "evaluation-plan.json"
    record(plan_path, plan)
    env = dict(os.environ, PYTHONPATH=f"{release}:{release}/vendor/aideal_engine/src",
               PYTHONDONTWRITEBYTECODE="1")
    for key in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        env.pop(key, None)
    controller = [sys.executable, "-Bu", "-m", "scripts.sedonadb.run_treatment_evaluation_controller",
                  "--plan", str(plan_path)]
    subprocess.run(controller + ["--check-only"], check=True, cwd=release, env=env)
    measured = checked(read(build / "toolchain.json")["original_runtime"])
    ready = build.parent / "READY.json"
    fees = read(ready)["authoring_cost_receipts"]
    for ref in fees:
        checked(ref)
    record(out / "HANDOFF.json", {"prior_plan": binding(old_plan), "plan": binding(plan_path),
           "original": binding(measured), "authoring_inputs": binding(ready),
           "authoring_cost_receipts": fees, "audience_calls_reused": 0,
           "admission_pid": args.admission_pid})
    complete = Path(plan["admission_complete"])
    while not complete.exists():
        if complete.with_name("STOPPED.json").exists():
            raise RuntimeError("Native admission stopped before audience evaluation")
        process = Path(f"/proc/{args.admission_pid}")
        if not process.exists() or "run_treatment_admission" not in (process / "cmdline").read_text():
            raise RuntimeError("Native admission ended without a completion receipt")
        time.sleep(15)
    preflight = build / "admission/build/preflight/baseline.json"
    actual, expected = read(preflight), read(measured)
    for key in ("features", "scalar_names", "aggregate_names", "operator_smokes"):
        if actual[key] != expected[key]:
            raise ValueError("Rebuilt baseline disagrees with Original on " + key)
    record(out / "baseline-comparison.json", {"measured": binding(measured), "rebuilt": binding(preflight),
           "same_sql_registry_features_and_smoke_results": True})
    subprocess.run(controller, check=True, cwd=release, env=env)
    report = [sys.executable, "-Bu", "-m", "scripts.sedonadb.summarize_treatment_results",
              "--controller-completion", str(out / "evaluation-controller/COMPLETION.json"),
              "--input-price", "0.25", "--output-price", "1.50", "--output", str(out / "final-report")]
    for receipt in fees:
        report.extend(["--authoring", str(checked(receipt))])
    subprocess.run(report, check=True, cwd=release, env=env)


if __name__ == "__main__":
    main()
