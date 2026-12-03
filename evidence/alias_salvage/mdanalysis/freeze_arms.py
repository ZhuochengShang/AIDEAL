#!/usr/bin/env python3
"""Freeze exact-bank MDAnalysis alias and alias-plus-hint treatment arms.

This builder is intentionally fail closed.  It copies only the one alias that
passed executable salvage, installs it through an isolated import hook, and
revalidates it both with and without the previously validated source-embedded
hint.  It creates evaluation launch receipts twice but never calls a model or
executes an evaluation target.
"""

from __future__ import annotations

from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time


CONDITIONS = {
    "aliases": {"paper": "A", "readme": False, "hints": False},
    "readme_alias": {"paper": "RA", "readme": True, "hints": False},
    "alias_error_hints": {"paper": "AH", "readme": False, "hints": True},
    "combined": {"paper": "RAH", "readme": True, "hints": True},
}
BASELINE_UTIL_SHA = "4d37165adcc10536b8f51308924285fa02858e0ec84165082498308c135b46da"
HINT_MESSAGE = (
    "Box is None [AIDEAL fix:box_cannot_be_none] Ensure the input 'box' is a "
    "valid array-like object representing unit cell dimensions, not None."
)


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(path: Path) -> dict[str, object]:
    path = path.resolve(strict=True)
    return {"path": str(path), "sha256": sha(path)}


def load(path: Path):
    return json.loads(path.read_text())


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def run(argv, *, cwd=None, timeout=600, require_success=True) -> dict:
    started = time.monotonic()
    completed = subprocess.run([str(item) for item in argv], cwd=cwd, text=True,
                               capture_output=True, timeout=timeout, check=False)
    result = {"argv": [str(item) for item in argv],
              "cwd": str(cwd) if cwd else None,
              "returncode": completed.returncode, "stdout": completed.stdout,
              "stderr": completed.stderr, "seconds": time.monotonic() - started}
    if require_success and completed.returncode:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


