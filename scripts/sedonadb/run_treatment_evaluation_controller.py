#!/usr/bin/env python3
"""Wait for validated SedonaDB treatments, freeze, and evaluate them safely.

The controller owns one fresh package, one fresh evaluation namespace, and one
provider worker at a time.  It waits for the native admission receipt, derives
matched Original/D1 base specs, invokes the no-provider freeze, and then launches
only the conditions supported by the admitted alias/hint factors.  Before each
condition it waits for a stable free slot under a configured host-wide provider
cap.  Existing stable rounds are resumable; no baseline answer is imported.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import threading
import time

from scripts.sedonadb.python_entrypoint import (
    describe_python_entrypoint,
    python_entrypoint_path,
    verify_python_entrypoint,
)


SCHEMA = "aideal.sedonadb_treatment_evaluation_controller.v1"
ADMISSION_SCHEMA = "aideal.sedonadb_treatment_admission_driver.v1"
ADMISSION_STOP_SCHEMA = "aideal.sedonadb_treatment_admission_stop.v1"
PACKAGE_SCHEMA = "aideal.sedonadb_treatment_conditions_package.v1"
DERIVATION_SCHEMA = "aideal.sedonadb_matched_base_derivation.v1"
OWNERSHIP_SCHEMA = "aideal.sedonadb_treatment_freeze_ownership.v1"
RESUME_SCHEMA = "aideal.sedonadb_provider_resume_counter.v1"
CONTROLLER_OWNER_SCHEMA = "aideal.sedonadb_controller_owner.v1"
SLOT_CONFIG_SCHEMA = "aideal.provider_slot_configuration.v1"
CONDITIONS = {
    "aliases": "A",
    "error_hints": "H",
    "readme_alias": "D1+A",
    "readme_error_hints": "D1+H",
    "alias_error_hints": "A+H",
    "combined": "D1+A+H",
}
DEFAULT_ORDER = list(CONDITIONS)
ACTIVE: subprocess.Popen | None = None
STOP = threading.Event()


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(path: Path) -> dict[str, str]:
    raw = Path(path)
    if not raw.is_absolute() or raw.is_symlink():
        raise ValueError("Bound controller input must be a regular file: " + str(path))
    path = raw.resolve(strict=True)
    if not path.is_file():
        raise ValueError("Bound controller input must be a regular file: " + str(path))
    return {"path": str(path), "sha256": sha(path)}


def verify_binding(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != {"path", "sha256"}:
        raise ValueError("Expected one exact file binding")
    raw = Path(value["path"])
    if not raw.is_absolute() or raw.is_symlink():
        raise ValueError("Bound controller input changed: " + str(raw))
    path = raw.resolve(strict=True)
    if not path.is_file() or sha(path) != value["sha256"]:
        raise ValueError("Bound controller input changed: " + str(path))
    return value


def bind_executable(path: Path) -> dict:
    """Bind a venv executable path while preserving its package context."""
    return describe_python_entrypoint(path)


def verify_executable(value: object) -> dict:
    return verify_python_entrypoint(value)


def json_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def seal(value: dict) -> dict:
    value = dict(value)
    value["sha256"] = json_digest(value)
    return value


def load(path: Path):
    return json.loads(path.read_text())


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def load_plan(path: Path) -> dict:
    value = load(path.resolve(strict=True))
    required = {
        "schema", "release_root", "release_files", "controller_python", "key_file",
        "controller_root", "admission_complete", "original_spec",
        "generated_spec", "development_split", "selected_manifest",
        "shared_runner", "repair_context", "base_specs_root", "package",
        "output_root", "provider_slots_root", "provider_capacity",
        "poll_seconds", "stable_samples",
        "wait_seconds", "provider_resume_limit", "provider_resume_delay_seconds",
        "worker_markers", "condition_order",
    }
    if not isinstance(value, dict) or set(value) != required or value["schema"] != SCHEMA:
        raise ValueError("Unknown or incomplete SedonaDB evaluation-controller plan")
    for field in ("release_root", "controller_python", "key_file", "controller_root",
                  "admission_complete", "base_specs_root", "package", "output_root",
                  "provider_slots_root"):
        if field == "controller_python":
            continue
        if (not isinstance(value[field], str) or not value[field].strip()
                or not Path(value[field]).is_absolute()):
            raise ValueError("Plan path is empty: " + field)
    if (type(value["provider_capacity"]) is not int or value["provider_capacity"] < 1
            or type(value["poll_seconds"]) not in (int, float)
            or value["poll_seconds"] < 1
            or type(value["stable_samples"]) is not int
            or value["stable_samples"] < 1
            or type(value["wait_seconds"]) is not int
            or value["wait_seconds"] < 1
            or type(value["provider_resume_limit"]) is not int
            or value["provider_resume_limit"] < 0
            or type(value["provider_resume_delay_seconds"]) not in (int, float)
            or value["provider_resume_delay_seconds"] < 1):
        raise ValueError("Invalid provider wait settings")
    for field in ("original_spec", "generated_spec", "development_split",
                  "selected_manifest", "shared_runner", "repair_context"):
        verify_binding(value[field])
    verify_executable(value["controller_python"])
    release = Path(value["release_root"]).resolve(strict=True)
    controller_python = python_entrypoint_path(value["controller_python"])
    raw_key_file = Path(value["key_file"])
    if raw_key_file.is_symlink():
        raise ValueError("Credential file may not be a symlink")
    key_file = raw_key_file.resolve(strict=True)
    if (not release.is_dir() or not controller_python.is_file()
            or not key_file.is_file()):
        raise ValueError("Pinned release, Python, and credential file must exist")
    files = value["release_files"]
    if (not isinstance(files, dict)
            or set(files) != {"controller", "deriver", "freezer",
                              "python_entrypoint", "adapter",
                              "validate_alias_runtimes",
                              "build_treatment_runtimes", "workflow_ablation"}):
        raise ValueError("Bind the exact controller, helpers, deriver, and freezer")
    for ref in files.values():
        verify_binding(ref)
        if not Path(ref["path"]).resolve().is_relative_to(release):
            raise ValueError("Controller code binding is outside its release")
    if Path(files["controller"]["path"]).resolve() != Path(__file__).resolve():
        raise ValueError("Plan binds another evaluation controller")
    expected_helper = Path(__file__).with_name("python_entrypoint.py").resolve()
    if Path(files["python_entrypoint"]["path"]).resolve() != expected_helper:
        raise ValueError("Plan binds another Python-entrypoint verifier")
    expected_release_files = {
        "deriver": Path(__file__).with_name("derive_treatment_base_specs.py"),
        "freezer": Path(__file__).with_name("freeze_treatment_conditions.py"),
        "adapter": Path(__file__).with_name("matched_treatment_repairs.py"),
        "validate_alias_runtimes": Path(__file__).with_name(
            "validate_alias_runtimes.py"),
        "build_treatment_runtimes": Path(__file__).with_name(
            "build_treatment_runtimes.py"),
        "workflow_ablation": Path(__file__).resolve().parents[2] / "workflow/ablation.py",
    }
    for name, expected in expected_release_files.items():
        if Path(files[name]["path"]).resolve() != expected.resolve():
            raise ValueError("Plan binds another release dependency: " + name)
    order = value["condition_order"]
    if (not isinstance(order, list) or set(order) != set(DEFAULT_ORDER)
            or len(order) != len(DEFAULT_ORDER)):
        raise ValueError("condition_order must list every treatment condition once")
    markers = value["worker_markers"]
    if not isinstance(markers, list) or not markers:
        raise ValueError("Pin the external provider-worker marker groups")
    marker_ids, patterns = [], []
    for marker in markers:
        if (not isinstance(marker, dict)
                or set(marker) != {"id", "patterns", "release_receipt",
                                   "release_schema", "release_status",
                                   "release_owner", "slots"}
                or not isinstance(marker["id"], str) or len(marker["id"]) < 3
                or not isinstance(marker["patterns"], list) or not marker["patterns"]
                or any(not isinstance(item, str) or len(item) < 8
                       for item in marker["patterns"])
                or not isinstance(marker["release_receipt"], str)
                or not marker["release_receipt"].startswith("/")
                or not isinstance(marker["release_schema"], str)
                or not marker["release_schema"]
                or not isinstance(marker["release_status"], str)
                or not marker["release_status"]
                or type(marker["slots"]) is not int or marker["slots"] < 1
                or marker["slots"] > value["provider_capacity"]):
            raise ValueError("Malformed external provider-worker marker")
        verify_binding(marker["release_owner"])
        marker_ids.append(marker["id"])
        patterns.extend(marker["patterns"])
    receipt_paths = [marker["release_receipt"] for marker in markers]
    if (len(set(marker_ids)) != len(marker_ids)
            or len(set(patterns)) != len(patterns)
            or len(set(receipt_paths)) != len(receipt_paths)):
        raise ValueError("Provider-worker markers must be unique")
    roots = [Path(value[name]).resolve() for name in
             ("controller_root", "base_specs_root", "package", "output_root")]
    if (len(set(roots)) != len(roots)
            or any(left != right and (left.is_relative_to(right)
                                      or right.is_relative_to(left))
                   for index, left in enumerate(roots)
                   for right in roots[index + 1:])):
        raise ValueError("Controller, base specs, package, and outputs must not overlap")
    slots_root = Path(value["provider_slots_root"]).resolve()
    if any(slots_root == root or slots_root.is_relative_to(root)
           or root.is_relative_to(slots_root) for root in roots):
        raise ValueError("Provider slot namespace must be outside all evidence roots")
    if any(key_file.is_relative_to(root) for root in roots):
        raise ValueError("Credential file may not be inside an evidence namespace")
    if stat.S_IMODE(key_file.stat().st_mode) != 0o600:
        raise ValueError("Gemini credential file must have mode 0600")
    return value


def process_table() -> list[tuple[int, str]]:
    completed = subprocess.run(
        ["ps", "-eo", "pid=,args="], check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    rows = []
    for line in completed.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) == 2 and fields[0].isdigit():
            rows.append((int(fields[0]), fields[1]))
    return rows


def active_markers(markers: list[dict],
                   rows: list[tuple[int, str]] | None = None) -> dict[str, list[int]]:
    """Reserve each external lane until its terminal receipt is present.

    A missing process is not treated as a free slot because another controller
    may be between two sequential jobs.  This avoids the polling race in which
    two controllers both observe the same temporary gap.
    """
    rows = process_table() if rows is None else rows
    current = os.getpid()
    result = {}
    for marker in markers:
        pids = [pid for pid, command in rows if pid != current
                and any(pattern in command for pattern in marker["patterns"])]
        # A completion receipt may be written just before the worker exits.
        # A matching live PID therefore always keeps the lane reserved.
        if pids:
            result[marker["id"]] = pids
            continue
        released = False
        receipt = Path(marker["release_receipt"])
        if receipt.is_file() and not receipt.is_symlink():
            try:
                value = load(receipt)
                released = (value.get("schema") == marker["release_schema"]
                            and value.get("status") == marker["release_status"]
                            and value.get("admission") == marker["release_owner"])
            except (OSError, UnicodeError, json.JSONDecodeError):
                released = False
        if released:
            result[marker["id"]] = []
            continue
        # -1 means the logical lane remains reserved while its controller is
        # between processes or has not yet written a reviewed terminal receipt.
        result[marker["id"]] = [-1]
    return result


def active_slot_count(markers: list[dict], active: dict[str, list[int]]) -> int:
    """Count logical provider lanes, including multi-lane controllers."""
    return sum(marker["slots"] for marker in markers if active.get(marker["id"]))


def verify_admission_stop(path: Path, value: dict) -> dict:
    """Validate the admission driver's terminal no-evaluation receipt."""
    if (not isinstance(value, dict)
            or value.get("schema") != ADMISSION_STOP_SCHEMA
            or value.get("status") != "stopped_without_evaluation"
            or value.get("provider_calls_by_this_driver") != 0
            or value.get("evaluation_trials") != 0
            or not isinstance(value.get("reason"), str)
            or not value["reason"].strip()
            or not isinstance(value.get("artifacts"), list)
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})):
        raise ValueError("Malformed SedonaDB treatment-admission stop receipt: "
                         + str(path))
    return value


