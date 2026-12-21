"""Measure development fixture shapes and prepare one unsent query-hint request.

Use only a trusted, reviewed development scaffold and its recorded plan digest.
The probe executes fixture setup, never a submitted program. A new control plan
pins the actual exception location for both baseline and candidate executions.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess

from workflow.ablation import bind, load, verify_artifact
from workflow.execution import atomic_json
from workflow.source_hint_arrays import PROTOCOL, _arguments
from workflow.source_hint_authoring import _build, prepare_source_hint_authoring


def measure(context, inputs, work):
    """Run the same trusted fixture loader in isolation, emitting dimensions only."""
    source = Path(context["scaffold"]["path"]).read_text()
    marker = context["scaffold_marker"]
    if source.count(marker) != 1 or marker not in [line.strip() for line in source.splitlines()]:
        raise ValueError("Expected a standalone development program marker")
    query = ("print('__SHAPES__' + __import__('json').dumps("
             "{k: list(v.shape) for k, v in locals().items() if k in " + repr(inputs) + "}))")
    result = subprocess.run(
        [context["interpreter"]["path"], "-IB", "-"], input=source.replace(marker, query),
        text=True, cwd=work, capture_output=True, timeout=90, check=True,
        env={"PATH": os.defpath, "HOME": str(work), "OPENBLAS_NUM_THREADS": "1"})
    line, = [x for x in result.stdout.splitlines() if x.startswith("__SHAPES__")]
    return json.loads(line.removeprefix("__SHAPES__"))


def prepare(manifest, plan_path, plan_digest, output):
    """Derive the query and trigger from a single attributed Original R0 failure."""
    original = bind(plan_path)
    if original["sha256"] != plan_digest or output.exists() or output.is_symlink():
        raise ValueError("Verify the original plan digest and use a fresh directory")
    plan, spec = load(plan_path), load(manifest)
    if plan["split"] != "development" or "array_evidence" in spec:
        raise ValueError("Start with an original development plan and manifest")
    ready = _build(manifest)
    case, = ready["candidates"]
    identity = case["case_id"]
    if set(plan["controls"]) != {identity}:
        raise ValueError("Expected the original caller's control plan")
    controls = plan["controls"][identity]
    refs = [original, bind(manifest), bind(__file__), *controls.values(), *plan["adapter"]["artifacts"]]
    if not all(map(verify_artifact, refs)):
        raise ValueError("Development control changed")
    ctx = load(controls["checker_context"]["path"])
    refs.extend([ctx["interpreter"], ctx["scaffold"], *ctx["artifacts"]])
    if (ctx["language"] != "python" or ctx["source_revision"] != ready["source_revision"]
            or not all(map(verify_artifact, refs))):
        raise ValueError("Development fixture changed")
    inputs = tuple(n.id for n in _arguments(case["failed_program_excerpt"]))
    output.mkdir(parents=True, mode=0o700)
    shapes = measure(ctx, inputs, output)
    evidence = output / "observation.json"
    atomic_json(evidence, {"protocol": PROTOCOL, "case_id": identity, "split": "development",
                "source_revision": ready["source_revision"], "shapes": shapes,
                "caller_sha256": case["failed_program_sha256"], "artifacts": refs})
    updated = output / "manifest.json"
    atomic_json(updated, dict(spec, array_evidence=bind(evidence)))
    site = case["failing_function"]
    ctx["trigger_site"] = {"path": site["path"], "line": site["error_line"],
                           "function": site["function_id"].rsplit(".", 1)[-1]}
    atomic_json(output / "checker_context.json", ctx)
    controls["checker_context"] = bind(output / "checker_context.json")
    adapter = Path(__file__).resolve().with_name("source_hint_python_control_adapter.py")
    plan["adapter"]["command"] = [plan["adapter"]["command"][0], str(adapter)]
    plan["adapter"]["artifacts"].append(bind(adapter))
    atomic_json(output / "plan.json", plan)
    return prepare_source_hint_authoring(updated, output / "preview")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(prepare(args.manifest, args.plan, args.plan_sha256, args.output.resolve())))
