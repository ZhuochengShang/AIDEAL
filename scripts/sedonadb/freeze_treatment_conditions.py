#!/usr/bin/env python3
"""Freeze six validated SedonaDB treatment conditions without model calls.

Inputs are the already reviewed 217-target Original/D1 specifications and one
runtime manifest produced after native alias/hint builds and paired controls.
The builder never edits the pinned source, builds a wheel, calls a provider, or
runs an evaluation target.  It creates six immutable specs, prepares each
twice, and rejects any non-deterministic launch receipt.
"""
from __future__ import annotations

from argparse import ArgumentParser
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time


CONDITIONS = {
    "aliases": {"paper": "A", "readme": False, "runtime": "alias"},
    "error_hints": {"paper": "H", "readme": False, "runtime": "hint"},
    "readme_alias": {"paper": "D1+A", "readme": True, "runtime": "alias"},
    "readme_error_hints": {"paper": "D1+H", "readme": True, "runtime": "hint"},
    "alias_error_hints": {"paper": "A+H", "readme": False, "runtime": "combined"},
    "combined": {"paper": "D1+A+H", "readme": True, "runtime": "combined"},
}
RUNTIME_FLAGS = {
    "alias": (True, False),
    "hint": (False, True),
    "combined": (True, True),
}
SCHEMA = "aideal.sedonadb_validated_runtimes.v1"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(path: Path) -> dict[str, str]:
    path = path.resolve(strict=True)
    return {"path": str(path), "sha256": sha(path)}


def load(path: Path):
    return json.loads(path.read_text())


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def verify_binding(value: object) -> dict:
    if not isinstance(value, dict) or set(value) != {"path", "sha256"}:
        raise ValueError("Expected an exact artifact binding")
    path = Path(value["path"]).resolve(strict=True)
    if not path.is_file() or sha(path) != value["sha256"]:
        raise ValueError("Bound artifact is missing or changed: " + str(path))
    return value


def run(argv, *, cwd=None, timeout=600) -> dict:
    started = time.monotonic()
    completed = subprocess.run([str(item) for item in argv], cwd=cwd, text=True,
                               capture_output=True, timeout=timeout, check=False)
    result = {"argv": [str(item) for item in argv],
              "cwd": str(cwd) if cwd else None,
              "returncode": completed.returncode, "stdout": completed.stdout,
              "stderr": completed.stderr, "seconds": time.monotonic() - started}
    if completed.returncode:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


def selected_ids(path: Path) -> list[str]:
    value = load(path)
    ids = value if isinstance(value, list) else value.get("api_ids")
    if (not isinstance(ids, list) or len(ids) != 217 or len(set(ids)) != 217
            or any(not isinstance(api, str)
                   or re.fullmatch(r"sql:[A-Za-z_][A-Za-z_0-9]*", api) is None
                   for api in ids)):
        raise ValueError("Require the exact reviewed 217-target SQL bank")
    return ids