def wait_for_stable_json(path: Path, deadline: float, poll_seconds: float,
                         *, stop_path: Path | None = None) -> dict:
    """Wait for a stable receipt and fail promptly on a sealed stop receipt."""
    candidates = [(path, False)]
    if stop_path is not None:
        candidates.append((stop_path, True))
    last: dict[Path, str] = {}
    while time.monotonic() < deadline and not STOP.is_set():
        for candidate, stopped in candidates:
            try:
                data = candidate.resolve(strict=True).read_bytes()
                value = json.loads(data)
            except (FileNotFoundError, json.JSONDecodeError, UnicodeError):
                continue
            current = hashlib.sha256(data).hexdigest()
            if current == last.get(candidate):
                if stopped:
                    receipt = verify_admission_stop(candidate, value)
                    raise RuntimeError(
                        "SedonaDB treatment admission stopped without evaluation: "
                        + receipt["reason"])
                return value
            last[candidate] = current
        STOP.wait(poll_seconds)
    raise TimeoutError("Timed out waiting for stable receipt: " + str(path))


def verify_admission(path: Path, value: dict) -> dict[str, str]:
    if (not isinstance(value, dict) or value.get("schema") != ADMISSION_SCHEMA
            or value.get("status") != "validated_not_evaluated"
            or value.get("provider_calls_by_this_driver") != 0
            or value.get("evaluation_trials") != 0
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not isinstance(value.get("available_factors"), list)
            or not value["available_factors"]
            or not set(value["available_factors"]) <= {"alias", "hint"}):
        raise ValueError("Admission is not a validated unevaluated SedonaDB package")
    runtime_ref = verify_binding(value.get("runtimes"))
    runtimes = load(Path(runtime_ref["path"]))
    if (runtimes.get("schema") != "aideal.sedonadb_validated_runtimes.v1"
            or runtimes.get("status") != "validated"
            or not isinstance(runtimes.get("runtimes"), dict)
            or not runtimes["runtimes"]):
        raise ValueError("Admission runtime manifest is incomplete")
    for runtime in runtimes["runtimes"].values():
        receipt_ref = verify_binding(runtime.get("receipt"))
        receipt = load(Path(receipt_ref["path"]))
        # Each native runtime owns its own admitted interpreter.  It need not
        # equal the controller interpreter that runs this orchestration code.
        # The freezer subsequently reconstructs every native command from the
        # exact runtime receipt and binds that interpreter into the condition.
        verify_python_entrypoint(receipt.get("python"))
    return runtime_ref


