#!/usr/bin/env python3
"""Freeze the available validated SedonaDB treatment conditions without model calls.

Inputs are the already reviewed 217-target Original/D1 specifications and one
runtime manifest produced after native alias/hint builds and paired controls.
The builder never edits the pinned source, builds a wheel, calls a provider, or
runs an evaluation target.  It creates only specs justified by admitted
factors, prepares each twice, and rejects any non-deterministic launch receipt.
"""
from __future__ import annotations

from argparse import ArgumentParser
import ast
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time

from scripts.sedonadb.build_treatment_runtimes import alias_resources
from scripts.sedonadb.validate_alias_runtimes import verify_alias_validation
from scripts.sedonadb.python_entrypoint import (
    python_entrypoint_artifacts,
    verify_python_entrypoint,
)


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
ALIAS_ADMISSION_SCHEMA = "aideal.sedonadb_alias_admission.v1"
HINT_ADMISSION_SCHEMA = "aideal.sedonadb_hint_admission.v1"
RUNTIME_RECEIPT_SCHEMA = "aideal.sedonadb_treatment_runtime.v1"
COMMAND_SMOKE_SCHEMA = "aideal.sedonadb_final_command_smoke.v1"
BASE_DERIVATION_SCHEMA = "aideal.sedonadb_matched_base_derivation.v1"

# These fields identify the document presented to the audience or the output
# namespace.  Every other base-spec field must match byte-for-byte between the
# Original and D1 conditions.  Adding a field here is a protocol change and
# therefore requires explicit review rather than silently widening the match.
DOCUMENT_OR_NAMESPACE_FIELDS = {
    "condition", "paper_condition", "output", "namespace_root",
    "generated_readme", "document_bindings",
}
PRIOR_OUTCOME_PREFIXES = ("predecessor", "imported")


def reject_prior_outcome_fields(spec: dict) -> None:
    """Prevent the shared runner from importing any earlier audience outcome."""
    blocked = sorted(key for key in spec
                     if key.lower().startswith(PRIOR_OUTCOME_PREFIXES))
    if blocked:
        raise ValueError("Fresh R0 base contains prior-outcome fields: "
                         + ", ".join(blocked))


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


def verify_repair_policy(value: object) -> dict:
    """Require the bound shared-runner policy to stop after R2.

    Parse the literal without executing the module so a changed repair budget
    is rejected before any paid evaluation begins.
    """
    value = verify_binding(value)
    tree = ast.parse(Path(value["path"]).read_text(), filename=value["path"])
    policies = []
    for statement in tree.body:
        if (isinstance(statement, ast.Assign)
                and any(isinstance(target, ast.Name) and target.id == "POLICY"
                        for target in statement.targets)):
            try:
                policies.append(ast.literal_eval(statement.value))
            except (ValueError, TypeError, SyntaxError) as exc:
                raise ValueError("Repair POLICY must be a literal dictionary") from exc
    if (len(policies) != 1 or not isinstance(policies[0], dict)
            or policies[0].get("version") != "matched-native-repair-3"
            or type(policies[0].get("max_repairs")) is not int
            or policies[0]["max_repairs"] != 2):
        raise ValueError("Treatment evaluation requires exactly R0, R1, and R2")
    return policies[0]


def verify_artifact_binding(value: object) -> dict:
    """Verify a workflow binding, which may additionally record byte length."""
    if (not isinstance(value, dict) or not {"path", "sha256"} <= set(value)
            or set(value) - {"path", "sha256", "bytes"}):
        raise ValueError("Expected an artifact binding")
    path = Path(value["path"]).resolve(strict=True)
    if (not path.is_file() or sha(path) != value["sha256"]
            or ("bytes" in value and path.stat().st_size != value["bytes"])):
        raise ValueError("Bound artifact is missing or changed: " + str(path))
    return value


def same_binding(left: object, right: object) -> bool:
    return (isinstance(left, dict) and isinstance(right, dict)
            and left.get("path") == right.get("path")
            and left.get("sha256") == right.get("sha256"))


def json_digest(value: object) -> str:
    """Hash a JSON value using the record-sealing representation."""
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def verify_sealed(value: object, *, schema: str, status: str) -> dict:
    if (not isinstance(value, dict) or value.get("schema") != schema
            or value.get("status") != status
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})):
        raise ValueError(f"Changed or unsupported {schema} record")
    return value