def combined_digest(alias_treatment: str, hint_source: Path,
                    hint_validation: Path) -> str:
    value = {"alias_treatment_sha256": alias_treatment,
             "hint_source_sha256": sha(hint_source),
             "hint_validation_sha256": sha(hint_validation)}
    return hashlib.sha256(json.dumps(value, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def launcher_text(alias_sha: str, hint_sha: str) -> str:
    return f'''#!/usr/bin/env python3
"""Run a program with a hash-checked MDAnalysis alias and optional hint source."""
import argparse
import hashlib
import importlib.abc
import importlib.util
import json
from pathlib import Path
import runpy
import sys

BASELINE_SHA = {BASELINE_UTIL_SHA!r}
ALIAS_SHA = {alias_sha!r}
HINT_SHA = {hint_sha!r}
ALIAS_MODULE = "MDAnalysis.aideal_aliases_0080"
HINT_MODULE = "MDAnalysis.lib.util"

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

class SelectedSources(importlib.abc.MetaPathFinder):
    def __init__(self, sources):
        self.sources = sources
    def find_spec(self, fullname, path=None, target=None):
        source = self.sources.get(fullname)
        if source is None:
            return None
        return importlib.util.spec_from_file_location(fullname, source)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--alias-source", required=True, type=Path)
    parser.add_argument("--hint-source", type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    parser.add_argument("program", type=Path)
    parser.add_argument("program_args", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if any(name == "MDAnalysis" or name.startswith("MDAnalysis.") for name in sys.modules):
        raise RuntimeError("Select treatment sources before the first MDAnalysis import")
    package = importlib.util.find_spec("MDAnalysis")
    roots = list(package.submodule_search_locations) if package else []
    if len(roots) != 1:
        raise RuntimeError("Expected one pinned installed MDAnalysis package")
    installed = Path(roots[0]) / "lib/util.py"
    alias_source = args.alias_source.resolve(strict=True)
    hint_source = args.hint_source.resolve(strict=True) if args.hint_source else None
    if digest(installed) != BASELINE_SHA or digest(alias_source) != ALIAS_SHA:
        raise RuntimeError("Installed baseline or alias source differs from validation")
    if hint_source is not None and digest(hint_source) != HINT_SHA:
        raise RuntimeError("Hint source differs from validation")
    sources = {{ALIAS_MODULE: alias_source}}
    if hint_source is not None:
        sources[HINT_MODULE] = hint_source
    sys.dont_write_bytecode = True
    sys.meta_path.insert(0, SelectedSources(sources))
    alias = __import__(ALIAS_MODULE, fromlist=["calculate_range_length"])
    if Path(alias.__file__).resolve() != alias_source:
        raise RuntimeError("Alias import did not bind the selected source")
    hint_bound = False
    dependent_bound = False
    if hint_source is not None:
        util = __import__(HINT_MODULE, fromlist=["check_box"])
        distances = __import__("MDAnalysis.lib.distances", fromlist=["check_box"])
        hint_bound = Path(util.__file__).resolve() == hint_source
        dependent_bound = distances.check_box is util.check_box
        if not hint_bound or not dependent_bound:
            raise RuntimeError("Hint source did not bind direct and dependent calls")
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    receipt = {{"alias_source": str(alias_source), "alias_sha256": digest(alias_source),
                "hint_source": str(hint_source) if hint_source else None,
                "hint_sha256": digest(hint_source) if hint_source else None,
                "installed_baseline": str(installed),
                "baseline_sha256": digest(installed),
                "alias_selected_before_program": True,
                "hint_selected_before_program": hint_bound,
                "dependent_function_uses_hint_source": dependent_bound}}
    args.receipt.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\\n")
    try:
        sys.argv = [str(args.program), *args.program_args]
        runpy.run_path(str(args.program), run_name="__main__")
    finally:
        if digest(installed) != BASELINE_SHA or digest(alias_source) != ALIAS_SHA:
            raise RuntimeError("Baseline or alias changed during execution")
        if hint_source is not None and digest(hint_source) != HINT_SHA:
            raise RuntimeError("Hint source changed during execution")

if __name__ == "__main__":
    main()
'''


ALIAS_CHECK = '''#!/usr/bin/env python3
import sys
import MDAnalysis.aideal_aliases_0080 as alias
from MDAnalysis.coordinates.base import range_length

def capture(call):
    try:
        call()
    except BaseException as error:
        return error
    raise AssertionError("expected failure")

mode = sys.argv[1]
if mode == "forwarding":
    sentinel, calls, original = object(), [], alias._range_length
    def observed(start, stop, step):
        calls.append((start, stop, step))
        return sentinel
    alias._range_length = observed
    try:
        value = alias.calculate_range_length(3, 17, 2)
    finally:
        alias._range_length = original
    assert value is sentinel and calls == [(3, 17, 2)]
    print("AIDEAL_FORWARDING_PASS")
elif mode == "output":
    for case in [(0, 10, 2), (10, 0, -2), (0, 0, 1), (2, 13, 3)]:
        assert alias.calculate_range_length(*case) == range_length(*case)
    print("AIDEAL_OUTPUT_PASS")
elif mode == "error":
    left = capture(lambda: alias.calculate_range_length("bad", 10, 1))
    right = capture(lambda: range_length("bad", 10, 1))
    assert type(left) is type(right) and str(left) == str(right)
    print("AIDEAL_ERROR_PASS")
elif mode == "smoke":
    assert alias.calculate_range_length(0, 9, 2) == 5
    print("AIDEAL_SMOKE_PASS")
else:
    raise ValueError(mode)
'''


HINT_CONTROL = '''#!/usr/bin/env python3
import json
import sys
import numpy as np
from MDAnalysis.lib.util import check_box
from MDAnalysis.lib import distances

def failure(call):
    try:
        call()
    except BaseException as error:
        return {"type": type(error).__name__, "message": str(error)}
    raise AssertionError("expected failure")

mode = sys.argv[1]
if mode == "trigger":
    value = {
        "direct": failure(lambda: check_box(None)),
        "dependent": failure(lambda: distances.transform_RtoS(np.array([[1., 2., 3.]]), None)),
    }
elif mode == "corrected":
    kind, box = check_box(np.array([50., 50., 50., 90., 90., 90.], dtype=np.float32))
    value = {"kind": kind, "shape": list(box.shape), "values": box.tolist()}
elif mode == "valid":
    source = np.array([10., 20., 30., 90., 90., 90.], dtype=np.float32)
    kind, box = check_box(source)
    transformed = distances.transform_RtoS(np.array([[1., 2., 3.]]), source)
    value = {"kind": kind, "values": box.tolist(), "transformed": transformed.tolist()}
elif mode == "nearby_negative":
    value = failure(lambda: check_box(np.array([10., 20., 30.], dtype=np.float32)))
else:
    raise ValueError(mode)
print(json.dumps(value, sort_keys=True))
'''


def parse_last_json(result: dict):
    lines = [line for line in result["stdout"].splitlines() if line.strip()]
    if not lines:
        raise ValueError("Control emitted no JSON")
    return json.loads(lines[-1])


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--treatment", type=Path, required=True)
    parser.add_argument("--executable-receipt", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--repair-context", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--hint-source", type=Path, required=True)
    parser.add_argument("--hint-install-receipt", type=Path, required=True)
    parser.add_argument("--hint-paired-validation", type=Path, required=True)
    parser.add_argument("--hint-publication", type=Path, required=True)
    parser.add_argument("--hint-selector", type=Path, required=True)
    parser.add_argument("--hint-smoke", type=Path, required=True)
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
    treatment_path = args.treatment.resolve(strict=True)
    executable_receipt = args.executable_receipt.resolve(strict=True)
    package = args.package.absolute()
    output_root = args.output_root.absolute()
    if package.exists() or output_root.exists():
        raise FileExistsError("Package and evaluation output roots must both be new")
    package.mkdir(parents=True)
    for folder in ("operator", "review", "treatment", "runtime", "evidence", "specs"):
        (package / folder).mkdir()
    shutil.copy2(Path(__file__), package / "build_package.py")
    shutil.copy2(args.runner.resolve(strict=True), package / "operator/matched_alias_repairs_v3.py")
    shutil.copy2(args.repair_context.resolve(strict=True), package / "operator/repair_context.py")

    base_root = study / ("remaining-repairs-2026-11-27/operator-packages/"
                         "mdanalysis-1514-v2-venv1")
    original = load(base_root / "specs/mdanalysis.original.json")
    generated = load(base_root / "specs/mdanalysis.generated_readme.json")
    shutil.copy2(base_root / "review/selected_manifest.json",
                 package / "review/selected_manifest.json")
    selected = load(package / "review/selected_manifest.json")
    ids = selected if isinstance(selected, list) else selected["api_ids"]
    if ids != original["api_ids"] or len(ids) != 1514 or len(set(ids)) != 1514:
        raise ValueError("Expected the exact reviewed 1514-target bank")

    treatment = load(treatment_path)
    if (treatment.get("status") != "validated_installable"
            or len(treatment.get("artifacts", [])) != 1
            or treatment.get("selected_manifest_sha256") != sha(package / "review/selected_manifest.json")):
        raise ValueError("Require the executable-valid exact-bank MDAnalysis treatment")
    artifact = treatment["artifacts"][0]
    source = treatment_path.parent / artifact["path"]
    if sha(source) != artifact["sha256"]:
        raise ValueError("Alias treatment source changed")
    alias_source = package / "runtime/alias_source/MDAnalysis/aideal_aliases_0080.py"
    alias_source.parent.mkdir(parents=True)
    shutil.copy2(source, alias_source)
    copied_source = package / artifact["path"]
    copied_source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, copied_source)
    shutil.copy2(treatment_path, package / "treatment/TREATMENT_MANIFEST.json")
    shutil.copy2(treatment_path.parent / treatment["interface"]["path"],
                 package / "treatment/ALIASES.md")

    receipt = load(executable_receipt)
    if receipt.get("status") != "passed" or receipt.get("model_calls") != 0:
        raise ValueError("Executable alias receipt is not a zero-call pass")
    executable_copy = package / "evidence/alias_executable"
    shutil.copytree(executable_receipt.parent, executable_copy)
    copied_receipt = executable_copy / "RECEIPT.json"
    if sha(copied_receipt) != sha(executable_receipt):
        raise ValueError("Copied executable alias receipt changed")

    hint_source = args.hint_source.resolve(strict=True)
    if sha(hint_source) != "fcc026d39549ae3e9b0a8dedfb069e82d90b98b8bff26f3626d34dfd138778d9":
        raise ValueError("Unexpected MDAnalysis hint source")
    installed_hint = package / "runtime/hint_source/MDAnalysis/lib/util.py"
    installed_hint.parent.mkdir(parents=True)
    shutil.copy2(hint_source, installed_hint)
    hint_evidence = package / "evidence/native_hint"
    hint_evidence.mkdir()
    copied_hint_files = {}
    for name, source_path in {
        "installation.json": args.hint_install_receipt,
        "paired_validation.json": args.hint_paired_validation,
        "publication.json": args.hint_publication,
        "original_selector.py": args.hint_selector,
        "original_smoke.py": args.hint_smoke,
    }.items():
        target = hint_evidence / name
        shutil.copy2(source_path.resolve(strict=True), target)
        copied_hint_files[name] = bind(target)
    paired = load(hint_evidence / "paired_validation.json")
    if (paired.get("status") != "validated"
            or {(row.get("role"), row.get("valid")) for row in paired.get("checks", [])}
            != {(role, True) for role in ("trigger", "corrected", "valid", "nearby_negative")}):
        raise ValueError("Existing source-embedded hint lacks all four paired checks")

    target = "python:MDAnalysis.coordinates.base.range_length"
    if target not in ids:
        raise ValueError("Validated alias target is outside the exact bank")
    interfaces = {target: (
        "Installed alias: `MDAnalysis.aideal_aliases_0080.calculate_range_length(start, "
        "stop, step)` for `MDAnalysis.coordinates.base.range_length(start, stop, step)`."
    )}
    atomic_json(package / "treatment/alias_interfaces.json", interfaces)
    combo_sha = combined_digest(treatment["treatment_sha256"], installed_hint,
                                hint_evidence / "paired_validation.json")
    atomic_json(package / "treatment/ADMISSION.json", {
        "schema": "aideal.mdanalysis_alias_hint_admission.v1",
        "status": "validated_installable", "selected_targets": 1514,
        "aliases": 1, "native_hints": 1,
        "alias_treatment_sha256": treatment["treatment_sha256"],
        "combined_treatment_sha256": combo_sha,
        "source_manifest": bind(treatment_path),
        "executable_alias_receipt": bind(executable_receipt),
        "paired_hint_validation": copied_hint_files["paired_validation.json"],
        "provider_calls": 0,
    })

    launcher = package / "runtime/run_condition.py"
    launcher.write_text(launcher_text(sha(alias_source), sha(installed_hint)))
    alias_check = package / "evidence/alias_installed_check.py"
    alias_check.write_text(ALIAS_CHECK)
    hint_control = package / "evidence/hint_control.py"
    hint_control.write_text(HINT_CONTROL)
    compile_result = run([args.python, "-m", "py_compile", launcher, alias_source,
                          installed_hint, alias_check, hint_control], cwd=package)
    atomic_json(package / "evidence/import_build.json", compile_result)

    base_prefix = [args.python, launcher, "--alias-source", alias_source]
    hint_prefix = [*base_prefix, "--hint-source", installed_hint]
    alias_results = {}
    for runtime_name, prefix in (("alias", base_prefix), ("alias_hint", hint_prefix)):
        rows = {}
        for mode, marker in (("forwarding", "AIDEAL_FORWARDING_PASS"),
                             ("output", "AIDEAL_OUTPUT_PASS"),
                             ("error", "AIDEAL_ERROR_PASS"),
                             ("smoke", "AIDEAL_SMOKE_PASS")):
            result = run([*prefix, "--receipt",
                          package / f"evidence/{runtime_name}-{mode}-selection.json",
                          alias_check, mode], cwd=package)
            if marker not in result["stdout"]:
                raise ValueError(f"Missing {runtime_name} {mode} marker")
            rows[mode] = result
        alias_results[runtime_name] = rows
    atomic_json(package / "evidence/alias_paired_validation.json", {
        "schema": "aideal.mdanalysis_alias_paired.v1", "status": "validated",
        "runtimes": alias_results, "provider_calls": 0})

    controls = {}
    for mode in ("trigger", "corrected", "valid", "nearby_negative"):
        base_result = run([*base_prefix, "--receipt",
                           package / f"evidence/control-{mode}-baseline-selection.json",
                           hint_control, mode], cwd=package)
        hint_result = run([*hint_prefix, "--receipt",
                           package / f"evidence/control-{mode}-candidate-selection.json",
                           hint_control, mode], cwd=package)
        controls[mode] = {"baseline": base_result, "candidate": hint_result,
                          "baseline_value": parse_last_json(base_result),
                          "candidate_value": parse_last_json(hint_result)}
    baseline_trigger = controls["trigger"]["baseline_value"]
    candidate_trigger = controls["trigger"]["candidate_value"]
    for route in ("direct", "dependent"):
        if baseline_trigger[route] != {"type": "ValueError", "message": "Box is None"}:
            raise ValueError("Unexpected baseline trigger diagnostic")
        if candidate_trigger[route] != {"type": "ValueError", "message": HINT_MESSAGE}:
            raise ValueError("Merged runtime did not emit the exact native hint")
    for mode in ("corrected", "valid", "nearby_negative"):
        if controls[mode]["baseline_value"] != controls[mode]["candidate_value"]:
            raise ValueError(f"Hint changed the {mode} behavior")
    if "[AIDEAL fix:" in controls["nearby_negative"]["candidate_value"]["message"]:
        raise ValueError("Hint leaked into the nearby-negative diagnostic")
    atomic_json(package / "evidence/hint_paired_runtime_validation.json", {
        "schema": "aideal.mdanalysis_merged_hint_paired.v1", "status": "validated",
        "checks": {mode: {"valid": True,
                           "baseline": rows["baseline_value"],
                           "candidate": rows["candidate_value"]}
                   for mode, rows in controls.items()},
        "direct_and_dependent_trigger_checked": True,
        "provider_calls": 0, "evaluation_trials": 0})

    alias_runtime = {
        "schema": "aideal.mdanalysis_alias_runtime.v1", "status": "verified",
        "alias_source": bind(alias_source), "launcher": bind(launcher),
        "paired_alias_validation": bind(package / "evidence/alias_paired_validation.json"),
        "executable_validation": bind(copied_receipt),
        "provider_calls": 0, "evaluation_trials": 0,
    }
    atomic_json(package / "runtime/RUNTIME_ALIAS_RECEIPT.json", alias_runtime)
    merged_runtime = {
        "schema": "aideal.mdanalysis_alias_hint_runtime.v1", "status": "verified",
        "alias_source": bind(alias_source), "hint_source": bind(installed_hint),
        "launcher": bind(launcher),
        "paired_alias_validation": bind(package / "evidence/alias_paired_validation.json"),
        "paired_hint_validation": bind(package / "evidence/hint_paired_runtime_validation.json"),
        "prior_hint_validation": copied_hint_files["paired_validation.json"],
        "provider_calls": 0, "evaluation_trials": 0,
    }
    atomic_json(package / "runtime/RUNTIME_ALIAS_HINT_RECEIPT.json", merged_runtime)

    alias_command = original["runtime"]["command"].replace(
        f'{args.python} "{{test_file}}"',
        f'{args.python} "{launcher}" --alias-source "{alias_source}" '
        '--receipt "{work}/runtime-selection.json" "{test_file}"')
    hint_command = original["runtime"]["command"].replace(
        f'{args.python} "{{test_file}}"',
        f'{args.python} "{launcher}" --alias-source "{alias_source}" '
        f'--hint-source "{installed_hint}" '
        '--receipt "{work}/runtime-selection.json" "{test_file}"')
    if str(launcher) not in alias_command or str(installed_hint) not in hint_command:
        raise ValueError("Could not install the isolated treatment launchers")

    common_files = list(original["runtime"]["files"])
    common_files.extend([
        bind(alias_source), bind(launcher), bind(copied_receipt),
        bind(package / "evidence/alias_paired_validation.json"),
        bind(package / "treatment/TREATMENT_MANIFEST.json"),
        bind(package / "treatment/ADMISSION.json"),
        bind(package / "treatment/alias_interfaces.json"),
    ])
    hint_files = [bind(installed_hint),
                  bind(package / "evidence/hint_paired_runtime_validation.json"),
                  *copied_hint_files.values()]
    runner_binding = bind(package / "operator/matched_alias_repairs_v3.py")
    specs = {}
    for condition, choice in CONDITIONS.items():
        hints = choice["hints"]
        runtime_receipt = package / "runtime" / (
            "RUNTIME_ALIAS_HINT_RECEIPT.json" if hints else "RUNTIME_ALIAS_RECEIPT.json")
        frozen = json.loads(json.dumps(original.get("frozen_inputs", {})))
        frozen["api_manifest"] = bind(package / "review/selected_manifest.json")
        frozen["repair_runner"] = runner_binding
        frozen["alias_treatment"] = {
            "manifest": bind(package / "treatment/TREATMENT_MANIFEST.json"),
            "admission": bind(package / "treatment/ADMISSION.json"),
            "interfaces": bind(package / "treatment/alias_interfaces.json"),
            "runtime": bind(runtime_receipt),
        }
        if hints:
            frozen["native_hint_treatment"] = {
                "condition_source": bind(installed_hint),
                "installation_receipt": copied_hint_files["installation.json"],
                "prior_paired_validation": copied_hint_files["paired_validation.json"],
                "merged_paired_validation": bind(package / "evidence/hint_paired_runtime_validation.json"),
                "publication": copied_hint_files["publication.json"],
                "runtime_selector": bind(launcher),
                "runtime_smoke_program": copied_hint_files["original_smoke.py"],
            }
        runtime = {
            "status": "verified", "command": hint_command if hints else alias_command,
            "files": [*common_files, *(hint_files if hints else []), bind(runtime_receipt)],
            "receipt": bind(runtime_receipt), "aliases_installed": True,
            "native_hints_installed": hints,
            "treatment_sha256": combo_sha if hints else treatment["treatment_sha256"],
        }
        if hints:
            runtime.update(native_hint_format="single-line-exception",
                           native_hint_messages=[HINT_MESSAGE])
        spec = {
            "schema": 1, "condition": condition, "paper_condition": choice["paper"],
            "library": "mdanalysis", "bank": "mdanalysis", "trials": 1, "mode": "live",
            "api_ids": ids, "output": str(output_root / condition),
            "prepared_config": original["prepared_config"],
            "engine_helper": original["engine_helper"], "release": original["release"],
            "release_binding": original["release_binding"],
            "release_binding_sha256": original["release_binding_sha256"],
            "repair_memory_policy": original["repair_memory_policy"],
            "score_scope": original["score_scope"], "runtime": runtime,
            "alias_interfaces": bind(package / "treatment/alias_interfaces.json"),
            "frozen_inputs": frozen,
            "initial_round_plan": {"decision": "fresh_r0_required",
                                   "fresh_r0_targets": 1514, "imported_outcomes": 0},
        }
        if choice["readme"]:
            spec["generated_readme"] = generated["generated_readme"]
        path = package / "specs" / f"mdanalysis.{condition}.json"
        atomic_json(path, spec)
        specs[condition] = path

    prepare_runs = []
    for pass_number in (1, 2):
        rows = []
        for condition, spec_path in specs.items():
            prepared = run([args.python, package / "operator/matched_alias_repairs_v3.py",
                            "--spec", spec_path, "--prepare"], cwd=package)
            launch = output_root / condition / "LAUNCH.json"
            rows.append({"condition": condition, "stdout": prepared["stdout"],
                         "launch": bind(launch), "provider_calls": 0})
        prepare_runs.append({"pass": pass_number, "conditions": rows})
    first = {row["condition"]: row["launch"]["sha256"]
             for row in prepare_runs[0]["conditions"]}
    second = {row["condition"]: row["launch"]["sha256"]
              for row in prepare_runs[1]["conditions"]}
    if first != second:
        raise ValueError("Prepare-twice LAUNCH hashes differ")
    for condition in CONDITIONS:
        root = output_root / condition
        if any((root / name).exists() for name in ("result.json", "completion.json", "apis")):
            raise ValueError(f"Prepare created evaluation output for {condition}")
    atomic_json(package / "PREPARE_TWICE.json", {
        "schema": "aideal.mdanalysis_alias_hint_prepare_twice.v1",
        "status": "prepared_twice", "runs": prepare_runs,
        "provider_calls": 0, "evaluation_trials": 0})
    files = {str(path.relative_to(package)): sha(path) for path in sorted(package.rglob("*"))
             if path.is_file() and path.name != "PACKAGE_MANIFEST.json"}
    manifest = {
        "schema": "aideal.mdanalysis_alias_hint_arms_package.v1",
        "status": "prepared_not_launched", "namespace": output_root.name,
        "conditions": {key: value["paper"] for key, value in CONDITIONS.items()},
        "targets_per_condition": 1514,
        "alias_treatment_sha256": treatment["treatment_sha256"],
        "combined_treatment_sha256": combo_sha,
        "files": files, "provider_calls": 0, "evaluation_launched": False,
    }
    atomic_json(package / "PACKAGE_MANIFEST.json", manifest)
    print(json.dumps({"status": manifest["status"], "package": str(package),
                      "manifest_sha256": sha(package / "PACKAGE_MANIFEST.json"),
                      "launch_sha256": first,
                      "alias_treatment_sha256": treatment["treatment_sha256"],
                      "combined_treatment_sha256": combo_sha},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