def verify_current_binding(expected: dict[str, str]) -> None:
    """Fail when a captured regular-file input changed after admission."""
    if bind(Path(expected["path"])) != expected:
        raise ValueError("Captured input changed during controller run: "
                         + expected["path"])


def run_checked(argv: list[str], *, cwd: Path, log: Path | None = None,
                env: dict[str, str] | None = None) -> None:
    global ACTIVE
    if log is None:
        process = subprocess.Popen(
            argv, cwd=cwd, env=env, text=True, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
        )
        ACTIVE = process
        try:
            stdout, stderr = process.communicate()
            code = process.returncode
        finally:
            ACTIVE = None
        if code:
            raise RuntimeError(json.dumps({
                "argv": argv, "returncode": code,
                "stdout": stdout[-4000:], "stderr": stderr[-4000:],
            }, indent=2))
        return
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", buffering=1) as stream:
        process = subprocess.Popen(
            argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
        )
        ACTIVE = process
        try:
            code = process.wait()
        finally:
            ACTIVE = None
    if code:
        raise RuntimeError(f"Command failed ({code}); see {log}")


def release_environment(plan: dict) -> dict[str, str]:
    """Import only the explicitly bound release during no-provider preparation."""
    environment = dict(os.environ)
    environment.pop("GOOGLE_API_KEY", None)
    environment.pop("GEMINI_API_KEY", None)
    root = str(Path(plan["release_root"]).resolve(strict=True))
    environment["PYTHONPATH"] = root
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return environment


