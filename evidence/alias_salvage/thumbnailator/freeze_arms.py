#!/usr/bin/env python3
"""Build, validate, freeze, and prepare Thumbnailator A/RA/AH/RAH without a provider."""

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
    "aliases": {"paper": "A", "readme": False, "hints": False, "jar": "alias_original"},
    "readme_alias": {"paper": "RA", "readme": True, "hints": False, "jar": "alias_original"},
    "alias_error_hints": {"paper": "AH", "readme": False, "hints": True, "jar": "alias_hints"},
    "combined": {"paper": "RAH", "readme": True, "hints": True, "jar": "alias_hints"},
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


def run(argv, *, cwd=None, timeout=240) -> dict:
    started = time.monotonic()
    completed = subprocess.run([str(item) for item in argv], cwd=cwd, text=True,
                               capture_output=True, timeout=timeout, check=False)
    result = {"argv": [str(item) for item in argv], "cwd": str(cwd) if cwd else None,
              "returncode": completed.returncode, "stdout": completed.stdout,
              "stderr": completed.stderr, "seconds": time.monotonic() - started}
    if completed.returncode:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


def validate_alias_jar(jar: Path, sources: list[Path], harnesses: list[Path],
                       jdk: Path, output: Path, label: str) -> dict:
    root = output / label
    root.mkdir(parents=True, exist_ok=False)
    rows = []
    for source, harness in zip(sources, harnesses):
        batch = harness.stem.replace("Validation", "")
        work = root / batch
        classes = work / "classes"
        classes.mkdir(parents=True)
        compile_result = run([jdk / "javac", "--release", "8", "-cp", jar,
                              "-d", classes, source, harness], cwd=work)
        atomic_json(work / "compile.json", compile_result)
        modes = []
        for mode, marker in (("forwarding", "AIDEAL_FORWARDING_PASS"),
                             ("output", "AIDEAL_OUTPUT_PASS"),
                             ("error", "AIDEAL_ERROR_PASS"),
                             ("smoke", "AIDEAL_SMOKE_PASS")):
            executed = run([jdk / "java", "-Djava.awt.headless=true", "-cp",
                            f"{classes}:{jar}", harness.stem, mode], cwd=work)
            if marker not in executed["stdout"]:
                raise ValueError(f"{label}/{batch}/{mode} missing {marker}")
            atomic_json(work / f"{mode}.json", executed)
            modes.append({"mode": mode, "marker": marker, "evidence": bind(work / f"{mode}.json")})
        rows.append({"batch": f"batch-{batch}", "source": bind(source),
                     "harness": bind(harness), "compile": bind(work / "compile.json"),
                     "modes": modes})
    receipt = {"schema": "aideal.thumbnailator_merged_alias_validation.v1",
               "status": "validated", "runtime": label, "jar": bind(jar),
               "batches": rows, "provider_calls": 0, "evaluation_trials": 0}
    atomic_json(root / "VALIDATION.json", receipt)
    return receipt


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--treatment", type=Path, required=True)
    parser.add_argument("--harness-root", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--repair-context", type=Path, required=True)
    parser.add_argument("--jdk-bin", type=Path, required=True)
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
    treatment_path = args.treatment.resolve(strict=True)
    harness_root = args.harness_root.resolve(strict=True)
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

    selected_source = study / ("remaining-repairs-2026-11-27/operator-packages/"
                               "thumbnailator-221-v4-receiver-invocations/review/selected_manifest.json")
    shutil.copy2(selected_source, package / "review/selected_manifest.json")
    selected = load(package / "review/selected_manifest.json")
    ids = selected["api_ids"]
    if len(ids) != 221 or len(set(ids)) != 221:
        raise ValueError("Expected the exact reviewed 221-target bank")

    treatment = load(treatment_path)
    if treatment.get("status") != "validated_installable" or len(treatment.get("artifacts", [])) != 3:
        raise ValueError("Require the validated three-source Thumbnailator treatment")
    artifact_sources = []
    compile_sources = []
    for row in treatment["artifacts"]:
        source = treatment_path.parent / row["path"]
        if sha(source) != row["sha256"]:
            raise ValueError("Treatment source changed")
        # Preserve the treatment artifact at its manifest-relative path.  Also
        # stage it under its declared install target because javac requires a
        # public Java class to use the matching source filename.
        artifact = package / row["path"]
        artifact.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, artifact)
        staged = package / "runtime/source" / row["target"]
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, staged)
        if sha(artifact) != sha(staged):
            raise ValueError("Staged Java source differs from the treatment artifact")
        artifact_sources.append(artifact)
        compile_sources.append(staged)
    interface_source = treatment_path.parent / treatment["interface"]["path"]
    shutil.copy2(interface_source, package / "treatment/ALIASES.md")
    shutil.copy2(treatment_path, package / "treatment/TREATMENT_MANIFEST.json")

    inventory = load(treatment_path.parent / "INVENTORY.json")
    interfaces = {}
    alias_rows = []
    for proposal in inventory["inventory"]:
        if proposal["status"] != "accepted":
            continue
        proposal_path = Path(proposal["proposal"]["path"])
        human = (proposal_path.parent / "ALIASES.md").read_text().splitlines()
        proposal_data = load(proposal_path)
        class_name = Path(proposal_data["artifacts"]["alias"]["target"]).stem
        for alias in proposal["aliases"]:
            matching = [line.strip()[2:] for line in human
                        if line.strip().startswith("- `")
                        and f"{class_name}.{alias['name']}(" in line]
            if len(matching) != 1:
                raise ValueError(f"Cannot isolate reviewed interface for {alias['alias_id']}")
            # Give the audience one fully qualified, target-specific callable
            # interface.  Do not expose unrelated aliases from the same batch.
            qualified = matching[0].replace(
                f"`{class_name}.",
                f"`net.coobird.thumbnailator.{class_name}.",
                1,
            )
            interfaces[alias["target_function"]] = "Installed alias: " + qualified
            alias_rows.append({"alias_id": alias["alias_id"], "name": alias["name"],
                               "target": alias["target_function"]})
    if len(alias_rows) != 7 or not set(interfaces) <= set(ids):
        raise ValueError("Validated alias interfaces do not match the 221 bank")
    atomic_json(package / "treatment/alias_interfaces.json", interfaces)
    admission = {"schema": "aideal.thumbnailator_alias_admission.v1",
                 "status": "validated_installable", "treatment_sha256": treatment["treatment_sha256"],
                 "aliases": alias_rows, "source_manifest": bind(treatment_path),
                 "inventory": bind(treatment_path.parent / "INVENTORY.json"),
                 "provider_calls": 0}
    atomic_json(package / "treatment/ADMISSION.json", admission)

    original_jar = study / "runtime/jars/thumbnailator-0.4.21.jar"
    hint_package = study / ("remaining-repairs-2026-11-27/operator-packages/"
                            "thumbnailator-hint-221-freeze1")
    hint_jar = hint_package / "treatment/thumbnailator-0.4.21-aideal-hints.jar"
    classes = package / "runtime/classes"
    classes.mkdir()
    compiled = run([args.jdk_bin / "javac", "--release", "8", "-cp", original_jar,
                    "-d", classes, *compile_sources], cwd=package)
    atomic_json(package / "evidence/alias_compile.json", compiled)
    jars = {}
    for name, base in (("alias_original", original_jar), ("alias_hints", hint_jar)):
        destination = package / "runtime" / f"thumbnailator-0.4.21-{name}.jar"
        shutil.copy2(base, destination)
        updated = run([args.jdk_bin / "jar", "uf", destination, "-C", classes, "."], cwd=package)
        atomic_json(package / "evidence" / f"{name}_jar_update.json", updated)
        jars[name] = destination

    harnesses = [harness_root / f"Validation{number}.java" for number in ("0026", "0027", "0028")]
    alias_validations = {
        name: validate_alias_jar(jar, compile_sources, harnesses, args.jdk_bin,
                                 package / "evidence", name)
        for name, jar in jars.items()
    }
    shutil.copy2(hint_package / "jar_controls.py", package / "hint_controls.py")
    shutil.copytree(hint_package / "controls", package / "controls")
    merged_hint_root = package / "evidence/merged_hint_controls"
    hint_control = run([
        "/home/zshan011/apps/aideal/envs/2026-11-17-latest-stable/bin/python",
        package / "hint_controls.py", "--baseline-jar", original_jar,
        "--candidate-jar", jars["alias_hints"], "--fixtures", package / "controls",
        "--java", args.jdk_bin / "java", "--javac", args.jdk_bin / "javac",
        "--output", merged_hint_root,
    ], cwd=package, timeout=600)
    atomic_json(package / "evidence/merged_hint_command.json", hint_control)
    merged_hint_receipt = load(merged_hint_root / "JAR_VALIDATION.json")
    if merged_hint_receipt.get("status") != "validated" or merged_hint_receipt.get("paired_roles") != 8:
        raise ValueError("Merged alias+hint runtime failed hint trigger/non-trigger controls")

    runtime_receipts = {}
    for name, jar in jars.items():
        value = {"schema": "aideal.thumbnailator_alias_runtime.v1", "status": "verified",
                 "kind": name, "jar": bind(jar),
                 "alias_validation": bind(package / f"evidence/{name}/VALIDATION.json"),
                 "alias_compile": bind(package / "evidence/alias_compile.json"),
                 "hint_validation": (bind(merged_hint_root / "JAR_VALIDATION.json")
                                     if name == "alias_hints" else None),
                 "treatment": bind(package / "treatment/TREATMENT_MANIFEST.json"),
                 "provider_calls": 0, "evaluation_trials": 0}
        path = package / "runtime" / f"{name}_receipt.json"
        atomic_json(path, value)
        runtime_receipts[name] = path

    base_root = study / ("remaining-repairs-2026-11-27/operator-packages/"
                         "thumbnailator-221-v4-receiver-invocations/specs")
    original = load(base_root / "thumbnailator.original.json")
    generated = load(base_root / "thumbnailator.generated_readme.json")
    hint_spec = load(hint_package / "specs/thumbnailator.error_hints.json")
    runner_binding = bind(package / "operator/matched_alias_repairs_v3.py")
    specs = {}
    for condition, choice in CONDITIONS.items():
        jar = jars[choice["jar"]]
        runtime_template = hint_spec if choice["hints"] else original
        runtime_files = [row for row in runtime_template["runtime"]["files"]
                         if not str(row["path"]).endswith(".jar")]
        runtime_files.extend([
            bind(jar), bind(runtime_receipts[choice["jar"]]),
            bind(package / "treatment/TREATMENT_MANIFEST.json"),
            bind(package / "treatment/ADMISSION.json"),
            bind(package / "treatment/alias_interfaces.json"),
            *[bind(source) for source in artifact_sources],
            *[bind(source) for source in compile_sources],
        ])
        if choice["hints"]:
            runtime_files.append(bind(merged_hint_root / "JAR_VALIDATION.json"))
        command = (f'mkdir -p "{{work}}/classes" && {args.jdk_bin / "javac"} --release 8 '
                   f'-cp "{jar}" -d "{{work}}/classes" "{{test_file}}" && '
                   f'{args.jdk_bin / "java"} -Djava.awt.headless=true '
                   f'-cp "{{work}}/classes:{jar}" ApiTest')
        runtime = {"status": "verified", "command": command, "files": runtime_files,
                   "receipt": bind(runtime_receipts[choice["jar"]]),
                   "aliases_installed": True,
                   "native_hints_installed": choice["hints"],
                   "treatment_sha256": treatment["treatment_sha256"]}
        if choice["hints"]:
            runtime["native_hint_format"] = hint_spec["runtime"]["native_hint_format"]
            runtime["native_hint_messages"] = hint_spec["runtime"]["native_hint_messages"]
        frozen = json.loads(json.dumps(original.get("frozen_inputs", {})))
        frozen["api_manifest"] = bind(package / "review/selected_manifest.json")
        frozen["repair_runner"] = runner_binding
        frozen["alias_treatment"] = {
            "manifest": bind(package / "treatment/TREATMENT_MANIFEST.json"),
            "admission": bind(package / "treatment/ADMISSION.json"),
            "interfaces": bind(package / "treatment/alias_interfaces.json"),
        }
        if choice["hints"]:
            frozen["native_hint_treatment"] = hint_spec["frozen_inputs"]["native_hint_treatment"]
        else:
            frozen.pop("native_hint_treatment", None)
        spec = {"schema": 1, "condition": condition, "paper_condition": choice["paper"],
                "library": "thumbnailator", "bank": "thumbnailator", "trials": 1,
                "mode": "live", "api_ids": ids, "output": str(output_root / condition),
                "prepared_config": original["prepared_config"],
                "engine_helper": original["engine_helper"], "release": original["release"],
                "release_binding": original["release_binding"],
                "release_binding_sha256": original["release_binding_sha256"],
                "repair_memory_policy": original["repair_memory_policy"],
                "score_scope": original["score_scope"], "runtime": runtime,
                "alias_interfaces": bind(package / "treatment/alias_interfaces.json"),
                "frozen_inputs": frozen,
                "initial_round_plan": {"decision": "fresh_r0_required", "fresh_r0_targets": 221,
                                       "imported_outcomes": 0}}
        if choice["readme"]:
            spec["generated_readme"] = generated["generated_readme"]
        path = package / "specs" / f"thumbnailator.{condition}.json"
        atomic_json(path, spec)
        specs[condition] = path

    prepare_runs = []
    for pass_number in (1, 2):
        rows = []
        for condition, spec_path in specs.items():
            prepared = run([
                "/home/zshan011/apps/aideal/envs/2026-11-17-latest-stable/bin/python",
                package / "operator/matched_alias_repairs_v3.py", "--spec", spec_path, "--prepare",
            ], cwd=package, timeout=600)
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
        forbidden = [root / "result.json", root / "completion.json", root / "apis"]
        if any(path.exists() for path in forbidden):
            raise ValueError(f"Prepare created evaluation output for {condition}")
    atomic_json(package / "PREPARE_TWICE.json", {
        "schema": "aideal.thumbnailator_alias_prepare_twice.v1", "status": "prepared_twice",
        "runs": prepare_runs, "provider_calls": 0, "evaluation_trials": 0})
    files = {str(path.relative_to(package)): sha(path) for path in sorted(package.rglob("*"))
             if path.is_file() and path.name != "PACKAGE_MANIFEST.json"}
    manifest = {"schema": "aideal.thumbnailator_alias_arms_package.v1",
                "status": "prepared_not_launched", "namespace": output_root.name,
                "conditions": {key: value["paper"] for key, value in CONDITIONS.items()},
                "targets_per_condition": 221, "treatment_sha256": treatment["treatment_sha256"],
                "files": files, "provider_calls": 0, "evaluation_launched": False}
    atomic_json(package / "PACKAGE_MANIFEST.json", manifest)
    print(json.dumps({"status": manifest["status"], "package": str(package),
                      "manifest_sha256": sha(package / "PACKAGE_MANIFEST.json"),
                      "launch_sha256": first, "treatment_sha256": treatment["treatment_sha256"]},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
