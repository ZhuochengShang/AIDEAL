#!/usr/bin/env python3
"""Freeze exact-bank RDPro Scala A/RA arms from executable-valid aliases."""

from __future__ import annotations

from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import time
import zipfile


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


def compile_scala(java: Path, classpath: list[str], classes: Path,
                  sources: list[Path], cwd: Path) -> dict:
    classes.mkdir(parents=True, exist_ok=True)
    cp = os.pathsep.join(classpath)
    return run([java, "-cp", cp, "scala.tools.nsc.Main", "-classpath", cp,
                "-d", classes, *sources], cwd=cwd)


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True)
    parser.add_argument("--treatment", type=Path, required=True)
    parser.add_argument("--executable-receipt", type=Path, required=True)
    parser.add_argument("--harness", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--repair-context", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--java", type=Path, required=True)
    parser.add_argument("--jar", type=Path, required=True)
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
    treatment_path = args.treatment.resolve(strict=True)
    executable_receipt = args.executable_receipt.resolve(strict=True)
    harness_source = args.harness.resolve(strict=True)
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

    base_root = study / "rdpro-repair-2026-11-25/operator-v2-1/specs-v2"
    original = load(base_root / "rdpro_scala.original.json")
    generated = load(base_root / "rdpro_scala.generated_readme.json")
    selected_source = study / ("rdpro-repair-2026-11-25/"
                               "native-original-d1-r0-r2-selector-v2-1/"
                               "rdpro_scala/original/LAUNCH.json")
    shutil.copy2(selected_source, package / "review/selected_manifest.json")
    selected = load(package / "review/selected_manifest.json")
    ids = selected["api_ids"]
    if ids != original["api_ids"] or len(ids) != 261 or len(set(ids)) != 261:
        raise ValueError("Expected the exact reviewed 261-target Scala bank")

    treatment = load(treatment_path)
    if (treatment.get("status") != "validated_installable"
            or len(treatment.get("artifacts", [])) != 1
            or treatment.get("selected_manifest_sha256") != sha(package / "review/selected_manifest.json")):
        raise ValueError("Require the executable-valid exact-bank Scala treatment")
    artifact = treatment["artifacts"][0]
    source = treatment_path.parent / artifact["path"]
    if sha(source) != artifact["sha256"]:
        raise ValueError("Treatment source changed")
    copied_source = package / artifact["path"]
    copied_source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, copied_source)
    installed_source = package / "runtime/source" / artifact["target"]
    installed_source.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, installed_source)
    shutil.copy2(treatment_path, package / "treatment/TREATMENT_MANIFEST.json")
    shutil.copy2(treatment_path.parent / treatment["interface"]["path"],
                 package / "treatment/ALIASES.md")

    receipt = load(executable_receipt)
    if receipt.get("status") != "passed" or receipt.get("model_calls") != 0:
        raise ValueError("Executable validation receipt is not a zero-call pass")
    executable_copy = package / "evidence/alias_executable"
    shutil.copytree(executable_receipt.parent, executable_copy)
    copied_receipt = executable_copy / "RECEIPT.json"
    if sha(copied_receipt) != sha(executable_receipt):
        raise ValueError("Copied executable receipt changed")

    classpath_source = study / "review_snapshot/review/qualified-plan/runtime/rdpro-classpath.json"
    classpath = load(classpath_source)
    if not isinstance(classpath, list) or any(not Path(item).is_file() for item in classpath):
        raise FileNotFoundError("Pinned RDPro classpath is incomplete")
    alias_classes = package / "runtime/alias-classes"
    compiled = compile_scala(args.java, classpath, alias_classes, [installed_source], package)
    atomic_json(package / "evidence/alias_compile.json", compiled)
    alias_jar = package / "runtime/rdpro-scala-aliases.jar"
    jar_result = run([args.jar, "cf", alias_jar, "-C", alias_classes, "."], cwd=package)
    atomic_json(package / "evidence/alias_jar.json", jar_result)
    with zipfile.ZipFile(alias_jar) as archive:
        names = set(archive.namelist())
    required_classes = {
        "edu/ucr/cs/bdlab/raptor/AidealScalaAliases0004.class",
        "edu/ucr/cs/bdlab/raptor/AidealScalaAliases0004$.class",
    }
    if not required_classes <= names:
        raise ValueError("Installed alias JAR lacks the expected Scala object classes")
    installed_classpath = [str(alias_jar), *classpath]
    atomic_json(package / "runtime/rdpro-classpath-alias.json", installed_classpath)

    harness = package / "evidence/Validation0004.scala"
    shutil.copy2(harness_source, harness)
    harness_classes = package / "evidence/installed-harness-classes"
    harness_compile = compile_scala(args.java, installed_classpath, harness_classes,
                                    [harness], package)
    atomic_json(package / "evidence/installed_harness_compile.json", harness_compile)
    paired = []
    cp = os.pathsep.join([str(harness_classes), *installed_classpath])
    for mode, marker in (("forwarding", "AIDEAL_FORWARDING_PASS"),
                         ("output", "AIDEAL_OUTPUT_PASS"),
                         ("error", "AIDEAL_ERROR_PASS"),
                         ("smoke", "AIDEAL_SMOKE_PASS")):
        result = run([args.java, "-cp", cp, "Validation0004", mode], cwd=package)
        if marker not in result["stdout"]:
            raise ValueError(f"Installed alias validation lacks {marker}")
        path = package / "evidence" / f"installed_{mode}.json"
        atomic_json(path, result)
        paired.append({"mode": mode, "marker": marker, "evidence": bind(path)})

    spark_smoke = package / "evidence/SparkSmoke.scala"
    spark_smoke.write_text(
        "import java.awt.geom.AffineTransform\n"
        "import edu.ucr.cs.bdlab.beast.geolite.RasterMetadata\n"
        "import edu.ucr.cs.bdlab.raptor.AidealScalaAliases0004\n"
        "object GeoJobMain { def main(args: Array[String]): Unit = {\n"
        " val m = new RasterMetadata(0, 0, 10, 12, 4, 5, 4326, new AffineTransform())\n"
        " assert(AidealScalaAliases0004.getRasterWidth(m) == m.rasterWidth)\n"
        " assert(AidealScalaAliases0004.getRasterHeight(m) == m.rasterHeight)\n"
        " assert(AidealScalaAliases0004.getTotalTiles(m) == m.numTiles)\n"
        " println(\"__CHECK__ alias-runtime-ok\"); println(\"__DONE__\")\n"
        "} }\n")
    spark_work = package / "evidence/spark-smoke-work"
    spark_result = run([
        args.python, study / "rdpro/scripts/run_spark_scala.py",
        "--java", args.java, "--classpath-file", package / "runtime/rdpro-classpath-alias.json",
        "--work", spark_work, "--scala-file", spark_smoke,
    ], cwd=package, timeout=600)
    if "__CHECK__ alias-runtime-ok" not in spark_result["stdout"]:
        raise ValueError("Installed alias failed the actual Spark executor smoke check")
    atomic_json(package / "evidence/spark_runtime_smoke.json", spark_result)

    interfaces = {
        "scala:edu.ucr.cs.bdlab.beast.geolite.RasterMetadata.rasterWidth":
            "Installed alias: `edu.ucr.cs.bdlab.raptor.AidealScalaAliases0004.getRasterWidth(meta: RasterMetadata): Int`.",
        "scala:edu.ucr.cs.bdlab.beast.geolite.RasterMetadata.rasterHeight":
            "Installed alias: `edu.ucr.cs.bdlab.raptor.AidealScalaAliases0004.getRasterHeight(meta: RasterMetadata): Int`.",
        "scala:edu.ucr.cs.bdlab.beast.geolite.RasterMetadata.numTiles":
            "Installed alias: `edu.ucr.cs.bdlab.raptor.AidealScalaAliases0004.getTotalTiles(meta: RasterMetadata): Int`.",
    }
    if not set(interfaces) <= set(ids):
        raise ValueError("Alias interfaces target APIs outside the selected bank")
    atomic_json(package / "treatment/alias_interfaces.json", interfaces)
    admission = {
        "schema": "aideal.rdpro_scala_alias_admission.v1", "status": "validated_installable",
        "treatment_sha256": treatment["treatment_sha256"], "selected_targets": 261,
        "aliases": 3, "source_manifest": bind(treatment_path),
        "executable_receipt": bind(executable_receipt), "provider_calls": 0,
    }
    atomic_json(package / "treatment/ADMISSION.json", admission)
    installed_validation = {
        "schema": "aideal.rdpro_scala_installed_alias_validation.v1", "status": "validated",
        "jar": bind(alias_jar), "classpath": bind(package / "runtime/rdpro-classpath-alias.json"),
        "paired_checks": paired, "spark_runtime_smoke": bind(package / "evidence/spark_runtime_smoke.json"),
        "executable_validation": bind(copied_receipt), "provider_calls": 0,
        "evaluation_trials": 0,
    }
    atomic_json(package / "runtime/RUNTIME_RECEIPT.json", installed_validation)

    base_command = original["runtime"]["command"]
    command = base_command.replace(str(classpath_source),
                                   str(package / "runtime/rdpro-classpath-alias.json"))
    if str(package / "runtime/rdpro-classpath-alias.json") not in command:
        raise ValueError("Could not bind the installed alias classpath")
    runtime_files = [row for row in original["runtime"]["files"]
                     if row["path"] != str(classpath_source)]
    runtime_files.extend([
        bind(package / "runtime/rdpro-classpath-alias.json"), bind(alias_jar),
        bind(package / "runtime/RUNTIME_RECEIPT.json"), bind(copied_receipt),
        bind(package / "evidence/spark_runtime_smoke.json"),
        bind(package / "treatment/TREATMENT_MANIFEST.json"),
        bind(package / "treatment/ADMISSION.json"),
        bind(package / "treatment/alias_interfaces.json"), bind(copied_source),
        bind(installed_source),
    ])
    runner_binding = bind(package / "operator/matched_alias_repairs_v3.py")
    specs = {}
    for condition, choice in CONDITIONS.items():
        spec = {
            "schema": 1, "condition": condition, "paper_condition": choice["paper"],
            "library": "rdpro_scala", "bank": "rdpro_scala", "trials": 1, "mode": "live",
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
            "frozen_inputs": {"api_manifest": bind(package / "review/selected_manifest.json"),
                              "repair_runner": runner_binding,
                              "alias_treatment": {"manifest": bind(package / "treatment/TREATMENT_MANIFEST.json"),
                                                  "admission": bind(package / "treatment/ADMISSION.json"),
                                                  "interfaces": bind(package / "treatment/alias_interfaces.json"),
                                                  "runtime": bind(package / "runtime/RUNTIME_RECEIPT.json")}},
            "initial_round_plan": {"decision": "fresh_r0_required",
                                   "fresh_r0_targets": 261, "imported_outcomes": 0},
        }
        if choice["readme"]:
            spec["generated_readme"] = generated["generated_readme"]
        path = package / "specs" / f"rdpro_scala.{condition}.json"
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
        "schema": "aideal.rdpro_scala_alias_prepare_twice.v1", "status": "prepared_twice",
        "runs": prepare_runs, "provider_calls": 0, "evaluation_trials": 0})
    files = {str(path.relative_to(package)): sha(path) for path in sorted(package.rglob("*"))
             if path.is_file() and path.name != "PACKAGE_MANIFEST.json"}
    manifest = {
        "schema": "aideal.rdpro_scala_alias_arms_package.v1", "status": "prepared_not_launched",
        "namespace": output_root.name, "conditions": {k: v["paper"] for k, v in CONDITIONS.items()},
        "targets_per_condition": 261, "treatment_sha256": treatment["treatment_sha256"],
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