def verify_derivation(root: Path, plan: dict) -> dict:
    receipt_path = root / "DERIVATION.json"
    value = load(receipt_path.resolve(strict=True))
    expected_sources = {
        "original": plan["original_spec"],
        "generated_d1": plan["generated_spec"],
    }
    if (value.get("schema") != DERIVATION_SCHEMA or value.get("status") != "matched"
            or value.get("source_specs") != expected_sources
            or value.get("development_split") != plan["development_split"]
            or value.get("provider_calls") != 0 or value.get("evaluation_trials") != 0
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})):
        raise ValueError("Matched-base derivation receipt is incomplete or changed")
    for ref in value.get("outputs", {}).values():
        verify_binding(ref)
    return value


def prepare_base_specs(plan: dict, root: Path) -> dict:
    if not root.exists():
        run_checked([
            plan["controller_python"]["path"],
            plan["release_files"]["deriver"]["path"],
            "--original-spec", plan["original_spec"]["path"],
            "--generated-spec", plan["generated_spec"]["path"],
            "--development-split", plan["development_split"]["path"],
            "--output", str(root),
        ], cwd=Path(plan["release_root"]), env=release_environment(plan))
    return verify_derivation(root, plan)


def expected_conditions(factors: set[str]) -> dict[str, str]:
    result = {}
    if "alias" in factors:
        result.update(aliases="A", readme_alias="D1+A")
    if "hint" in factors:
        result.update(error_hints="H", readme_error_hints="D1+H")
    if factors == {"alias", "hint"}:
        result.update(alias_error_hints="A+H", combined="D1+A+H")
    return result


def verify_package(package: Path, output_root: Path,
                   factors: set[str]) -> tuple[dict, dict[str, Path]]:
    package = package.resolve(strict=True)
    output_root = output_root.resolve(strict=True)
    manifest_path = package / "PACKAGE_MANIFEST.json"
    value = load(manifest_path.resolve(strict=True))
    expected = expected_conditions(factors)
    if (value.get("schema") != PACKAGE_SCHEMA
            or value.get("status") != "prepared_not_launched"
            or value.get("namespace") != output_root.name
            or value.get("conditions") != expected
            or value.get("targets_per_condition") != 217
            or value.get("provider_calls") != 0
            or value.get("evaluation_launched") is not False):
        raise ValueError("Frozen treatment package does not match admitted factors")
    files = value.get("files")
    if not isinstance(files, dict) or not files:
        raise ValueError("Frozen package has no file manifest")
    actual_files = {
        str(item.relative_to(package)) for item in package.rglob("*")
        if item.is_file() and item.name != "PACKAGE_MANIFEST.json"
    }
    if set(files) != actual_files:
        raise ValueError("Frozen package file set differs from its exact manifest")
    for relative, expected_sha in files.items():
        item = (package / relative).resolve(strict=True)
        if not item.is_relative_to(package) or not item.is_file() or sha(item) != expected_sha:
            raise ValueError("Frozen package file changed: " + relative)
    specs = {}
    for condition in expected:
        spec = package / "specs" / f"sedonadb.{condition}.json"
        data = load(spec.resolve(strict=True))
        root = output_root / condition
        if (data.get("condition") != condition
                or Path(data.get("output", "")).resolve() != root.resolve()
                or data.get("initial_round_plan", {}).get("decision")
                != "fresh_r0_required"
                or data["initial_round_plan"].get("imported_outcomes") != 0):
            raise ValueError("Frozen condition is not a fresh matched evaluation: " + condition)
        launch = root / "LAUNCH.json"
        if not launch.is_file():
            raise ValueError("Prepare-twice launch receipt is missing: " + condition)
        specs[condition] = spec
    return value, specs


