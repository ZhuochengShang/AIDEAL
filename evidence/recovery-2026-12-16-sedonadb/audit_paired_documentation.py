"""Reproduce the matched SedonaDB documentation comparison from the saved runs."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


ARMS = ("original", "generated_d1")
HASHES = {
    "original": "cb7d8b88f3b56b2fe48b07e9a9c169ef82b12abd50d2f708e67e1d0e87a599fc",
    "generated_d1": "f0a226e0bd81eb4158a28b738c21822f7489dca9e3e69b6b8c31ad7d13104ecc",
}
OUTCOMES = {(True, True): "both", (False, True): "d1_only",
            (True, False): "original_only", (False, False): "neither"}
CASES = ("sql:RS_DimSize", "sql:ST_AsText")


def load_condition(root, arm):
    path = root / arm / "completion.json"
    data = path.read_bytes()
    if sha256(data).hexdigest() != HASHES[arm]:
        raise ValueError(f"Unexpected {arm} completion")
    completion = json.loads(data)
    rows = completion["rows"]
    if not completion["complete"] or len(rows) != completion["selected"] or len(rows) != 217:
        raise ValueError(f"Incomplete {arm} evaluation")
    passes = {}
    for api, chain in rows.items():
        rounds = [r["logical_round"] for r in chain]
        if rounds != list(range(len(chain))) or not 1 <= len(chain) <= 3:
            raise ValueError(f"Inconsistent rounds for {api}")
        passed = [r["logical_round"] for r in chain if r["outcome"] == "pass"]
        if passed and passed != [rounds[-1]]:
            raise ValueError(f"Invalid stopping rule for {api}")
        passes[api] = passed[0] if passed else 3
    for r in range(3):
        if sum(p <= r for p in passes.values()) != completion["cumulative_passes"][f"R{r}"]:
            raise ValueError(f"Cumulative total disagrees for {arm} at R{r}")
    return rows, passes


def example(root, arm, api, chain):
    result = []
    for row in chain:
        paths = row["metrics"]["attempt_evidence"]
        if len(paths) != 1:
            raise ValueError("These specific examples each have one response per round")
        directory = Path(paths[0]).resolve(strict=True)
        relative = directory.relative_to(root / arm)
        round_root = Path(row["result"]).parent
        directory.relative_to(round_root)
        stable = json.loads((round_root / "STABLE.json").read_bytes())
        bindings = {Path(item["path"]): item["sha256"] for item in stable["bindings"]}
        files = {name: (directory / name).read_bytes() for name in (
            "request.json", "response.txt", "stderr.txt", "stdout.txt", "execution.json")}
        if any(sha256(data).hexdigest() != bindings[directory / name] for name, data in files.items()):
            raise ValueError("A saved example differs from its original execution record")
        request = json.loads(files["request.json"])
        if request["api"] != api:
            raise ValueError("Example target changed")
        program, diagnostic = [files[name].decode() for name in ("response.txt", "stderr.txt")]
        native_exit = json.loads(files["execution.json"])["exit_code"]
        if (native_exit == 0) != (row["outcome"] == "pass"):
            raise ValueError("Example outcome disagrees with execution")
        # Keep the exact relevant source lines. The binding identifies each full file.
        needles = {
            "sql:RS_DimSize": ("RS_FromPath", "RS_FromGeoTiff", "ST_ReadRaster"),
            "sql:ST_AsText": ("POINT (", "POINT("),
            "sql:RS_Tile": ("RS_Tile(RS_Example()", "RS_FromGeoTiff(", "assert num_tiles", "32, 16"),
        }[api]
        doc = request["user"].partition("Documentation:")[2]
        result.append({
            "round": row["logical_round"], "outcome": row["outcome"], "exit_code": native_exit,
            "attempt_under_condition": str(relative),
            "files_sha256": {name: sha256(data).hexdigest() for name, data in files.items()},
            "documentation_lines": [line.strip() for line in doc.splitlines()
                                    if any(term in line for term in needles)][:5] if arm == "generated_d1" and row["logical_round"] == 0 else [],
            "program_lines": [line.strip() for line in program.splitlines() if any(t in line for t in needles)][:5],
            "diagnostic": [line for line in diagnostic.splitlines()
                           if line.startswith(("sedonadb._lib.SedonaError:", "AssertionError:"))],
            "observed_checks": [line for line in files["stdout.txt"].decode().splitlines()
                                if line.startswith("__CHECK__")],
        })
        if api == "sql:RS_Tile":
            # Check the execution feedback actually included in the next request.
            # Comments or copied code can also contain error text.
            path = round_root / "ROUND.json"
            raw = path.read_bytes()
            if sha256(raw).hexdigest() != bindings[path]:
                raise ValueError("The repair context changed")
            recorded = json.loads(raw)
            context = recorded["context"]
            if (recorded["api"] != api or recorded["logical_round"] != row["logical_round"]
                    or bool(context) != bool(row["logical_round"]) or context not in request["user"]):
                raise ValueError("Repair context and delivered request differ")
            feedback = json.loads(context)["ordinary_execution_feedback"] if context else ""
            result[-1].update(
                padding_error_in_execution_feedback="RS_Tile: nodata is only meaningful with pad_with_nodata = true" in feedback,
                embedded_hint_in_execution_feedback="[AIDEAL fix:" in feedback,
                round_sha256=bindings[path], input_tokens=row["metrics"]["input_tokens"],
                output_tokens=row["metrics"]["output_tokens"],
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--example", choices=(*CASES, "sql:RS_Tile"),
                        help="Export one API trajectory under each document")
    args = parser.parse_args()
    root = args.baseline.resolve(strict=True)
    conditions = {arm: load_condition(root, arm) for arm in ARMS}
    if args.example:
        excerpt = {arm: example(root, arm, args.example, conditions[arm][0][args.example])
                   for arm in ARMS}
        with args.output.open("x") as stream:
            json.dump({"api": args.example, "condition_sha256": HASHES, "rounds": excerpt,
                       "new_model_calls": 0}, stream, indent=2)
            stream.write("\n")
        return
    apis = sorted(conditions["original"][1])
    if set(apis) != set(conditions["generated_d1"][1]) or len(set(a.casefold() for a in apis)) != len(apis):
        raise ValueError("Distinct SQL targets must match across arms")
    groups = {}
    for api in apis:
        prefix = api.removeprefix("sql:").split("_")[0].upper()
        groups.setdefault(prefix, []).append(api)
    groups["all"] = apis
    table = {}
    for key, names in groups.items():
        table[key] = {}
        for r in range(3):
            counter = Counter(OUTCOMES[tuple(conditions[a][1][api] <= r for a in ARMS)] for api in names)
            table[key][f"R{r}"] = {v: counter[v] for v in OUTCOMES.values()}
    examples = {api: {arm: example(root, arm, api, conditions[arm][0][api]) for arm in ARMS} for api in CASES}
    result = {"condition_sha256": HASHES, "targets": len(apis), "paired": table, "examples": examples}
    with args.output.open("x") as f:
        json.dump(result, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