def verify_base_derivation(path: Path, original: Path, generated: Path,
                           selected_sha256: str) -> dict:
    """Bind how condition-specific prior-result references were normalized."""
    value = verify_sealed(
        load(path.resolve(strict=True)), schema=BASE_DERIVATION_SCHEMA,
        status="matched")
    if (value.get("outputs") != {
            "original": bind(original.resolve(strict=True)),
            "generated_d1": bind(generated.resolve(strict=True)),
            }
            or value.get("selected_manifest", {}).get("sha256") != selected_sha256
            or value.get("normalized_field") != "reference_bindings"
            or value.get("normalization") != "verified_exact_union"
            or value.get("execution_fields_changed") is not False
            or value.get("audience_resources_changed") is not False
            or value.get("prior_results_exposed_to_audience") is not False
            or value.get("provider_calls") != 0
            or value.get("evaluation_trials") != 0):
        raise ValueError("Matched-base derivation does not justify this exact pair")
    for ref in [*value.get("source_specs", {}).values(),
                value.get("development_split"), value.get("selected_manifest")]:
        verify_binding(ref)
    return value


def verify_tree(ref: object, root: str, expected: str) -> None:
    """Replay a saved runtime-tree manifest against the current site tree."""
    ref = verify_binding(ref)
    value = load(Path(ref["path"]))
    directory = Path(root).resolve(strict=True)
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError("Runtime site-packages must be a real directory")
    rows = value.get("files")
    if (value.get("schema") != "aideal.runtime_tree.v1"
            or Path(value.get("root", "")).resolve(strict=True) != directory
            or value.get("tree_sha256") != expected
            or not isinstance(rows, list) or not rows):
        raise ValueError("Runtime tree manifest is incomplete or mismatched")
    observed, names = [], set()
    for row in rows:
        relative = row.get("path") if isinstance(row, dict) else None
        if (not isinstance(relative, str) or not relative or relative in names
                or Path(relative).is_absolute() or ".." in Path(relative).parts):
            raise ValueError("Runtime tree manifest contains an unsafe path")
        item = directory / relative
        if (not item.is_file() or item.is_symlink()
                or sha(item) != row.get("sha256")):
            raise ValueError("Runtime tree file is missing or changed: " + relative)
        names.add(relative)
        observed.append([relative, row["sha256"]])
    current = []
    for item in sorted(directory.rglob("*")):
        if (not item.is_file() or item.is_symlink() or "__pycache__" in item.parts
                or item.suffix in {".pyc", ".pyo"}):
            continue
        current.append(item.relative_to(directory).as_posix())
    if set(current) != names or json_digest(observed) != expected:
        raise ValueError("Runtime site-packages tree changed after admission")


def _bound_records(files: list[dict], schema: str) -> list[tuple[dict, dict]]:
    records = []
    for ref in files:
        try:
            value = load(Path(ref["path"]))
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict) and value.get("schema") == schema:
            records.append((ref, value))
    return records


def verify_alias_admission(ref: object, *, combined_expected: bool) -> dict:
    ref = verify_binding(ref)
    value = verify_sealed(load(Path(ref["path"])), schema=ALIAS_ADMISSION_SCHEMA,
                          status="validated")
    if (value.get("provider_calls") != 0 or value.get("evaluation_trials") != 0
            or not isinstance(value.get("checks"), int) or value["checks"] <= 0):
        raise ValueError("Alias admission lacks a positive offline validation")
    for key in ("build", "candidate", "validation"):
        verify_binding(value.get(key))
    validation = verify_sealed(
        load(Path(value["validation"]["path"])),
        schema="aideal.sedonadb_alias_runtime_validation.v1", status="validated")
    replayed = verify_alias_validation(
        Path(value["validation"]["path"]),
        Path(value["build"]["path"]),
        Path(value["candidate"]["path"]),
    )
    if replayed != validation:
        raise ValueError("Alias admission replay differs from its saved validation")
    expected_executions = {"baseline", "alias"} | \
        ({"combined"} if combined_expected else set())
    if (validation.get("build") != value["build"]
            or validation.get("candidate") != value["candidate"]
            or validation.get("provider_calls") != 0
            or validation.get("evaluation_trials") != 0
            or len(validation.get("checks", [])) != value["checks"]
            or not validation.get("checks")
            or not all(row.get("valid") is True for row in validation["checks"])
            or set(validation.get("executions", {})) != expected_executions):
        raise ValueError("Alias admission does not replay exact paired controls")
    for execution in validation["executions"].values():
        for item in execution.values():
            verify_binding(item)
    return value


