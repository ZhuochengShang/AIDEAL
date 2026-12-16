"""Resume a failed pre-launch derivation using the four admitted SedonaDB installations."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

from scripts.sedonadb.run_treatment_evaluation_controller import (
    atomic_json, bind, load, load_plan, verify_binding, verify_admission,
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    args = parser.parse_args()
    previous = args.previous.resolve(strict=True)
    old_plan = previous / "evaluation-plan.json"
    handoff = load(previous / "HANDOFF.json")
    if bind(old_plan) != handoff["plan"]:
        raise ValueError("The plan differs from the validation handoff")
    state = load(previous / "evaluation-controller/STATE.json")
    if (state["status"] != "failed" or state["jobs"] or state["plan"] != bind(old_plan)
            or (previous / "evaluation-results").exists()
            or "Expected one exact file binding" not in (previous / "evaluation.log").read_text()):
        raise ValueError("Previous run does not match the verified pre-launch failure")
    plan = load(old_plan)
    admission = Path(plan["admission_complete"])
    verify_admission(admission, load(admission))
    release = Path(__file__).resolve().parents[2]
    old_release = Path(plan["release_root"])
    for name, old in plan["release_files"].items():
        verify_binding(old)
        new = bind(release / Path(old["path"]).relative_to(old_release))
        if (new["sha256"] != old["sha256"]) != (name == "deriver"):
            raise ValueError("Unexpected release change for " + name)
        plan["release_files"][name] = new
    authoring = handoff["authoring"]
    for ref in authoring:
        verify_binding(ref)
    work = previous.parent / "admitted-treatment-evaluation"
    work.mkdir(exist_ok=False)
    plan["release_root"] = str(release)
    for key in ("controller_root", "base_specs_root", "package", "output_root"):
        plan[key] = str(work / Path(plan[key]).name)
    path = work / "evaluation-plan.json"
    atomic_json(path, plan)
    load_plan(path)
    atomic_json(work / "HANDOFF.json", {
        "previous": bind(old_plan), "admission": bind(admission), "plan": bind(path),
        "authoring": authoring, "prior_audience_trials": 0,
    })
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
               PYTHONPATH=os.pathsep.join((str(release), str(release / "vendor/aideal_engine/src"))))
    def run(stage, arguments):
        with (work / (stage + ".log")).open("x") as stream:
            p = subprocess.run([sys.executable, "-Bu", *map(str, arguments)],
                               stdout=stream, stderr=subprocess.STDOUT, env=env, cwd=release)
        atomic_json(work / (stage + "-status.json"), {"returncode": p.returncode})
        p.check_returncode()
    run("evaluation", ["-m", "scripts.sedonadb.run_treatment_evaluation_controller", "--plan", path])
    report = work / "final-report"
    run("report", ["-m", "scripts.sedonadb.summarize_treatment_results",
                   "--controller-completion", work / "evaluation-controller/COMPLETION.json",
                   *[item for ref in authoring for item in ("--authoring", ref["path"])],
                   "--input-price", "0.25", "--output-price", "1.50", "--output", report])
    run("hint-audit", [Path(__file__).with_name("audit_treatment_hint_delivery.py"),
                       report / "REPORT.json", work / "hint-delivery"])


if __name__ == "__main__":
    main()