def ownership_fields(plan: dict, plan_ref: dict, admission_ref: dict,
                     runtime_ref: dict, derivation_ref: dict) -> dict:
    return {
        "schema": OWNERSHIP_SCHEMA,
        "plan": plan_ref,
        "admission": admission_ref,
        "runtime_manifest": runtime_ref,
        "derivation": derivation_ref,
        "freezer": plan["release_files"]["freezer"],
        "selected_manifest": plan["selected_manifest"],
        "shared_runner": plan["shared_runner"],
        "repair_context": plan["repair_context"],
        "controller_python": plan["controller_python"],
        "package": str(Path(plan["package"]).resolve()),
        "output_root": str(Path(plan["output_root"]).resolve()),
        "provider_calls": 0,
        "evaluation_trials": 0,
    }


def verify_ownership(path: Path, expected: dict, status: str) -> dict:
    value = load(path.resolve(strict=True))
    body = {key: item for key, item in value.items() if key not in {"sha256", "status",
                                                                    "package_manifest"}}
    if (value.get("schema") != OWNERSHIP_SCHEMA or value.get("status") != status
            or body != expected
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})):
        raise ValueError("Freeze ownership receipt is missing, changed, or belongs to another plan")
    if status == "frozen":
        verify_binding(value.get("package_manifest"))
    return value


def prepare_package(plan: dict, plan_ref: dict, admission_ref: dict,
                    runtime_ref: dict, derivation: dict,
                    controller_root: Path) -> tuple[dict, dict]:
    package = Path(plan["package"]).resolve()
    output_root = Path(plan["output_root"]).resolve()
    derivation_ref = bind(Path(plan["base_specs_root"]) / "DERIVATION.json")
    expected_ownership = ownership_fields(
        plan, plan_ref, admission_ref, runtime_ref, derivation_ref)
    ownership_path = controller_root / "FREEZE_OWNERSHIP.json"
    verify_current_binding(admission_ref)
    if package.exists() != output_root.exists():
        raise ValueError("Package/output preparation is partial; review before resume")
    if not package.exists():
        if ownership_path.exists():
            verify_ownership(ownership_path, expected_ownership, "authorized")
        else:
            atomic_json(ownership_path, seal({
                **expected_ownership, "status": "authorized",
            }))
        run_checked([
            plan["controller_python"]["path"],
            plan["release_files"]["freezer"]["path"],
            "--original-spec", derivation["outputs"]["original"]["path"],
            "--generated-spec", derivation["outputs"]["generated_d1"]["path"],
            "--base-derivation", derivation_ref["path"],
            "--selected-manifest", plan["selected_manifest"]["path"],
            "--runtime-manifest", runtime_ref["path"],
            "--shared-runner", plan["shared_runner"]["path"],
            "--repair-context", plan["repair_context"]["path"],
            "--adapter", plan["release_files"]["adapter"]["path"],
            "--python", plan["controller_python"]["path"],
            "--package", str(package),
            "--output-root", str(output_root),
        ], cwd=Path(plan["release_root"]), env=release_environment(plan))
    verify_current_binding(admission_ref)
    admission_path = Path(plan["admission_complete"]).resolve(strict=True)
    admission = load(admission_path)
    if verify_admission(admission_path, admission) != runtime_ref:
        raise ValueError("Admission changed between validation and freeze")
    manifest, specs = verify_package(package, output_root,
                                     set(admission["available_factors"]))
    package_ref = bind(package / "PACKAGE_MANIFEST.json")
    if load(ownership_path).get("status") == "authorized":
        atomic_json(ownership_path, seal({
            **expected_ownership, "status": "frozen",
            "package_manifest": package_ref,
        }))
    verify_ownership(ownership_path, expected_ownership, "frozen")
    return manifest, specs


def valid_completion(path: Path, condition: str, launch: Path) -> bool:
    if not path.is_file() or not launch.is_file():
        return False
    value = load(path)
    counts = value.get("terminal_counts", {})
    rows = value.get("rows", {})
    if (not isinstance(counts, dict)
            or any(type(item) is not int or item < 0 for item in counts.values())
            or not isinstance(rows, dict)):
        return False
    return (
        value.get("complete") is True and value.get("condition") == condition
        and value.get("selected") == 217 and len(rows) == 217
        and value.get("imported_rounds") == 0
        and value.get("launch") == bind(launch)
        and sum(counts.values()) == 217
        and counts.get("infra", 0) == 0 and counts.get("provider_pending", 0) == 0
    )