def _verify_hint_control(ref: dict) -> dict:
    ref = verify_binding(ref)
    value = verify_sealed(
        load(Path(ref["path"])), schema="aideal.source_hint_control_validation.v1",
        status="validated")
    if (value.get("provider_calls") != 0
            or value.get("installation_performed") is not False
            or not value.get("checks")
            or not all(row.get("valid") is True for row in value["checks"])
            or not isinstance(value.get("records"), list) or not value["records"]):
        raise ValueError("Source-hint paired controls are incomplete")
    for key in ("proposal", "plan"):
        verify_artifact_binding(value.get(key))
    for item in value.get("artifacts", []):
        # workflow bindings may include a byte count in addition to path/hash.
        verify_artifact_binding(item)
    for row in value["records"]:
        for key in ("request", "process", "stdout", "stderr"):
            verify_artifact_binding(row.get(key))
    return value


def verify_hint_admission(ref: object, *, combined_expected: bool) -> dict:
    ref = verify_binding(ref)
    value = verify_sealed(load(Path(ref["path"])), schema=HINT_ADMISSION_SCHEMA,
                          status="validated")
    if (value.get("provider_calls") != 0 or value.get("evaluation_trials") != 0
            or not isinstance(value.get("checks"), int) or value["checks"] <= 0):
        raise ValueError("Hint admission lacks positive paired controls")
    for key in ("build", "proposal", "hint_only_validation"):
        verify_binding(value.get(key))
    first = _verify_hint_control(value["hint_only_validation"])
    second = None
    if combined_expected:
        verify_binding(value.get("combined_validation"))
        second = _verify_hint_control(value["combined_validation"])
    elif value.get("combined_validation") is not None:
        raise ValueError("Hint-only admission unexpectedly binds combined controls")
    control_checks = len(first["checks"]) + (len(second["checks"]) if second else 0)
    if (not same_binding(first.get("proposal"), value["proposal"])
            or (second is not None
                and not same_binding(second.get("proposal"), value["proposal"]))
            or control_checks != value["checks"]):
        raise ValueError("Hint admission does not bind both exact runtime controls")
    return value


def verify_command_smoke(ref: object, runtime_commands: dict[str, str]) -> dict:
    ref = verify_binding(ref)
    value = verify_sealed(load(Path(ref["path"])), schema=COMMAND_SMOKE_SCHEMA,
                          status="validated")
    if (value.get("provider_calls") != 0 or value.get("evaluation_trials") != 0):
        raise ValueError("Final command smoke unexpectedly contains measured work")
    for key in ("development_ledger", "program", "requested_target"):
        verify_binding(value.get(key))
    rows = value.get("runtimes")
    if (not isinstance(rows, list)
            or {row.get("runtime") for row in rows} != set(runtime_commands)
            or len(rows) != len(runtime_commands)):
        raise ValueError("Final command smoke does not cover every admitted runtime")
    program = shlex.quote(value["program"]["path"])
    for row in rows:
        template = runtime_commands[row["runtime"]]
        expected_command = template.replace('"{test_file}"', program)
        if (row.get("returncode") != 0 or not isinstance(row.get("command"), str)
                or row["command"] != expected_command):
            raise ValueError("Final runtime command did not pass its smoke test")
        stdout = verify_binding(row.get("stdout"))
        verify_binding(row.get("stderr"))
        if "__DONE__" not in Path(stdout["path"]).read_text():
            raise ValueError("Final command smoke lacks the executor completion marker")
    return value


