"""Replay five reviewed R0 programs on one installed wheel, without model calls.

The two RS_Tile edits follow the proposed hint literally. A third edit tests
the independent tile-count assertion. No edited program enters the audience bank.
"""
import argparse
import ast
import json
import os
from pathlib import Path
import shutil
import subprocess
import time

from scripts.sedonadb.build_treatment_runtimes import alias_resources, atomic_json, bind, tree_digest

CASES = {
    ("original", "sql:RS_DimSize"): "a56b68ad5cfc8c1efe8dd91a7eca8f0fe3c5982bab41e88c1adda7f30bd46e2b",
    ("generated_d1", "sql:RS_DimSize"): "66fed083a0c40b5809b6290e994efdfd6795356f882768672c95798d786a8dfd",
    ("original", "sql:ST_AsText"): "e5f0651d1d1ef9ed3a8297dc8b5ff856d3f7e310d1d3276993a30ce56be56db1",
    ("generated_d1", "sql:ST_AsText"): "828f9e96c0278f79c608d67fd7bff0fbb0250fae6110c91aabbbc0bc62fc610d",
    ("original", "sql:RS_Tile"): "a9f6ba3c20f923ed1c5a8786abaaa657779e995522a506a04dbcdcfcb71f27fd",
}
COMPLETIONS = {
    "original": "cb7d8b88f3b56b2fe48b07e9a9c169ef82b12abd50d2f708e67e1d0e87a599fc",
    "generated_d1": "f0a226e0bd81eb4158a28b738c21822f7489dca9e3e69b6b8c31ad7d13104ecc",
}


def read(path):
    return json.loads(path.read_bytes())


def checked(ref):
    path = Path(ref["path"])
    if bind(path)["sha256"] != ref["sha256"]:
        raise ValueError(f"Saved input changed: {path}")
    return path


def terminal(stderr):
    return [line for line in stderr.splitlines()
            if line.startswith(("AssertionError:", "sedonadb._lib.SedonaError:"))]


def programs(api, doc, source):
    yield "recorded_r0", source
    if (doc, api) == ("original", "sql:RS_Tile"):
        old = "RS_Tile(RS_Example(), 128, 128, false, 0.0)"
        if source.count(old) != 3 or source.count("assert num_tiles == 4,") != 1:
            raise ValueError("Tile program differs from the reviewed control")
        enabled = source.replace(old, old.replace("false", "true"))
        yield "enable_padding", enabled
        yield "omit_fill", source.replace(old, old.replace(", 0.0", ""))
        yield "enable_padding_and_correct_count", enabled.replace(
            'assert num_tiles == 4, f"Expected 4 tiles,', 'assert num_tiles == 1, f"Expected 1 tile,')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("study", type=Path)
    p.add_argument("build", type=Path)
    p.add_argument("variant", choices=("baseline", "alias", "hint", "combined"))
    p.add_argument("output", type=Path)
    args = p.parse_args()
    build = args.build.resolve(strict=True)
    inputs = read(build / "INPUTS.json")
    preflight = build / "preflight" / (args.variant + ".json")
    site = (build / "site-packages" / args.variant).resolve(strict=True)
    tree = build / "runtime-identity" / (args.variant + "-tree.json")
    identity = read(tree)
    runtime = read(preflight)
    if (identity["root"] != str(site) or identity["tree_sha256"] != tree_digest(site)
            or not runtime["ready"] or not checked(runtime["extension"]).is_relative_to(site)):
        raise ValueError("The selected wheel has no verified installed tree")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=False)
    argv = [inputs["python"]["path"], str(checked(inputs["runtime_launcher"])),
            "--site", str(site), "--site-sha256", identity["tree_sha256"],
            "--helper", str(checked(inputs["runtime_helper"]))]
    if args.variant in ("alias", "combined"):
        aliases, _ = alias_resources(read(checked(inputs["alias_candidate"]))["aliases"])
        alias_path = out / "alias_map.json"
        atomic_json(alias_path, {"schema_version": 1, "aliases_by_target": aliases})
        argv.extend(["--alias-map", str(alias_path), "--alias-map-sha256", bind(alias_path)["sha256"]])
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "OMP_NUM_THREADS": "1",
           "OPENBLAS_NUM_THREADS": "1", "PYTHONHASHSEED": "0"}
    for key in ("GOOGLE_API_KEY", "GEMINI_API_KEY", "AIDEAL_SQL_ALIAS_MAP", "AIDEAL_SQL_ALIAS_MAP_SHA256"):
        env.pop(key, None)
    root = args.study / "ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2"
    observations = []
    for (doc, api), expected in CASES.items():
        completion = root / doc / "completion.json"
        if bind(completion)["sha256"] != COMPLETIONS[doc]:
            raise ValueError("Original completion changed")
        turn = read(completion)["rows"][api][0]
        attempt, = map(Path, turn["metrics"]["attempt_evidence"])
        stable = read(Path(turn["result"]).parent / "STABLE.json")
        refs = {Path(item["path"]): item for item in stable["bindings"]}
        def original(name):
            return checked(refs[attempt / name])
        program = original("ApiTest.py")
        source = program.read_text()
        if (bind(program)["sha256"] != expected or
            any(isinstance(n, ast.Name) and n.id == "output_dir" and isinstance(n.ctx, ast.Load)
                for n in ast.walk(ast.parse(source)))):
            raise ValueError("Program identity or historical output isolation changed")
        saved_out = original("stdout.txt").read_text()
        saved_err = terminal(original("stderr.txt").read_text())
        saved_exit = read(original("execution.json"))["exit_code"]
        for edit, code in programs(api, doc, source):
            dest = out / doc / api.removeprefix("sql:") / edit
            dest.mkdir(parents=True)
            test = dest / "ApiTest.py"
            test.write_text(code)
            shutil.copyfile(original("requested_target.json"), dest / "requested_target.json")
            start = time.monotonic()
            result = subprocess.run([*argv, str(test)], cwd=dest, env=env, text=True,
                                    capture_output=True, timeout=120, check=False)
            elapsed = time.monotonic() - start
            (dest / "stdout.txt").write_text(result.stdout)
            (dest / "stderr.txt").write_text(result.stderr)
            errors = terminal(result.stderr)
            same = (result.returncode == saved_exit and saved_out == result.stdout and saved_err == errors)
            row = {"documentation": doc, "api": api, "case": edit,
                   "original_program": bind(program), "executed_program": bind(test),
                   "saved_r0_verdict": turn["outcome"], "exit_code": result.returncode,
                   "stdout": result.stdout.strip(), "diagnostics": errors,
                   "same_exit_output_and_exception_lines_as_saved_r0": same,
                   "elapsed_s": elapsed, "stdout_file": bind(dest / "stdout.txt"),
                   "stderr_file": bind(dest / "stderr.txt")}
            observations.append(row)
            if args.variant == "baseline" and edit == "recorded_r0" and not same:
                raise ValueError(f"The current baseline differs for {doc}/{api}: {row}")
    report = {"scope": "post-hoc replay of five saved programs and three controlled edits",
              "variant": args.variant, "build_inputs": bind(build / "INPUTS.json"),
              "tree_manifest": bind(tree), "preflight": bind(preflight),
              "observations": observations, "provider_calls": 0, "audience_trials": 0}
    atomic_json(out / "REPLAY.json", report)
    print(json.dumps([(x["documentation"], x["api"], x["case"], x["exit_code"],
                       x["diagnostics"], x["stdout"]) for x in observations], indent=2))


if __name__ == "__main__":
    main()
