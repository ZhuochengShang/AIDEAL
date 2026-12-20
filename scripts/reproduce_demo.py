#!/usr/bin/env python3
"""Synthetic offline run using the shared README evaluator, including replay.

    python3 scripts/reproduce_demo.py --output .local/reproduce-demo --pause-after-first
    python3 scripts/reproduce_demo.py --output .local/reproduce-demo

Omit the pause to do both steps at once. The documents and responses are
scripted. The oracle controls, repair loop, checkpoints and scores are real.
"""
import argparse
import ast
import csv
import json
import operator
from pathlib import Path
import sys

SCRIPT = Path(__file__).resolve()
SCOPE = ("SYNTHETIC demonstration with scripted responses and local checks. "
         "No model calls or token measurements. Timings cover local processes only.")
COLUMNS = "tile_count(width, tile)"
ROWS = "tile_count(height, tile)"
GRID = COLUMNS + " * " + ROWS
FEEDBACK = "Synthetic check failed. Count partial tiles and check each dimension."


def scripted(request):
    """Choose a known response from public text and the last failed expression."""
    prompt = request["prompt"]
    grid = "entire grid" in prompt
    if "EXECUTION FEEDBACK" in prompt:
        if not prompt.endswith(FEEDBACK):
            raise ValueError("Unexpected feedback for the synthetic repair")
        # The first grid repair still adds the axes. The second multiplies them.
        if grid and "tile_count(width * height, tile)" in prompt:
            code = COLUMNS + " + " + ROWS
        else:
            code = GRID if grid else COLUMNS
    elif "Round up each axis" in prompt:
        code = GRID if grid else COLUMNS
    else:
        code = "tile_count(width * height, tile)" if grid else "tile_count(tile, width)"
    return {"code": code, "finish_reason": "STOP", "synthetic": True}


def tile_count(length, tile):
    """The synthetic library API counts partial tiles."""
    return (length + tile - 1) // tile


def evaluate(expression, variables):
    """Interpret a small expression language. Never execute unrestricted Python."""
    operations = {ast.Add: operator.add, ast.Sub: operator.sub,
                  ast.Mult: operator.mul, ast.FloorDiv: operator.floordiv}
    called = False

    def visit(node):
        nonlocal called
        if isinstance(node, ast.Name) and node.id in variables:
            return variables[node.id]
        if isinstance(node, ast.Constant) and type(node.value) is int:
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in operations:
            return operations[type(node.op)](visit(node.left), visit(node.right))
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "tile_count" and len(node.args) == 2 and not node.keywords):
            called = True
            return tile_count(*map(visit, node.args))
        raise ValueError("Unsupported synthetic expression")

    return visit(expression), called


def check(request):
    """Require a numeric match and a real API call on every private input."""
    tests = json.loads(Path(request["oracle_path"]).read_text())["tests"]
    try:
        tree = ast.parse(request["code"].strip(), mode="eval")
        observed = [evaluate(tree.body, test["input"]) for test in tests]
    except (SyntaxError, ValueError, ArithmeticError):
        ran = correct = called = False
    else:
        ran = True
        correct = all(value == t["expected"] for (value, _), t in zip(observed, tests))
        called = all(used for _, used in observed)
    return dict(synthetic=True, execution_pass=ran, oracle_pass=correct, target_reached=called,
                public_feedback="" if correct and called else FEEDBACK)