def frozen_runtime_command(receipt: dict) -> str:
    """Reconstruct the only admitted command from structured runtime inputs."""
    python = verify_python_entrypoint(receipt.get("python"))
    launcher = verify_binding(receipt.get("runtime_launcher"))
    helper = verify_binding(receipt.get("runtime_helper"))
    site = Path(receipt.get("site_packages", "")).resolve(strict=True)
    tree_sha = receipt.get("site_packages_tree_sha256")
    if not re.fullmatch(r"[0-9a-f]{64}", str(tree_sha or "")):
        raise ValueError("Runtime command lacks an exact site-tree identity")
    values = [
        shlex.quote(python["path"]), shlex.quote(launcher["path"]),
        "--site", shlex.quote(str(site)), "--site-sha256", tree_sha,
        "--helper", shlex.quote(helper["path"]),
    ]
    alias_map = receipt.get("alias_map")
    if alias_map is not None:
        alias_map = verify_binding(alias_map)
        values.extend(["--alias-map", shlex.quote(alias_map["path"]),
                       "--alias-map-sha256", alias_map["sha256"]])
    return " ".join(values) + ' "{test_file}"'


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
    factors = value.get("available_factors")
    if (not isinstance(factors, list) or not factors
            or len(factors) != len(set(factors))
            or not set(factors) <= {"alias", "hint"}):
        raise ValueError("Runtime manifest lacks an explicit nonempty factor set")
    expected_runtimes = ({"alias"} if "alias" in factors else set()) | \
        ({"hint"} if "hint" in factors else set())
    if set(factors) == {"alias", "hint"}:
        expected_runtimes.add("combined")
    if (not isinstance(value, dict) or value.get("schema") != SCHEMA
            or value.get("status") != "validated"
            or value.get("selected_manifest_sha256") != selected_sha256
            or not re.fullmatch(r"[0-9a-f]{40}", str(value.get("source_revision", "")))
            or set(value.get("runtimes", {})) != expected_runtimes):
        raise ValueError("Runtime manifest is not a validated exact-bank SedonaDB package")
    alias_ref = alias_map_ref = None
    interfaces = {}
    if "alias" in factors:
        alias_ref = verify_binding(value.get("alias_interfaces"))
        interfaces = load(Path(alias_ref["path"]))
        if (not isinstance(interfaces, dict) or not interfaces
                or not set(interfaces) <= set(ids)
                or any(not isinstance(text, str) or not text.strip() or len(text) > 4000
                       for text in interfaces.values())):
            raise ValueError("Alias interfaces are empty, unsafe, or outside the selected bank")
        alias_map_ref = verify_binding(value.get("alias_map"))
        alias_map = load(Path(alias_map_ref["path"]))
        if (not isinstance(alias_map, dict)
                or set(alias_map) != {"schema_version", "aliases_by_target"}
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
    elif any(value.get(key) is not None for key in
             ("alias_interfaces", "alias_map", "alias_treatment",
              "alias_treatment_sha256")):
        raise ValueError("Alias artifacts exist although the alias factor is unavailable")
    alias_sha = value.get("alias_treatment_sha256")
    hint_sha = value.get("hint_treatment_sha256")
    if (("alias" in factors) != bool(re.fullmatch(r"[0-9a-f]{64}", str(alias_sha or "")))
            or ("hint" in factors) != bool(
                re.fullmatch(r"[0-9a-f]{64}", str(hint_sha or "")))):
        raise ValueError("Runtime manifest lacks exact alias/hint treatment identities")
    if "alias" in factors:
        verify_binding(value.get("alias_treatment"))
    hint_ref = None
    hint_admission = None
    if "hint" in factors:
        hint_ref = verify_binding(value.get("hint_validation"))
        hint_admission = verify_hint_admission(
            hint_ref, combined_expected="combined" in expected_runtimes)
    elif value.get("hint_validation") is not None:
        raise ValueError("Hint validation exists although the hint factor is unavailable")
    all_files = []
    for runtime in value["runtimes"].values():
        if isinstance(runtime, dict) and isinstance(runtime.get("files"), list):
            all_files.extend(runtime["files"])
    alias_admission = None
    alias_admission_ref = None
    alias_records = _bound_records(all_files, ALIAS_ADMISSION_SCHEMA)
    if "alias" in factors:
        if len({ref["path"] for ref, _ in alias_records}) != 1:
            raise ValueError("Runtime package must bind one exact alias admission")
        alias_admission_ref, _ = alias_records[0]
        alias_admission = verify_alias_admission(
            alias_admission_ref, combined_expected="combined" in expected_runtimes)
        alias_candidate = load(Path(value["alias_treatment"]["path"]))
        if (alias_admission.get("candidate") != value["alias_treatment"]
                or alias_candidate.get("sha256") != alias_sha):
            raise ValueError("Alias admission does not bind its exact treatment")
    elif alias_records:
        raise ValueError("Alias admission is present without the alias factor")
    if "hint" in factors:
        hint_proposal = load(Path(hint_admission["proposal"]["path"]))
        if hint_proposal.get("sha256") != hint_sha:
            raise ValueError("Hint admission does not bind its exact treatment")
    if (alias_admission is not None and hint_admission is not None
            and alias_admission.get("build") != hint_admission.get("build")):
        raise ValueError("Alias and hint admissions do not share one exact native build")
    smoke_refs = set()
    for name, runtime in value["runtimes"].items():
        aliases, hints = RUNTIME_FLAGS[name]
        if (not isinstance(runtime, dict) or runtime.get("status") != "verified"
                or runtime.get("aliases_installed") is not aliases
                or runtime.get("native_hints_installed") is not hints
                or runtime.get("alias_treatment_sha256") != (alias_sha if aliases else None)
                or runtime.get("hint_treatment_sha256") != (hint_sha if hints else None)
                or not isinstance(runtime.get("command"), str)
                or "{test_file}" not in runtime["command"]
                or not isinstance(runtime.get("files"), list)
                or not runtime["files"]):
            raise ValueError("Invalid treatment runtime contract: " + name)
        receipt_ref = verify_binding(runtime.get("receipt"))
        for ref in runtime["files"]:
            verify_binding(ref)
        paths = [ref["path"] for ref in runtime["files"]]
        if len(paths) != len(set(paths)) or receipt_ref not in runtime["files"]:
            raise ValueError("Runtime files contain duplicates or omit their receipt")
        receipt = verify_sealed(
            load(Path(receipt_ref["path"])), schema=RUNTIME_RECEIPT_SCHEMA,
            status="verified")
        if (receipt.get("kind") != name
                or receipt.get("source_revision") != value["source_revision"]
                or receipt.get("provider_calls") != 0
                or receipt.get("evaluation_trials") != 0):
            raise ValueError("Runtime receipt does not match the frozen treatment")
        for key in ("wheel", "extension", "preflight", "site_packages_tree_manifest",
                    "final_command_smoke", "python_entrypoint_helper", "runtime_launcher",
                    "runtime_helper"):
            exact = verify_binding(receipt.get(key))
            if exact not in runtime["files"]:
                raise ValueError("Runtime files omit a receipt-bound artifact: " + key)
        python = verify_python_entrypoint(receipt.get("python"))
        for exact in python_entrypoint_artifacts(python):
            if exact not in runtime["files"]:
                raise ValueError(
                    "Runtime files omit a Python entrypoint artifact: " + exact["path"])
        verify_tree(receipt["site_packages_tree_manifest"], receipt.get("site_packages", ""),
                    receipt.get("site_packages_tree_sha256", ""))
        smoke_refs.add((receipt["final_command_smoke"]["path"],
                        receipt["final_command_smoke"]["sha256"]))
        if aliases:
            if receipt.get("alias_map") != value["alias_map"]:
                raise ValueError("Alias runtime receipt binds another alias map")
            if receipt.get("alias_validation") != alias_admission_ref:
                raise ValueError("Alias runtime receipt binds another validation")
        elif (receipt.get("alias_validation") is not None
              or receipt.get("alias_map") is not None):
            raise ValueError("Hint-only receipt unexpectedly binds alias artifacts")
        if hints:
            if receipt.get("hint_validation") != hint_ref:
                raise ValueError("Hint runtime receipt binds another validation")
        elif receipt.get("hint_validation") is not None:
            raise ValueError("Alias-only receipt unexpectedly binds hint validation")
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
        if runtime["command"] != frozen_runtime_command(receipt):
            raise ValueError("Runtime command differs from its exact bound inputs")
    if len(smoke_refs) != 1:
        raise ValueError("Treatment runtimes do not share one final-command smoke")
    smoke_path, smoke_sha = smoke_refs.pop()
    verify_command_smoke(
        {"path": smoke_path, "sha256": smoke_sha},
        {name: runtime["command"] for name, runtime in value["runtimes"].items()},
    )
    return value


def verify_matched_base_specs(original: dict, generated: dict) -> None:
    """Require identical execution settings outside reviewed document fields."""
    original_fixed = {key: item for key, item in original.items()
                      if key not in DOCUMENT_OR_NAMESPACE_FIELDS}
    generated_fixed = {key: item for key, item in generated.items()
                       if key not in DOCUMENT_OR_NAMESPACE_FIELDS}
    if original_fixed != generated_fixed:
        differing = sorted({*original_fixed, *generated_fixed} - {
            key for key in original_fixed
            if key in generated_fixed and original_fixed[key] == generated_fixed[key]
        })
        raise ValueError("Original/D1 execution settings differ: " + ", ".join(differing))


def freeze_alias_interfaces(manifest: dict, destination: Path) -> dict:
    """Bind complete audience instructions to the names proven by the native controls."""
    rows = load(Path(verify_binding(manifest["alias_treatment"])["path"]))["aliases"]
    names, descriptions = alias_resources(rows)
    installed = load(Path(verify_binding(manifest["alias_map"])["path"]))["aliases_by_target"]
    if not rows or names != installed:
        raise ValueError("Proposed alias names differ from the installed SQL map")
    if any(len(text) > 4000 for text in descriptions.values()):
        raise ValueError("Complete alias instructions exceed the audience limit")
    reference = verify_binding(manifest["alias_interfaces"])
    saved = load(Path(reference["path"]))
    if saved == descriptions:
        return reference
    # Earlier builds saved only the last description for each target. Reuse
    # their validated wheels, preserve the receipt, and bind the complete text
    # in the new evaluation package. Reject any other unexplained difference.
    last_per_target = {row["target_function"]: row for row in rows}
    if saved != alias_resources(last_per_target.values())[1]:
        raise ValueError("Saved alias descriptions disagree with the validated proposals")
    if destination.exists() or destination.is_symlink():
        raise FileExistsError(destination)
    atomic_json(destination, descriptions)
    return bind(destination)


def build_specs(original: dict, generated: dict, ids: list[str], selected_ref: dict,
                runtime_manifest: dict, runtime_ref: dict, output_root: Path,
                runner_ref: dict, adapter_ref: dict,
                repair_context_ref: dict, derivation_ref: dict) -> dict[str, dict]:
    """Construct the six exact-bank specs without touching their output roots."""
    verify_repair_policy(repair_context_ref)
    if original.get("api_ids") != ids or generated.get("api_ids") != ids:
        raise ValueError("Original/D1 specifications do not share the selected bank")
    if original.get("generated_readme") is not None or not generated.get("generated_readme"):
        raise ValueError("Original/D1 documentation assignments are inconsistent")
    verify_matched_base_specs(original, generated)
    for value in (original, generated):
        reject_prior_outcome_fields(value)
        if value.get("library") != "sedonadb" or value.get("trials") != 1:
            raise ValueError("Expected one-trial SedonaDB base specifications")
    audience_aliases = None
    if "alias" in runtime_manifest["runtimes"]:
        audience_aliases = freeze_alias_interfaces(
            runtime_manifest, Path(runtime_ref["path"]).parent / "audience_alias_interfaces.json")
    specs = {}
    for condition, choice in CONDITIONS.items():
        if choice["runtime"] not in runtime_manifest["runtimes"]:
            continue
        base = generated if choice["readme"] else original
        spec = deepcopy(base)
        # Earlier result references are development provenance, never audience
        # context.  Keep their verified derivation in the runtime file ledger,
        # but remove both the references and derivation metadata from live specs.
        spec.pop("reference_bindings", None)
        spec.pop("base_spec_derivation", None)
        runtime = deepcopy(runtime_manifest["runtimes"][choice["runtime"]])
        runtime["files"] = list(runtime["files"])
        for ref in (runtime_ref, runner_ref, adapter_ref, repair_context_ref,
                    derivation_ref):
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
        reject_prior_outcome_fields(spec)
        if RUNTIME_FLAGS[choice["runtime"]][0]:
            spec["alias_interfaces"] = audience_aliases
            if audience_aliases not in runtime["files"]:
                runtime["files"].append(audience_aliases)
        else:
            spec.pop("alias_interfaces", None)
        specs[condition] = spec
    return specs


def verify_spec_runtime_files(spec: dict) -> None:
    """Fail if any hash-bound runtime/controller input changed after freezing."""
    runtime = spec.get("runtime", {})
    files = runtime.get("files")
    if not isinstance(files, list) or not files:
        raise ValueError("Frozen condition lacks runtime artifact bindings")
    for ref in files:
        verify_binding(ref)


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--original-spec", type=Path, required=True)
    parser.add_argument("--generated-spec", type=Path, required=True)
    parser.add_argument("--base-derivation", type=Path, required=True)
    parser.add_argument("--selected-manifest", type=Path, required=True)
    parser.add_argument("--runtime-manifest", type=Path, required=True)
    parser.add_argument("--shared-runner", type=Path, required=True)
    parser.add_argument("--repair-context", type=Path, required=True)
    parser.add_argument("--adapter", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--output-root", type=Path, required=True)
    args = parser.parse_args()
    package = args.package.absolute()
    output_root = args.output_root.absolute()
    if package.exists() or output_root.exists():
        raise FileExistsError("Package and evaluation output roots must both be new")
    for path in (args.original_spec, args.generated_spec, args.base_derivation,
                 args.selected_manifest,
                 args.runtime_manifest, args.shared_runner, args.repair_context,
                 args.adapter, args.python):
        path.resolve(strict=True)
    package.mkdir(parents=True)
    for folder in ("operator", "review", "runtime", "specs", "evidence"):
        (package / folder).mkdir()
    shutil.copy2(Path(__file__), package / "build_package.py")
    shutil.copy2(args.adapter, package / "operator/matched_treatment_repairs.py")
    shutil.copy2(args.shared_runner, package / "operator/matched_alias_repairs_v3.py")
    shutil.copy2(args.repair_context, package / "operator/repair_context.py")
    shutil.copy2(args.selected_manifest, package / "review/selected_manifest.json")
    shutil.copy2(args.runtime_manifest, package / "runtime/RUNTIMES.json")
    shutil.copy2(args.base_derivation, package / "evidence/BASE_DERIVATION.json")
    ids = selected_ids(package / "review/selected_manifest.json")
    selected_ref = bind(package / "review/selected_manifest.json")
    runtime_ref = bind(package / "runtime/RUNTIMES.json")
    derivation_ref = bind(package / "evidence/BASE_DERIVATION.json")
    verify_base_derivation(
        package / "evidence/BASE_DERIVATION.json", args.original_spec,
        args.generated_spec, selected_ref["sha256"])
    runtimes = validated_runtimes(package / "runtime/RUNTIMES.json", ids,
                                  selected_ref["sha256"])
    runner_ref = bind(package / "operator/matched_alias_repairs_v3.py")
    adapter_ref = bind(package / "operator/matched_treatment_repairs.py")
    repair_context_ref = bind(package / "operator/repair_context.py")
    specs = build_specs(load(args.original_spec), load(args.generated_spec), ids,
                        selected_ref, runtimes, runtime_ref, output_root,
                        runner_ref, adapter_ref, repair_context_ref, derivation_ref)
    spec_paths = {}
    for condition, spec in specs.items():
        path = package / "specs" / f"sedonadb.{condition}.json"
        atomic_json(path, spec)
        spec_paths[condition] = path
    prepare_runs = []
    for number in (1, 2):
        rows = []
        for condition, spec_path in spec_paths.items():
            verify_spec_runtime_files(load(spec_path))
            result = run([args.python, package / "operator/matched_treatment_repairs.py",
                          "--spec", spec_path, "--prepare"], cwd=package)
            verify_spec_runtime_files(load(spec_path))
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
    for condition in specs:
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
        "conditions": {name: CONDITIONS[name]["paper"] for name in specs},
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
