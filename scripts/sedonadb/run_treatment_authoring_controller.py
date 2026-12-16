#!/usr/bin/env python3
"""Run reviewed SedonaDB treatment-authoring calls without oversubscription.

This controller does not discover evidence, edit source, install a treatment,
or evaluate tasks.  The frozen readiness/request packages remain the authority
for every provider call.

The caller must bind the plan by SHA-256, and the plan binds every release file
that the controller imports or executes.  The controller waits until fewer
than ``provider_capacity`` named evaluation workers are active, reads the
credential only for the duration of one provider call, runs the alias request
first and then the ordered hint requests, and writes a heartbeat plus a
terminal receipt for every attempted call.  A provider failure is evidence and
is never retried in the same output namespace.
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


SCHEMA = "aideal.sedonadb_treatment_authoring_controller.v3"
REQUIRED_RELEASE_FILES = {
    "scripts/sedonadb/run_treatment_authoring_controller.py",
    "workflow/__init__.py",
    "workflow/ablation.py",
    "workflow/execution.py",
    "workflow/model_adapter.py",
    "workflow/response_status.py",
    "workflow/sql_aliases.py",
    "workflow/source_hint_authoring.py",
    "prompts/source_hint_authoring.md",
}


def stamp() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    temporary.replace(path)


def record_digest(value: dict) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode()
    return hashlib.sha256(data).hexdigest()


def seal_record(value: dict) -> dict:
    return {**value, "sha256": record_digest(value)}


def bound_file(path: Path) -> dict:
    raw = Path(path)
    if raw.is_symlink():
        raise ValueError("Bound evidence must be one regular file")
    path = raw.resolve(strict=True)
    if not path.is_file():
        raise ValueError("Bound evidence must be one regular file")
    return {"path": str(path), "sha256": sha256(path), "bytes": path.stat().st_size}


def verify_bound_file(ref: dict, label: str) -> Path:
    if (not isinstance(ref, dict) or set(ref) != {"path", "sha256", "bytes"}
            or not isinstance(ref["path"], str)
            or not isinstance(ref["sha256"], str) or len(ref["sha256"]) != 64
            or any(character not in "0123456789abcdef"
                   for character in ref["sha256"])
            or type(ref["bytes"]) is not int or ref["bytes"] < 0):
        raise ValueError(f"Pin one path/SHA-256/byte binding for {label}")
    raw = Path(ref["path"])
    if not raw.is_absolute() or raw.is_symlink():
        raise ValueError(f"{label} must be an absolute regular-file binding")
    try:
        path = raw.resolve(strict=True)
    except FileNotFoundError as exc:
        raise ValueError(f"Missing bound file for {label}") from exc
    if (path != raw or not path.is_file() or path.stat().st_size != ref["bytes"]
            or sha256(path) != ref["sha256"]):
        raise ValueError(f"Changed bound file for {label}")
    return path


def verify_plan_bytes(path: Path, expected_sha256: str) -> Path:
    path = path.resolve(strict=True)
    if (not isinstance(expected_sha256, str) or len(expected_sha256) != 64
            or any(character not in "0123456789abcdef" for character in expected_sha256)
            or sha256(path) != expected_sha256):
        raise ValueError("Authoring plan does not match its expected SHA-256")
    return path


def verify_job_inputs(kind: str, job: dict) -> tuple[Path, Path]:
    readiness = verify_bound_file(job["readiness"], f"{kind} readiness")
    request = verify_bound_file(job["request"], f"{kind} request")
    value = json.loads(readiness.read_text())
    if kind == "alias":
        if value.get("request") != job["request"]:
            raise ValueError("Alias readiness does not bind the planned request")
    elif kind == "hint":
        if job["request"] not in value.get("request_previews", []):
            raise ValueError("Hint readiness does not bind the planned request")
    else:
        raise ValueError("Unknown authoring job kind")
    return readiness, request


def load_plan(path: Path, expected_sha256: str) -> dict:
    path = verify_plan_bytes(path, expected_sha256)
    plan = json.loads(path.read_text())
    required = {
        "schema", "release_root", "release_id", "release_files", "python", "key_file",
        "controller_root", "provider_capacity", "poll_seconds",
        "stable_samples", "worker_markers", "alias", "hints",
    }
    if not isinstance(plan, dict) or set(plan) != required or plan["schema"] != SCHEMA:
        raise ValueError("Unknown or incomplete authoring-controller plan")
    if not isinstance(plan["release_id"], str) or not plan["release_id"].strip():
        raise ValueError("Pin a nonempty release identity")
    release_files = plan["release_files"]
    if (not isinstance(release_files, dict)
            or set(release_files) != REQUIRED_RELEASE_FILES
            or any(not isinstance(relative, str) or relative.startswith(("/", "../"))
                   or ".." in Path(relative).parts
                   or not isinstance(ref, dict) or set(ref) != {"sha256", "bytes"}
                   or not isinstance(ref["sha256"], str) or len(ref["sha256"]) != 64
                   or any(character not in "0123456789abcdef"
                          for character in ref["sha256"])
                   or type(ref["bytes"]) is not int or ref["bytes"] < 0
                   for relative, ref in release_files.items())):
        raise ValueError("Pin valid SHA-256 bindings for every required release file")
    if (type(plan["provider_capacity"]) is not int or plan["provider_capacity"] < 1
            or type(plan["poll_seconds"]) not in (int, float)
            or plan["poll_seconds"] < 1
            or type(plan["stable_samples"]) is not int
            or plan["stable_samples"] < 1):
        raise ValueError("Invalid provider-capacity wait settings")
    markers = plan["worker_markers"]
    if not isinstance(markers, list) or not markers:
        raise ValueError("Pin specific active-worker marker groups")
    marker_ids, patterns = [], []
    for item in markers:
        if (not isinstance(item, dict) or set(item) != {"id", "patterns"}
                or not isinstance(item["id"], str) or len(item["id"]) < 3
                or not isinstance(item["patterns"], list) or not item["patterns"]
                or any(not isinstance(pattern, str) or len(pattern) < 8
                       for pattern in item["patterns"])):
            raise ValueError("Malformed active-worker marker group")
        marker_ids.append(item["id"])
        patterns.extend(item["patterns"])
    if len(set(marker_ids)) != len(marker_ids) or len(set(patterns)) != len(patterns):
        raise ValueError("Worker marker IDs and patterns must be distinct")
    alias = plan["alias"]
    if not isinstance(alias, dict) or set(alias) != {"readiness", "request", "output"}:
        raise ValueError("Alias job requires bound readiness/request and output")
    hints = plan["hints"]
    if (not isinstance(hints, list) or not 1 <= len(hints) <= 32
            or any(not isinstance(job, dict)
                   or set(job) != {"readiness", "request", "output"}
                   for job in hints)):
        raise ValueError("Configure one to 32 ordered hint jobs")
    outputs = [Path(alias["output"]).resolve()] + [Path(job["output"]).resolve()
                                                    for job in hints]
    if len(set(outputs)) != len(outputs):
        raise ValueError("Every authoring call needs a distinct output namespace")
    controller_root = Path(plan["controller_root"]).resolve()
    if any(output == controller_root or output.is_relative_to(controller_root)
           for output in outputs):
        raise ValueError("Provider evidence must not overlap controller state")
    verify_job_inputs("alias", alias)
    for job in hints:
        verify_job_inputs("hint", job)
    return plan


def verify_release(plan: dict) -> tuple[Path, Path, Path]:
    release = Path(plan["release_root"]).resolve(strict=True)
    # Invoking the symlink target can drop the venv's installed provider SDK.
    # Keep the exact entry point that launched this controller for its child.
    python = Path(plan["python"])
    key_file = Path(plan["key_file"]).resolve(strict=True)
    if not release.is_dir() or not python.is_file() or not key_file.is_file():
        raise ValueError("Pinned release, Python, and key file must exist")
    if not python.is_absolute() or Path(sys.executable) != python:
        raise ValueError("Launch the controller with the pinned Python interpreter")
    for relative, expected in plan["release_files"].items():
        raw = release / relative
        if raw.is_symlink():
            raise ValueError("Changed release file: " + relative)
        path = raw.resolve(strict=True)
        if (not path.is_relative_to(release) or not path.is_file()
                or path.stat().st_size != expected["bytes"]
                or sha256(path) != expected["sha256"]):
            raise ValueError("Changed release file: " + relative)
    if key_file.is_relative_to(Path(plan["controller_root"]).resolve()):
        raise ValueError("Credential file may not be inside controller evidence")
    return release, python, key_file


def process_table() -> list[tuple[int, str]]:
    result = subprocess.run(
        ["ps", "-eo", "pid=,args="], check=True, text=True,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    rows = []
    for line in result.stdout.splitlines():
        fields = line.strip().split(None, 1)
        if len(fields) == 2 and fields[0].isdigit():
            rows.append((int(fields[0]), fields[1]))
    return rows


def active_markers(markers: list[dict], rows: list[tuple[int, str]] | None = None) -> dict:
    """Return one Boolean/PID list per configured job marker.

    Counting markers rather than raw processes prevents a shell and its Python
    child from consuming two logical worker slots.
    """
    rows = process_table() if rows is None else rows
    current = os.getpid()
    return {
        marker["id"]: [pid for pid, command in rows if pid != current
                       and any(pattern in command for pattern in marker["patterns"])]
        for marker in markers
    }


def write_state(root: Path, *, status: str, plan_path: Path,
                expected_plan_sha256: str, jobs: list[dict],
                active: dict | None = None, error: Exception | None = None) -> None:
    verify_plan_bytes(plan_path, expected_plan_sha256)
    value = {
        "schema": SCHEMA,
        "status": status,
        "updated_at": stamp(),
        "controller_pid": os.getpid(),
        "plan_path": str(plan_path.resolve()),
        "plan_sha256": expected_plan_sha256,
        "jobs": jobs,
        "provider_calls_this_run": sum(
            row.get("controller_action") == "provider_called" for row in jobs),
    }
    if active is not None:
        value["active_worker_markers"] = active
        value["active_worker_count"] = sum(bool(pids) for pids in active.values())
    if error is not None:
        value["error"] = {"type": type(error).__name__, "message": str(error)[:2000]}
    atomic_json(root / "STATE.json", value)


def wait_for_slot(plan: dict, root: Path, plan_path: Path,
                  expected_plan_sha256: str, jobs: list[dict]) -> dict:
    stable = 0
    while True:
        active = active_markers(plan["worker_markers"])
        count = sum(bool(pids) for pids in active.values())
        stable = stable + 1 if count < plan["provider_capacity"] else 0
        write_state(root, status="waiting_provider_slot", plan_path=plan_path,
                    expected_plan_sha256=expected_plan_sha256,
                    jobs=jobs, active=active)
        if stable >= plan["stable_samples"]:
            return active
        time.sleep(plan["poll_seconds"])


@contextmanager
def private_provider_key(key_file: Path, *, forbidden_text: str = ""):
    """Expose the key only to the provider child and erase it immediately."""
    secret = key_file.read_text().strip()
    if not secret or "\n" in secret or "\r" in secret:
        raise ValueError("Key file must contain one nonempty credential")
    if forbidden_text and secret in forbidden_text:
        raise ValueError("Credential value may not appear in the authoring plan")
    previous_google = os.environ.pop("GOOGLE_API_KEY", None)
    previous_gemini = os.environ.pop("GEMINI_API_KEY", None)
    os.environ["GOOGLE_API_KEY"] = secret
    try:
        yield
    finally:
        os.environ.pop("GOOGLE_API_KEY", None)
        if previous_google is not None:
            os.environ["GOOGLE_API_KEY"] = previous_google
        if previous_gemini is not None:
            os.environ["GEMINI_API_KEY"] = previous_gemini
        secret = ""  # Best effort; Python strings cannot be securely zeroed.


def import_release_modules(release: Path):
    sys.path.insert(0, str(release))
    try:
        package = importlib.import_module("workflow")
        ablation = importlib.import_module("workflow.ablation")
        execution = importlib.import_module("workflow.execution")
        response_status = importlib.import_module("workflow.response_status")
        aliases = importlib.import_module("workflow.sql_aliases")
        hints = importlib.import_module("workflow.source_hint_authoring")
    finally:
        sys.path.pop(0)
    expected = {
        package: "workflow/__init__.py",
        ablation: "workflow/ablation.py",
        execution: "workflow/execution.py",
        response_status: "workflow/response_status.py",
        aliases: "workflow/sql_aliases.py",
        hints: "workflow/source_hint_authoring.py",
    }
    for module, relative in expected.items():
        source = Path(module.__file__).resolve(strict=True)
        if source != (release / relative).resolve(strict=True):
            raise ValueError("Imported workflow module outside the pinned release")
    return aliases, hints


def receipt_summary(receipt: dict, output: Path, *, reused: bool) -> dict:
    return {
        "status": receipt.get("status", "unknown"),
        "provider_calls": receipt.get("provider_calls"),
        "usage": receipt.get("usage"),
        "output": str(output),
        "receipt": str(output / "AUTHORING.json"),
        "receipt_sha256": sha256(output / "AUTHORING.json"),
        "finished_at": stamp(),
        "controller_action": ("reused_exact_receipt" if reused else "provider_called"),
    }


def verify_receipt_artifacts(receipt: dict) -> None:
    artifacts = receipt.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        raise ValueError("Authoring receipt lacks bound artifacts")
    for index, ref in enumerate(artifacts):
        verify_bound_file(ref, f"authoring artifact {index}")


def existing_authoring_receipt(kind: str, job: dict, output: Path,
                                provider_command: list[str], aliases, hints):
    """Return one exact terminal receipt, or None for a new output namespace."""
    if not output.exists() and not output.is_symlink():
        return None
    if output.is_symlink() or not output.is_dir():
        raise ValueError("Authoring output must be a new directory or exact receipt")
    receipt_path = output / "AUTHORING.json"
    if not receipt_path.is_file() or receipt_path.is_symlink():
        raise ValueError("Existing authoring output has no terminal receipt")
    receipt = json.loads(receipt_path.read_text())
    if (not isinstance(receipt, dict)
            or receipt.get("sha256") != record_digest(
                {key: value for key, value in receipt.items() if key != "sha256"})
            or receipt.get("provider_calls") != 1
            or receipt.get("provider_command") != provider_command
            or receipt.get("readiness") != job["readiness"]
            or receipt.get("source_modified") is not False
            or receipt.get("installation_performed") is not False):
        raise ValueError("Existing authoring receipt differs from the planned call")
    verify_receipt_artifacts(receipt)
    if kind == "alias":
        readiness = aliases.verify_alias_authoring(job["readiness"]["path"])
        permitted = {
            "provider_response_not_usable", "response_rejected",
            "response_validated_source_unchanged", "validated_no_alias_proposed",
        }
        if (receipt.get("schema") != aliases.AUTHORING_SCHEMA
                or receipt.get("request") != job["request"]
                or readiness.get("request") != job["request"]
                or receipt.get("status") not in permitted):
            raise ValueError("Existing alias receipt is not the planned terminal result")
    elif kind == "hint":
        readiness = hints.verify_source_hint_authoring(job["readiness"]["path"])
        permitted = {
            "provider_response_not_usable", "response_rejected",
            "response_validated_source_unchanged",
        }
        if (receipt.get("schema") != "aideal.source_hint_authoring_result.v1"
                or receipt.get("request") != job["request"]
                or job["request"] not in readiness.get("request_previews", [])
                or receipt.get("status") not in permitted):
            raise ValueError("Existing hint receipt is not the planned terminal result")
    else:
        raise ValueError("Unknown authoring job kind")
    return receipt


def verify_runtime_inputs(plan: dict, plan_path: Path, expected_plan_sha256: str,
                          job: dict | None = None) -> tuple[Path, Path, Path]:
    verify_plan_bytes(plan_path, expected_plan_sha256)
    release, python, key_file = verify_release(plan)
    if job is not None:
        verify_job_inputs(job["kind"], job)
    return release, python, key_file


def run(plan_path: Path, expected_plan_sha256: str) -> dict:
    plan = load_plan(plan_path, expected_plan_sha256)
    release, python, key_file = verify_runtime_inputs(
        plan, plan_path, expected_plan_sha256)
    root = Path(plan["controller_root"]).resolve()
    root.mkdir(parents=True, exist_ok=True)
    # A nonblocking process lock prevents two supervisors from sending the same
    # reviewed request at the same time.  The OS releases it after a crash.
    with (root / "CONTROLLER.lock").open("a+") as lock:
        try:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another authoring controller owns this namespace") from exc
        # The provider command itself is hash-bound again by each workflow helper.
        provider_command = [str(python), str(release / "workflow/model_adapter.py")]
        aliases, hints = import_release_modules(release)
        configured = [
            {"kind": "alias", **plan["alias"]},
            *({"kind": "hint", **job} for job in plan["hints"]),
        ]
        jobs = [{"kind": job["kind"], "status": "pending", "output": job["output"]}
                for job in configured]
        write_state(root, status="starting", plan_path=plan_path,
                    expected_plan_sha256=expected_plan_sha256, jobs=jobs)
        try:
            for index, job in enumerate(configured):
                release, python, key_file = verify_runtime_inputs(
                    plan, plan_path, expected_plan_sha256, job)
                output = Path(job["output"]).resolve()
                saved = existing_authoring_receipt(
                    job["kind"], job, output, provider_command, aliases, hints)
                if saved is not None:
                    jobs[index].update(receipt_summary(saved, output, reused=True))
                    write_state(root, status="running", plan_path=plan_path,
                                expected_plan_sha256=expected_plan_sha256,
                                jobs=jobs)
                    continue
                active = wait_for_slot(
                    plan, root, plan_path, expected_plan_sha256, jobs)
                verify_runtime_inputs(plan, plan_path, expected_plan_sha256, job)
                jobs[index].update(status="running", started_at=stamp())
                write_state(root, status="running", plan_path=plan_path,
                            expected_plan_sha256=expected_plan_sha256,
                            jobs=jobs, active=active)
                with private_provider_key(
                        key_file, forbidden_text=plan_path.resolve(strict=True).read_text()):
                    if job["kind"] == "alias":
                        receipt = aliases.run_alias_authoring_request(
                            job["readiness"]["path"], provider_command,
                            output, timeout_s=600)
                    else:
                        receipt = hints.run_source_hint_authoring_request(
                            job["readiness"]["path"], job["request"]["path"],
                            provider_command,
                            output, timeout_s=600)
                verify_runtime_inputs(plan, plan_path, expected_plan_sha256, job)
                recorded = existing_authoring_receipt(
                    job["kind"], job, output, provider_command, aliases, hints)
                if recorded != receipt:
                    raise ValueError("Returned authoring result differs from its receipt")
                jobs[index].update(receipt_summary(recorded, output, reused=False))
                write_state(root, status="running", plan_path=plan_path,
                            expected_plan_sha256=expected_plan_sha256, jobs=jobs)
            write_state(root, status="complete", plan_path=plan_path,
                        expected_plan_sha256=expected_plan_sha256, jobs=jobs)
            return {"status": "complete", "jobs": jobs}
        except BaseException as exc:
            for job in jobs:
                if job["status"] == "running":
                    job["status"] = "failed"
            write_state(root, status="failed", plan_path=plan_path,
                        expected_plan_sha256=expected_plan_sha256,
                        jobs=jobs, error=exc)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--expected-plan-sha256", required=True)
    parser.add_argument(
        "--check-only", action="store_true",
        help="Verify the plan/release and print active marker count without reading the key",
    )
    args = parser.parse_args()
    plan = load_plan(args.plan, args.expected_plan_sha256)
    verify_release(plan)
    if args.check_only:
        active = active_markers(plan["worker_markers"])
        print(json.dumps({
            "release_id": plan["release_id"],
            "plan_sha256": args.expected_plan_sha256,
            "configured_worker_markers": len(active),
            "active_worker_count": sum(bool(pids) for pids in active.values()),
            "provider_capacity": plan["provider_capacity"],
        }, sort_keys=True))
        return 0
    result = run(args.plan, args.expected_plan_sha256)
    print(json.dumps({"status": result["status"], "jobs": len(result["jobs"])},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