def prepare(folder):
    """Materialize readable inputs once. Refuse edited inputs on resume."""
    folder.mkdir(parents=True, exist_ok=True)

    def put(name, data):
        text = data if isinstance(data, str) else json.dumps(data, indent=2) + "\n"
        path = folder / name
        if path.exists():
            if path.read_text() != text:
                raise ValueError(f"Synthetic input changed: {path}. Choose a new output directory.")
        else:
            with path.open("x") as stream:
                stream.write(text)
        return name

    # Fixed expected values are independent of the library implementation.
    inputs = [dict(width=9, height=5, tile=4), dict(width=8, height=8, tile=4),
              dict(width=1, height=7, tile=3)]
    direct = "((width + tile - 1) // tile)"
    cases = []
    for name, kind, goal, expected, solution, bypass in [
        ("synthetic_columns", "micro", "the width alone", [3, 2, 1], COLUMNS, direct),
        ("synthetic_grid", "puzzle", "the entire grid", [6, 4, 3], GRID,
         direct + " * ((height + tile - 1) // tile)"),
    ]:
        tests = [dict(input=x, expected=y) for x, y in zip(inputs, expected)]
        cases.append(dict(
            id=name, kind=kind, split="held_out", target_apis=["tile_count"],
            prompt=f"Synthetic task. Use tile_count to count tiles needed to cover {goal}.",
            public_context="Return one expression. width and height are positive image dimensions. "
                           "tile is the positive side length of a square tile. Include partial tiles.",
            oracle=put(name + ".json", dict(synthetic=True, tests=tests)),
            reference=put(name + ".expr", solution),
            negative_controls=[put(name + "_wrong.expr", solution + " + 1")],
            target_negative_controls=[put(name + "_bypass.expr", bypass)]))
    bank = put("bank.json", dict(api_names=["tile_count"], cases=cases, scope_note=SCOPE))
    documents = {
        "Original README": [put("original.md", "# Synthetic API\nUse tile_count for tiles along a line.\n")],
        "Generated README": [put("generated.md", "# Synthetic API\ntile_count(length, tile) counts tiles. "
                                 "Round up each axis, then multiply the counts for a grid.\n")],
    }
    command = [sys.executable, "-IB", str(SCRIPT)]
    cfg = dict(design="original_vs_generated", bank=bank, documents=documents, holdout_review=SCOPE,
               source=dict(revision="synthetic", artifacts=[str(SCRIPT)]),
               model=dict(name="synthetic-scripted", command=command + ["--scripted"], artifacts=[str(SCRIPT)]),
               adapter=dict(command=command + ["--check"], artifacts=[str(SCRIPT)]),
               common=dict(trial_ids=["synthetic_01"], ordering_seed=42, temperature=0,
                           max_output_tokens=100, max_snippet_fixes=2, provider_attempt_limit=1,
                           provider_timeout_s=15, execution_timeout_s=15))
    return folder / put("study.json", dict(readme_evaluation=cfg))


def export_csv(output, bank):
    """Flatten the verified unit records without recomputing scores."""
    kinds = {c["id"]: c["kind"] for c in bank["cases"]}
    fields = ("study_sha256", "arm", "case_id", "trial_id", "status", "first_attempt_pass",
              "first_pass_round", "last_checked_round", "execution_pass", "oracle_pass", "target_reached")
    rows = []
    for path in sorted(output.glob("*/*/result.json")):
        row = json.loads(path.read_text())
        rows.append(dict(synthetic=True, kind=kinds[row["case_id"]],
                         **{k: row.get(k) for k in fields}, **row["resources"]))
        if row["status"] in ("pass", "fail"):
            trail = [f"R{n} fail" for n in range(row["last_checked_round"])]
            trail.append(f"R{row['last_checked_round']} {row['status']}")
            print(f"{row['arm']} | {row['case_id']} | " + " -> ".join(trail))
    with (output / "results.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=SCOPE)
    parser.add_argument("--output", type=Path, default=Path(".local/reproduce-demo"))
    parser.add_argument("--pause-after-first", action="store_true",
                        help="Exit after the first unit. Run again without this flag to finish.")
    args = parser.parse_args()
    sys.path.insert(0, str(SCRIPT.parents[1]))
    try:
        from workflow import evaluation_readme as api
    except ModuleNotFoundError as exc:
        if exc.name == "yaml":
            parser.error("Install PyYAML with python3 -m pip install -r requirements.txt")
        raise

    root = args.output.expanduser().resolve()
    if root.exists() and any(root.iterdir()) and not (root / "inputs/study.json").is_file():
        parser.error("Choose an empty directory or a previous synthetic demo directory.")
    print(SCOPE, flush=True)
    study = prepare(root / "inputs")
    frozen = root / "freeze/frozen.json"
    if not frozen.exists():
        print("1. Check the reference, wrong output and API bypass for each task.", flush=True)
        api.freeze_evaluation(study, frozen.parent)
    plan = api.open_frozen(frozen)
    # The only accepted commands are the two local adapters above.
    expected = api.read_config(study)
    if any(plan[key] != value for key, value in expected.items()):
        raise ValueError("Frozen plan differs from the synthetic study")
    results = root / "results"
    checkpoint = root / "partial.json"
    if args.pause_after_first and checkpoint.exists():
        print("Synthetic checkpoint exists. Run without --pause-after-first to verify and finish.")
        return
    if not checkpoint.exists():
        print("2. Run one synthetic task and save the partial report.", flush=True)
        partial = api.run_evaluation(frozen, results, condition="Original README", max_units=1)
        api.atomic_json(checkpoint, partial)
    if not args.pause_after_first:
        print("3. Verify saved evidence and resume unfinished tasks.", flush=True)
        summary = api.run_evaluation(frozen, results)
        if not summary["all_complete"]:
            raise RuntimeError(f"Unresolved synthetic run. Check {results}")
    export_csv(results, plan["bank"])
    print("Synthetic reports", results / "report.json", results / "results.csv", sep="\n")


if __name__ == "__main__":
    if sys.argv[1:] in (["--scripted"], ["--check"]):
        adapter = scripted if sys.argv[1] == "--scripted" else check
        print(json.dumps(adapter(json.load(sys.stdin))))
    else:
        main()