def valid_provider_pending(path: Path, condition: str, launch: Path) -> bool:
    if not path.is_file() or not launch.is_file():
        return False
    value = load(path)
    counts = value.get("terminal_counts", {})
    rows = value.get("rows", {})
    if (not isinstance(counts, dict)
            or any(type(item) is not int or item < 0 for item in counts.values())
            or not isinstance(rows, dict)):
        return False
    return (
        value.get("condition") == condition and value.get("complete") is False
        and value.get("selected") == 217 and 0 < len(rows) <= 217
        and value.get("imported_rounds") == 0
        and value.get("launch") == bind(launch)
        and sum(counts.values()) == len(rows)
        and type(counts.get("provider_pending")) is int
        and counts["provider_pending"] > 0 and counts.get("infra", 0) == 0
    )


def provider_resume_count(path: Path, condition: str, launch: Path) -> int:
    if not path.exists():
        return 0
    value = load(path.resolve(strict=True))
    if (value.get("schema") != RESUME_SCHEMA
            or value.get("condition") != condition
            or value.get("launch") != bind(launch)
            or type(value.get("count")) is not int or value["count"] < 0
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})):
        raise ValueError("Provider-resume counter is invalid or belongs to another launch")
    return value["count"]


def record_provider_resume(path: Path, condition: str,
                           launch: Path, count: int) -> None:
    atomic_json(path, seal({
        "schema": RESUME_SCHEMA, "condition": condition,
        "launch": bind(launch), "count": count,
    }))


def run_live_condition(argv: list[str], *, cwd: Path, log: Path,
                       env: dict[str, str]) -> int:
    """Run one provider worker as a killable process group and return its code."""
    global ACTIVE
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("a", buffering=1) as stream:
        process = subprocess.Popen(
            argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
            stdout=stream, stderr=subprocess.STDOUT, start_new_session=True,
        )
        ACTIVE = process
        try:
            code = process.wait()
        finally:
            ACTIVE = None
    return code


def verify_plan_inputs(plan_ref: dict[str, str], plan: dict) -> None:
    """Recheck immutable controller inputs before every state-changing phase."""
    verify_binding(plan_ref)
    verify_executable(plan["controller_python"])
    for ref in [*plan["release_files"].values(), *(plan[field] for field in (
            "original_spec", "generated_spec", "development_split",
            "selected_manifest", "shared_runner", "repair_context"))]:
        verify_binding(ref)
    for marker in plan["worker_markers"]:
        verify_binding(marker["release_owner"])
    raw_key = Path(plan["key_file"])
    key = raw_key.resolve(strict=True)
    if (raw_key.is_symlink() or stat.S_IMODE(key.stat().st_mode) != 0o600):
        raise ValueError("Credential path or permissions changed after plan validation")


def write_state(root: Path, plan_ref: dict[str, str], state: dict, **changes) -> None:
    state.update(changes, updated_at=stamp(), plan=plan_ref)
    atomic_json(root / "STATE.json", state)


def ensure_controller_owner(root: Path, plan_ref: dict[str, str]) -> None:
    path = root / "CONTROLLER_OWNERSHIP.json"
    expected = seal({"schema": CONTROLLER_OWNER_SCHEMA, "plan": plan_ref})
    if path.exists():
        if load(path.resolve(strict=True)) != expected:
            raise ValueError("Controller namespace belongs to another plan")
        return
    unexpected = [item for item in root.iterdir()
                  if item.name not in {"CONTROLLER.lock"}]
    if unexpected:
        raise ValueError("Controller namespace is not fresh and has no ownership receipt")
    atomic_json(path, expected)


def verified_slot_root(path: Path, capacity: int) -> Path:
    """Create one shared slot namespace and pin its capacity across controllers."""
    if path.exists() and path.is_symlink():
        raise ValueError("Provider slot root may not be a symlink")
    path.mkdir(parents=True, exist_ok=True)
    root = path.resolve(strict=True)
    lock_path = root / "CAPACITY.lock"
    flags = os.O_RDWR | os.O_CREAT
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = os.open(lock_path, flags, 0o600)
    with os.fdopen(descriptor, "a+") as stream:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        config = root / "CAPACITY.json"
        expected = seal({"schema": SLOT_CONFIG_SCHEMA, "capacity": capacity})
        if config.exists():
            if config.is_symlink() or load(config.resolve(strict=True)) != expected:
                raise ValueError("Provider slot namespace has another capacity")
        else:
            atomic_json(config, expected)
    return root