def validated_runtimes(path: Path, ids: list[str], selected_sha256: str) -> dict:
    value = load(path)
    if (not isinstance(value, dict) or value.get("schema") != SCHEMA
            or value.get("status") != "validated"
            or value.get("selected_manifest_sha256") != selected_sha256
            or not re.fullmatch(r"[0-9a-f]{40}", str(value.get("source_revision", "")))
            or set(value.get("runtimes", {})) != set(RUNTIME_FLAGS)):
        raise ValueError("Runtime manifest is not a validated exact-bank SedonaDB package")
    alias_ref = verify_binding(value.get("alias_interfaces"))
    interfaces = load(Path(alias_ref["path"]))
    if (not isinstance(interfaces, dict) or not interfaces
            or not set(interfaces) <= set(ids)
            or any(not isinstance(text, str) or not text.strip() or len(text) > 4000
                   for text in interfaces.values())):
        raise ValueError("Alias interfaces are empty, unsafe, or outside the selected bank")
    alias_map_ref = verify_binding(value.get("alias_map"))
    alias_map = load(Path(alias_map_ref["path"]))
    if (not isinstance(alias_map, dict) or set(alias_map) != {"schema_version", "aliases_by_target"}
            or alias_map["schema_version"] != 1
            or not isinstance(alias_map["aliases_by_target"], dict)
            or set(alias_map["aliases_by_target"])
            != {api.removeprefix("sql:") for api in interfaces}
            or any(not isinstance(names, list) or not names
                   or any(not isinstance(name, str)
                          or re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name) is None
                          for name in names)
                   for names in alias_map["aliases_by_target"].values())):
        raise ValueError("Alias runtime map does not exactly match the reviewed interfaces")
    alias_sha = value.get("alias_treatment_sha256")
    hint_sha = value.get("hint_treatment_sha256")
    if (not re.fullmatch(r"[0-9a-f]{64}", str(alias_sha or ""))
            or not re.fullmatch(r"[0-9a-f]{64}", str(hint_sha or ""))):
        raise ValueError("Runtime manifest lacks exact alias/hint treatment identities")
    verify_binding(value.get("alias_treatment"))
    verify_binding(value.get("hint_validation"))
    for name, runtime in value["runtimes"].items():
        aliases, hints = RUNTIME_FLAGS[name]
        if (not isinstance(runtime, dict) or runtime.get("status") != "verified"
                or runtime.get("aliases_installed") is not aliases
                or runtime.get("native_hints_installed") is not hints
                or runtime.get("alias_treatment_sha256") != alias_sha
                or runtime.get("hint_treatment_sha256") != hint_sha
                or not isinstance(runtime.get("command"), str)
                or "{test_file}" not in runtime["command"]
                or not isinstance(runtime.get("files"), list)
                or not runtime["files"]):
            raise ValueError("Invalid treatment runtime contract: " + name)
        verify_binding(runtime.get("receipt"))
        for ref in runtime["files"]:
            verify_binding(ref)
        if aliases and value["alias_interfaces"] not in runtime["files"]:
            raise ValueError("Alias runtime does not bind the exact interface map")
        if aliases and value["alias_treatment"] not in runtime["files"]:
            raise ValueError("Alias runtime does not bind its validated treatment")
        env_bound = ("AIDEAL_SQL_ALIAS_MAP=" in runtime["command"]
                     and "AIDEAL_SQL_ALIAS_MAP_SHA256=" in runtime["command"])
        launcher_bound = ("--alias-map" in runtime["command"]
                          and "--alias-map-sha256" in runtime["command"])
        if aliases and (value["alias_map"] not in runtime["files"]
                        or str(alias_map_ref["path"]) not in runtime["command"]
                        or alias_map_ref["sha256"] not in runtime["command"]
                        or env_bound == launcher_bound):
            raise ValueError("Alias runtime does not install the hash-bound target-use map")
        if not aliases and (env_bound or launcher_bound):
            raise ValueError("Hint-only runtime unexpectedly exposes an alias map")
        if hints:
            if value["hint_validation"] not in runtime["files"]:
                raise ValueError("Hint runtime does not bind its paired validation")
            messages = runtime.get("native_hint_messages")
            if (runtime.get("native_hint_format") != "single-line-exception"
                    or not isinstance(messages, list) or not messages
                    or any(not isinstance(text, str) or "\n" in text
                           or "[AIDEAL fix:" not in text for text in messages)):
                raise ValueError("Hint runtime lacks verified single-line native guidance")
        elif "native_hint_messages" in runtime or "native_hint_format" in runtime:
            raise ValueError("Alias-only runtime unexpectedly contains hint guidance")
    return value


