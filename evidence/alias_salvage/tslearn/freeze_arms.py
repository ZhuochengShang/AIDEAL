#!/usr/bin/env python3
"""Freeze exact-bank tslearn A/RA arms from an executable-valid alias treatment."""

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
    "aliases": {"paper": "A", "readme": False},
    "readme_alias": {"paper": "RA", "readme": True},
}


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


def run(argv, *, cwd=None, timeout=600) -> dict:
    started = time.monotonic()
    completed = subprocess.run([str(item) for item in argv], cwd=cwd, text=True,
                               capture_output=True, timeout=timeout, check=False)
    result = {"argv": [str(item) for item in argv], "cwd": str(cwd) if cwd else None,
              "returncode": completed.returncode, "stdout": completed.stdout,
              "stderr": completed.stderr, "seconds": time.monotonic() - started}
    if completed.returncode:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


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
                         "tslearn-354-v2-venv1")
    shutil.copy2(base_root / "review/selected_manifest.json",
                 package / "review/selected_manifest.json")
    selected = load(package / "review/selected_manifest.json")
    ids = selected if isinstance(selected, list) else selected["api_ids"]
    if not all(isinstance(item, str) for item in ids):
        raise ValueError("Selected manifest must contain API identifier strings")
    if len(ids) != 354 or len(set(ids)) != 354:
        raise ValueError("Expected the exact reviewed 354-target bank")

    treatment = load(treatment_path)
    if (treatment.get("status") != "validated_installable"
            or len(treatment.get("artifacts", [])) != 1
            or treatment.get("selected_manifest_sha256") != sha(package / "review/selected_manifest.json")):
        raise ValueError("Require the executable-valid exact-bank tslearn treatment")
    artifact = treatment["artifacts"][0]
    source = treatment_path.parent / artifact["path"]
    if sha(source) != artifact["sha256"]:
        raise ValueError("Treatment source changed")
    copied_source = package / artifact["path"]
    copied_source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, copied_source)
    overlay_source = package / "runtime/overlay" / artifact["target"]
    overlay_source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, overlay_source)
    if sha(copied_source) != sha(overlay_source):
        raise ValueError("Installed overlay differs from the accepted source")
    shutil.copy2(treatment_path, package / "treatment/TREATMENT_MANIFEST.json")
    interface_source = treatment_path.parent / treatment["interface"]["path"]
    shutil.copy2(interface_source, package / "treatment/ALIASES.md")

    receipt = load(executable_receipt)
    if receipt.get("status") != "passed" or receipt.get("model_calls") != 0:
        raise ValueError("Executable validation receipt is not a zero-call pass")
    executable_copy = package / "evidence/alias_executable"
    shutil.copytree(executable_receipt.parent, executable_copy)
    copied_receipt = executable_copy / "RECEIPT.json"
    if sha(copied_receipt) != sha(executable_receipt):
        raise ValueError("Copied executable receipt changed")
    target = "python:tslearn.datasets.cached.CachedDatasets.list_datasets"
    if target not in ids:
        raise ValueError("Validated target is outside the frozen bank")
    interfaces = {
        target: ("Installed alias: `tslearn.aideal_aliases_0012.get_cached_datasets()` "
                 "for `tslearn.datasets.CachedDatasets().list_datasets()`."),
    }
    atomic_json(package / "treatment/alias_interfaces.json", interfaces)
    admission = {
        "schema": "aideal.tslearn_alias_admission.v1", "status": "validated_installable",
        "treatment_sha256": treatment["treatment_sha256"], "selected_targets": 354,
        "aliases": 1, "source_manifest": bind(treatment_path),
        "executable_receipt": bind(executable_receipt), "provider_calls": 0,
    }
    atomic_json(package / "treatment/ADMISSION.json", admission)

    launcher = package / "runtime/run_with_alias.py"
    launcher.write_text(
        "from pathlib import Path\n"
        "import runpy\n"
        "import sys\n"
        "import tslearn\n"
        "overlay = Path(__file__).resolve().parent / 'overlay' / 'tslearn'\n"
        "tslearn.__path__.insert(0, str(overlay))\n"
        "target = sys.argv[1]\n"
        "sys.argv = [target, *sys.argv[2:]]\n"
        "runpy.run_path(target, run_name='__main__')\n")
    smoke = package / "evidence/runtime_smoke.py"
    smoke.write_text(
        "from tslearn.aideal_aliases_0012 import get_cached_datasets\n"
        "from tslearn.datasets import CachedDatasets\n"
        "left = get_cached_datasets()\n"
        "right = CachedDatasets().list_datasets()\n"
        "assert left == right and isinstance(left, list)\n"
        "print('AIDEAL_TSLEARN_ALIAS_RUNTIME_PASS')\n")
    smoke_result = run([args.python, launcher, smoke], cwd=package)
    if "AIDEAL_TSLEARN_ALIAS_RUNTIME_PASS" not in smoke_result["stdout"]:
        raise ValueError("Installed tslearn alias runtime smoke marker missing")
    atomic_json(package / "evidence/runtime_smoke.json", smoke_result)
    runtime_receipt = {
        "schema": "aideal.tslearn_alias_runtime.v1", "status": "verified",
        "overlay_source": bind(overlay_source), "launcher": bind(launcher),
        "runtime_smoke": bind(package / "evidence/runtime_smoke.json"),
        "executable_validation": bind(copied_receipt),
        "treatment": bind(package / "treatment/TREATMENT_MANIFEST.json"),
        "provider_calls": 0, "evaluation_trials": 0,
    }
    atomic_json(package / "runtime/RUNTIME_RECEIPT.json", runtime_receipt)

    original = load(base_root / "specs/tslearn.original.json")
    generated = load(base_root / "specs/tslearn.generated_readme.json")
    command = original["runtime"]["command"].replace(
        f'{args.python} "{{test_file}}"',
        f'{args.python} "{launcher}" "{{test_file}}"')
    if str(launcher) not in command:
        raise ValueError("Could not install the isolated alias launcher in the runtime command")
    runtime_files = list(original["runtime"]["files"])
    runtime_files.extend([
        bind(overlay_source), bind(launcher), bind(package / "evidence/runtime_smoke.json"),
        bind(copied_receipt),
        bind(package / "runtime/RUNTIME_RECEIPT.json"),
        bind(package / "treatment/TREATMENT_MANIFEST.json"),
        bind(package / "treatment/ADMISSION.json"),
        bind(package / "treatment/alias_interfaces.json"),
    ])
    runner_binding = bind(package / "operator/matched_alias_repairs_v3.py")
    specs = {}
    for condition, choice in CONDITIONS.items():
        frozen = json.loads(json.dumps(original.get("frozen_inputs", {})))
        frozen["api_manifest"] = bind(package / "review/selected_manifest.json")
        frozen["repair_runner"] = runner_binding
        frozen["alias_treatment"] = {
            "manifest": bind(package / "treatment/TREATMENT_MANIFEST.json"),
            "admission": bind(package / "treatment/ADMISSION.json"),
            "interfaces": bind(package / "treatment/alias_interfaces.json"),
            "runtime": bind(package / "runtime/RUNTIME_RECEIPT.json"),
        }
        spec = {
            "schema": 1, "condition": condition, "paper_condition": choice["paper"],
            "library": "tslearn", "bank": "tslearn", "trials": 1, "mode": "live",
            "api_ids": ids, "output": str(output_root / condition),
            "prepared_config": original["prepared_config"],
            "engine_helper": original["engine_helper"], "release": original["release"],
            "release_binding": original["release_binding"],
            "release_binding_sha256": original["release_binding_sha256"],
            "repair_memory_policy": original["repair_memory_policy"],
            "score_scope": original["score_scope"],
            "runtime": {"status": "verified", "command": command, "files": runtime_files,
                        "receipt": bind(package / "runtime/RUNTIME_RECEIPT.json"),
                        "aliases_installed": True, "native_hints_installed": False,
                        "treatment_sha256": treatment["treatment_sha256"]},
            "alias_interfaces": bind(package / "treatment/alias_interfaces.json"),
            "frozen_inputs": frozen,
            "initial_round_plan": {"decision": "fresh_r0_required",
                                   "fresh_r0_targets": 354, "imported_outcomes": 0},
        }
        if choice["readme"]:
            spec["generated_readme"] = generated["generated_readme"]
        path = package / "specs" / f"tslearn.{condition}.json"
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
    first = {row["condition"]: row["launch"]["sha256"] for row in prepare_runs[0]["conditions"]}
    second = {row["condition"]: row["launch"]["sha256"] for row in prepare_runs[1]["conditions"]}
    if first != second:
        raise ValueError("Prepare-twice LAUNCH hashes differ")
    for condition in CONDITIONS:
        root = output_root / condition
        if any((root / name).exists() for name in ("result.json", "completion.json", "apis")):
            raise ValueError(f"Prepare created evaluation output for {condition}")
    atomic_json(package / "PREPARE_TWICE.json", {
        "schema": "aideal.tslearn_alias_prepare_twice.v1", "status": "prepared_twice",
        "runs": prepare_runs, "provider_calls": 0, "evaluation_trials": 0})
    files = {str(path.relative_to(package)): sha(path) for path in sorted(package.rglob("*"))
             if path.is_file() and path.name != "PACKAGE_MANIFEST.json"}
    manifest = {
        "schema": "aideal.tslearn_alias_arms_package.v1", "status": "prepared_not_launched",
        "namespace": output_root.name, "conditions": {k: v["paper"] for k, v in CONDITIONS.items()},
        "targets_per_condition": 354, "treatment_sha256": treatment["treatment_sha256"],
        "files": files, "provider_calls": 0, "evaluation_launched": False,
    }
    atomic_json(package / "PACKAGE_MANIFEST.json", manifest)
    print(json.dumps({"status": manifest["status"], "package": str(package),
                      "manifest_sha256": sha(package / "PACKAGE_MANIFEST.json"),
                      "launch_sha256": first,
                      "treatment_sha256": treatment["treatment_sha256"]},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