@contextmanager
def provider_slot(plan: dict, plan_ref: dict[str, str], root: Path,
                  state: dict):
    """Atomically reserve one host-wide provider slot for one worker call."""
    stable = 0
    while not STOP.is_set():
        active = active_markers(plan["worker_markers"])
        count = active_slot_count(plan["worker_markers"], active)
        stable = stable + 1 if count < plan["provider_capacity"] else 0
        verify_plan_inputs(plan_ref, plan)
        write_state(root, plan_ref, state, status="waiting_provider_slot",
                    active_worker_markers=active, active_worker_count=count)
        if stable >= plan["stable_samples"]:
            available = plan["provider_capacity"] - count
            slots_root = verified_slot_root(
                Path(plan["provider_slots_root"]), plan["provider_capacity"])
            for index in range(available):
                slot_path = slots_root / f"provider-slot-{index:02d}.lock"
                flags = os.O_RDWR | os.O_CREAT
                if hasattr(os, "O_NOFOLLOW"):
                    flags |= os.O_NOFOLLOW
                descriptor = os.open(slot_path, flags, 0o600)
                stream = os.fdopen(descriptor, "a+")
                try:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    stream.close()
                    continue
                # Re-observe external lanes after acquiring the atomic lease.
                current = active_markers(plan["worker_markers"])
                current_count = active_slot_count(plan["worker_markers"], current)
                if index >= plan["provider_capacity"] - current_count:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                    stream.close()
                    stable = 0
                    break
                try:
                    yield str(slot_path)
                finally:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)
                    stream.close()
                return
        time.sleep(plan["poll_seconds"])
    raise RuntimeError("Treatment evaluation controller was stopped")


@contextmanager
def private_provider_environment(key_file: Path):
    mode = stat.S_IMODE(key_file.stat().st_mode)
    if mode != 0o600:
        raise ValueError("Gemini credential file must have mode 0600")
    secret = key_file.read_text().strip()
    if not secret or "\n" in secret or "\r" in secret:
        raise ValueError("Credential file must contain one nonempty value")
    environment = dict(os.environ)
    environment.pop("GEMINI_API_KEY", None)
    environment.update(
        GOOGLE_API_KEY=secret,
        AIDEAL_GOOGLE_REQUEST_TIMEOUT_S="300",
        AIDEAL_GOOGLE_MAX_RETRIES="2",
        AIDEAL_GOOGLE_MIN_INTERVAL_S="3.0",
        PYTHONDONTWRITEBYTECODE="1",
        OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1", MKL_NUM_THREADS="1",
        NUMBA_NUM_THREADS="1", CUDA_VISIBLE_DEVICES="",
    )
    try:
        yield environment
    finally:
        environment.pop("GOOGLE_API_KEY", None)
        secret = ""


def execute_condition(plan: dict, plan_ref: dict, admission_ref: dict,
                      root: Path, state: dict, condition: str,
                      spec: Path, adapter: Path) -> int:
    """Run or resume one condition; only exit 2 with bound pending evidence retries."""
    condition_root = Path(plan["output_root"]) / condition
    launch = condition_root / "LAUNCH.json"
    completion = condition_root / "completion.json"
    log = root / "logs" / f"{condition}.log"
    resume_counter = root / "provider-resumes" / f"{condition}.json"
    resumes = provider_resume_count(resume_counter, condition, launch)
    while True:
        pending = condition_root / "result.json"
        if pending.exists():
            if not valid_provider_pending(pending, condition, launch):
                raise ValueError(condition + " has an invalid nonterminal result")
            if resumes >= plan["provider_resume_limit"]:
                raise RuntimeError(condition + " exhausted its provider-resume limit")
            # Count and persist the retry before it can make another provider
            # request. A crash may consume an allowance, but cannot exceed it.
            resumes += 1
            record_provider_resume(resume_counter, condition, launch, resumes)
        with provider_slot(plan, plan_ref, root, state) as slot:
            state["jobs"][condition].update(
                status="running",
                started_at=state["jobs"][condition].get("started_at", stamp()),
                log=str(log), provider_resumes=resumes, provider_slot=slot)
            verify_plan_inputs(plan_ref, plan)
            verify_current_binding(admission_ref)
            write_state(root, plan_ref, state, status="running", active_job=condition)
            with private_provider_environment(
                    Path(plan["key_file"]).resolve(strict=True)) as env:
                code = run_live_condition([
                    plan["controller_python"]["path"], "-B", "-u", str(adapter),
                    "--spec", str(spec), "--run",
                ], cwd=Path(plan["package"]), log=log, env=env)
            verify_current_binding(admission_ref)
        if code == 0:
            break
        if code != 2 or not valid_provider_pending(pending, condition, launch):
            raise RuntimeError(f"{condition} stopped with exit {code}; see {log}")
        state["jobs"][condition].update(
            status="provider_pending", provider_resumes=resumes,
            pending_result=bind(pending))
        write_state(root, plan_ref, state, status="waiting_provider_retry",
                    active_job=None)
        if STOP.wait(plan["provider_resume_delay_seconds"]):
            raise RuntimeError("Treatment evaluation controller was stopped")
    if not valid_completion(completion, condition, launch):
        raise RuntimeError(condition + " ended without a valid 217-target completion")
    return resumes