def build_specs(original: dict, generated: dict, ids: list[str], selected_ref: dict,
                runtime_manifest: dict, runtime_ref: dict, output_root: Path,
                runner_ref: dict, adapter_ref: dict) -> dict[str, dict]:
    """Construct the six exact-bank specs without touching their output roots."""
    if original.get("api_ids") != ids or generated.get("api_ids") != ids:
        raise ValueError("Original/D1 specifications do not share the selected bank")
    if original.get("generated_readme") is not None or not generated.get("generated_readme"):
        raise ValueError("Original/D1 documentation assignments are inconsistent")
    for value in (original, generated):
        if value.get("library") != "sedonadb" or value.get("trials") != 1:
            raise ValueError("Expected one-trial SedonaDB base specifications")
    specs = {}
    for condition, choice in CONDITIONS.items():
        base = generated if choice["readme"] else original
        spec = deepcopy(base)
        runtime = deepcopy(runtime_manifest["runtimes"][choice["runtime"]])
        runtime["files"] = list(runtime["files"])
        for ref in (runtime_ref, runner_ref, adapter_ref):
            if ref not in runtime["files"]:
                runtime["files"].append(ref)
        spec.update({
            "condition": condition,
            "paper_condition": choice["paper"],
            "protocol": "matched-native-repair-3",
            "namespace_root": str(output_root),
            "output": str(output_root / condition),
            "api_ids": ids,
            "api_manifest": selected_ref,
            "runtime": runtime,
            "reviewed_controller": adapter_ref,
            "initial_round_plan": {"decision": "fresh_r0_required",
                                   "fresh_r0_targets": len(ids),
                                   "imported_outcomes": 0},
        })
        if RUNTIME_FLAGS[choice["runtime"]][0]:
            spec["alias_interfaces"] = runtime_manifest["alias_interfaces"]
        else:
            spec.pop("alias_interfaces", None)
        specs[condition] = spec
    return specs


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--original-spec", type=Path, required=True)
    parser.add_argument("--generated-spec", type=Path, required=True)
    parser.add_argument("--selected-manifest", type=Path, required=True)
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument("--shared-runner", type=Path, required=True)
    parser.add_argument("--repair-context", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    package = args.package.absolute()
    output_root = args.output_root.absolute()
    if package.exists() or output_root.exists():
        raise FileExistsError("Package and evaluation output roots must both be new")
    for path in (args.original_spec, args.generated_spec, args.selected_manifest,
                 args.runtime_manifest, args.shared_runner, args.repair_context,
                 args.python):
        path.resolve(strict=True)
    package.mkdir(parents=True)
    for folder in ("operator", "review", "runtime", "specs", "evidence"):
        (package / folder).mkdir()
    shutil.copy2(Path(__file__), package / "build_package.py")
    shutil.copy2(Path(__file__).with_name("matched_treatment_repairs.py"),
                 package / "operator/matched_treatment_repairs.py")
    shutil.copy2(args.shared_runner, package / "operator/matched_alias_repairs_v3.py")
    shutil.copy2(args.repair_context, package / "operator/repair_context.py")
    shutil.copy2(args.selected_manifest, package / "review/selected_manifest.json")
    shutil.copy2(args.runtime_manifest, package / "runtime/RUNTIMES.json")
    ids = selected_ids(package / "review/selected_manifest.json")
    selected_ref = bind(package / "review/selected_manifest.json")
    runtime_ref = bind(package / "runtime/RUNTIMES.json")
    runtimes = validated_runtimes(package / "runtime/RUNTIMES.json", ids,
                                  selected_ref["sha256"])
    runner_ref = bind(package / "operator/matched_alias_repairs_v3.py")
    adapter_ref = bind(package / "operator/matched_treatment_repairs.py")
    specs = build_specs(load(args.original_spec), load(args.generated_spec), ids,
                        selected_ref, runtimes, runtime_ref, output_root,
                        runner_ref, adapter_ref)
    spec_paths = {}
    for condition, spec in specs.items():
        path = package / "specs" / f"sedonadb.{condition}.json"
        atomic_json(path, spec)
        spec_paths[condition] = path
    prepare_runs = []
    for number in (1, 2):
        rows = []
        for condition, spec_path in spec_paths.items():
            result = run([args.python, package / "operator/matched_treatment_repairs.py",
                          "--spec", spec_path, "--prepare"], cwd=package)
            launch = output_root / condition / "LAUNCH.json"
            rows.append({"condition": condition, "stdout": result["stdout"],
                         "launch": bind(launch), "provider_calls": 0})
        prepare_runs.append({"pass": number, "conditions": rows})
    first = {row["condition"]: row["launch"]["sha256"]
             for row in prepare_runs[0]["conditions"]}
    second = {row["condition"]: row["launch"]["sha256"]
              for row in prepare_runs[1]["conditions"]}
    if first != second:
        raise ValueError("Prepare-twice LAUNCH hashes differ")
    for condition in CONDITIONS:
        root = output_root / condition
        if any((root / name).exists() for name in ("result.json", "completion.json", "apis")):
            raise ValueError("Prepare unexpectedly created evaluation evidence: " + condition)
    atomic_json(package / "PREPARE_TWICE.json", {
        "schema": "aideal.sedonadb_treatment_prepare_twice.v1",
        "status": "prepared_twice", "runs": prepare_runs,
        "provider_calls": 0, "evaluation_trials": 0,
    })
    files = {str(path.relative_to(package)): sha(path)
             for path in sorted(package.rglob("*"))
             if path.is_file() and path.name != "PACKAGE_MANIFEST.json"}
    manifest = {
        "schema": "aideal.sedonadb_treatment_conditions_package.v1",
        "status": "prepared_not_launched", "namespace": output_root.name,
        "conditions": {name: row["paper"] for name, row in CONDITIONS.items()},
        "targets_per_condition": 217, "files": files,
        "provider_calls": 0, "evaluation_launched": False,
    }
    atomic_json(package / "PACKAGE_MANIFEST.json", manifest)
    print(json.dumps({"status": manifest["status"], "package": str(package),
                      "manifest_sha256": sha(package / "PACKAGE_MANIFEST.json"),
                      "launch_sha256": first}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