def run(plan_path: Path) -> dict:
    plan = load_plan(plan_path)
    plan_ref = bind(plan_path)
    verify_plan_inputs(plan_ref, plan)
    root = Path(plan["controller_root"]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    with (root / "CONTROLLER.lock").open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another controller owns this SedonaDB namespace") from exc
        ensure_controller_owner(root, plan_ref)
        state = {"schema": SCHEMA, "status": "waiting_admission",
                 "started_at": stamp(), "controller_pid": os.getpid(), "jobs": {}}
        write_state(root, plan_ref, state)
        deadline = time.monotonic() + plan["wait_seconds"]
        admission_path = Path(plan["admission_complete"])
        admission = wait_for_stable_json(
            admission_path, deadline, plan["poll_seconds"],
            stop_path=admission_path.with_name("STOPPED.json"))
        admission_ref = bind(admission_path)
        if load(admission_path) != admission:
            raise ValueError("Admission changed while its stable binding was captured")
        runtime_ref = verify_admission(admission_path, admission)
        verify_plan_inputs(plan_ref, plan)
        write_state(root, plan_ref, state, status="deriving_matched_specs",
                    admission=bind(admission_path))
        derivation = prepare_base_specs(plan, Path(plan["base_specs_root"]).resolve())
        verify_plan_inputs(plan_ref, plan)
        write_state(root, plan_ref, state, status="freezing_conditions",
                    derivation=bind(Path(plan["base_specs_root"]) / "DERIVATION.json"))
        package_manifest, specs = prepare_package(
            plan, plan_ref, admission_ref, runtime_ref, derivation, root)
        available = [name for name in plan["condition_order"] if name in specs]
        state["jobs"] = {name: {"status": "pending", "paper": CONDITIONS[name]}
                         for name in available}
        verify_plan_inputs(plan_ref, plan)
        write_state(root, plan_ref, state, status="prepared",
                    package=bind(Path(plan["package"]) / "PACKAGE_MANIFEST.json"),
                    available_conditions=available)
        adapter = Path(plan["package"]) / "operator/matched_treatment_repairs.py"
        for condition in available:
            verify_current_binding(admission_ref)
            condition_root = Path(plan["output_root"]) / condition
            launch = condition_root / "LAUNCH.json"
            completion = condition_root / "completion.json"
            if valid_completion(completion, condition, launch):
                state["jobs"][condition] = {
                    "status": "complete", "paper": CONDITIONS[condition],
                    "completion": bind(completion), "reused_provider_calls": 0,
                }
                write_state(root, plan_ref, state, status="running")
                continue
            resumes = execute_condition(
                plan, plan_ref, admission_ref, root, state, condition,
                specs[condition], adapter)
            state["jobs"][condition] = {
                "status": "complete", "paper": CONDITIONS[condition],
                "completion": bind(completion), "finished_at": stamp(),
                "provider_resumes": resumes,
            }
            write_state(root, plan_ref, state, status="running", active_job=None)
        verify_current_binding(admission_ref)
        result = seal({
            "schema": SCHEMA, "status": "complete", "finished_at": stamp(),
            "admission": admission_ref,
            "package": bind(Path(plan["package"]) / "PACKAGE_MANIFEST.json"),
            "conditions": available,
            "completions": {name: state["jobs"][name]["completion"] for name in available},
            "provider_capacity": plan["provider_capacity"],
            "fresh_r0_required": True,
            "imported_outcomes": 0,
        })
        atomic_json(root / "COMPLETION.json", result)
        write_state(root, plan_ref, state, status="complete", active_job=None,
                    completion=bind(root / "COMPLETION.json"))
        return result


def stop(_signum, _frame) -> None:
    STOP.set()
    process = ACTIVE
    if process is not None and process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    plan = load_plan(args.plan)
    if args.check_only:
        admission = Path(plan["admission_complete"])
        stopped = admission.with_name("STOPPED.json")
        print(json.dumps({
            "status": ("admission_ready" if admission.is_file()
                       else "admission_stopped" if stopped.is_file()
                       else "waiting_admission"),
            "active_worker_count": active_slot_count(
                plan["worker_markers"], active_markers(plan["worker_markers"])),
            "provider_capacity": plan["provider_capacity"],
            "package_exists": Path(plan["package"]).exists(),
            "output_exists": Path(plan["output_root"]).exists(),
        }, sort_keys=True))
        return 0
    try:
        result = run(args.plan)
    except BaseException as exc:
        root = Path(plan["controller_root"]).resolve()
        if root.is_dir():
            state_path = root / "STATE.json"
            state = load(state_path) if state_path.is_file() else {"schema": SCHEMA}
            state.update(status="failed", finished_at=stamp(),
                         error={"type": type(exc).__name__,
                                "message": str(exc)[:2000]})
            atomic_json(state_path, state)
        raise
    print(json.dumps({"status": result["status"],
                      "conditions": result["conditions"]}, sort_keys=True))
    return 0


if __name__ == "__main__":
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    raise SystemExit(main())
