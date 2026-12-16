#!/usr/bin/env python3
"""Run the reviewed SedonaDB treatment-authoring calls without oversubscription.

This is an operational controller for the 2026-12-15 SedonaDB treatment
development run.  It does not discover evidence, edit source, install a
treatment, or evaluate held-out tasks.  The frozen readiness/request packages
remain the authority for every provider call.

The controller intentionally binds the exact dc73418 release.  It waits until
fewer than ``provider_capacity`` named evaluation workers are active, reads the
credential only for the duration of one provider call, runs the alias request
first and at most three hint requests in order, and writes a heartbeat plus a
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


SCHEMA = "aideal.sedonadb_treatment_authoring_controller.v1"
EXPECTED_COMMIT = "dc7341856312cd9a337b87eaa35b2ef4fe8bf2bc"
EXPECTED_RELEASE_FILES = {
    "workflow/model_adapter.py":
        "4f0412670092c68a6bdf736b7f7ef615314a2632b1486dd8da4d09be855259ab",
    "workflow/sql_aliases.py":
        "1a5196430d6fa2e1823d8744a7044c0da9f124506258e84909a3c33b430c0e87",
    "workflow/source_hint_authoring.py":
        "f4e1dc4a736a1bf15aa733f9fd04ba5752fa0190d6c2520b0975f4ec92745d37",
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


def load_plan(path: Path) -> dict:
    plan = json.loads(path.resolve(strict=True).read_text())
    required = {
        "schema", "release_root", "release_commit", "python", "key_file",
        "controller_root", "provider_capacity", "poll_seconds",
        "stable_samples", "worker_markers", "alias", "hints",
    }
    if not isinstance(plan, dict) or set(plan) != required or plan["schema"] != SCHEMA:
        raise ValueError("Unknown or incomplete authoring-controller plan")
    if plan["release_commit"] != EXPECTED_COMMIT:
        raise ValueError("The controller is restricted to release " + EXPECTED_COMMIT)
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
    if not isinstance(alias, dict) or set(alias) != {"readiness", "output"}:
        raise ValueError("Alias job requires readiness and output")
    hints = plan["hints"]
    if (not isinstance(hints, list) or len(hints) > 3
            or any(not isinstance(job, dict)
                   or set(job) != {"readiness", "request", "output"}
                   for job in hints)):
        raise ValueError("Configure at most three ordered hint jobs")
    outputs = [Path(alias["output"]).resolve()] + [Path(job["output"]).resolve()
                                                    for job in hints]
    if len(set(outputs)) != len(outputs):
        raise ValueError("Every authoring call needs a distinct output namespace")
    controller_root = Path(plan["controller_root"]).resolve()
    if any(output == controller_root or output.is_relative_to(controller_root)
           for output in outputs):
        raise ValueError("Provider evidence must not overlap controller state")
    return plan


def verify_release(plan: dict) -> tuple[Path, Path, Path]:
    release = Path(plan["release_root"]).resolve(strict=True)
    python = Path(plan["python"]).resolve(strict=True)
    key_file = Path(plan["key_file"]).resolve(strict=True)
    if not release.is_dir() or not python.is_file() or not key_file.is_file():
        raise ValueError("Pinned release, Python, and key file must exist")
    if Path(sys.executable).resolve() != python:
        raise ValueError("Launch the controller with the pinned Python interpreter")
    for relative, expected in EXPECTED_RELEASE_FILES.items():
        path = (release / relative).resolve(strict=True)
        if not path.is_relative_to(release) or sha256(path) != expected:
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


def write_state(root: Path, *, status: str, plan_path: Path, jobs: list[dict],
                active: dict | None = None, error: Exception | None = None) -> None:
    value = {
        "schema": SCHEMA,
        "status": status,
        "updated_at": stamp(),
        "controller_pid": os.getpid(),
        "plan_path": str(plan_path.resolve()),
        "plan_sha256": sha256(plan_path.resolve(strict=True)),
        "jobs": jobs,
    }
    if active is not None:
        value["active_worker_markers"] = active
        value["active_worker_count"] = sum(bool(pids) for pids in active.values())
    if error is not None:
        value["error"] = {"type": type(error).__name__, "message": str(error)[:2000]}
    atomic_json(root / "STATE.json", value)


def wait_for_slot(plan: dict, root: Path, plan_path: Path, jobs: list[dict]) -> dict:
    stable = 0
    while True:
        active = active_markers(plan["worker_markers"])
        count = sum(bool(pids) for pids in active.values())
        stable = stable + 1 if count < plan["provider_capacity"] else 0
        write_state(root, status="waiting_provider_slot", plan_path=plan_path,
                    jobs=jobs, active=active)
        if stable >= plan["stable_samples"]:
            return active
        time.sleep(plan["poll_seconds"])


@contextmanager
def private_provider_key(key_file: Path):
    """Expose the key only to the provider child and erase it immediately."""
    secret = key_file.read_text().strip()
    if not secret or "\n" in secret or "\r" in secret:
        raise ValueError("Key file must contain one nonempty credential")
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
        aliases = importlib.import_module("workflow.sql_aliases")
        hints = importlib.import_module("workflow.source_hint_authoring")
    finally:
        sys.path.pop(0)
    for module in (aliases, hints):
        source = Path(module.__file__).resolve(strict=True)
        if not source.is_relative_to(release):
            raise ValueError("Imported workflow module outside the pinned release")
    return aliases, hints


def receipt_summary(receipt: dict, output: Path) -> dict:
    return {
        "status": receipt.get("status", "unknown"),
        "provider_calls": receipt.get("provider_calls"),
        "usage": receipt.get("usage"),
        "output": str(output),
        "receipt": str(output / "AUTHORING.json"),
        "receipt_sha256": sha256(output / "AUTHORING.json"),
        "finished_at": stamp(),
    }


def run(plan_path: Path) -> dict:
    plan = load_plan(plan_path)
    release, python, key_file = verify_release(plan)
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
        write_state(root, status="starting", plan_path=plan_path, jobs=jobs)
        try:
            for index, job in enumerate(configured):
                active = wait_for_slot(plan, root, plan_path, jobs)
                jobs[index].update(status="running", started_at=stamp())
                write_state(root, status="running", plan_path=plan_path,
                            jobs=jobs, active=active)
                output = Path(job["output"]).resolve()
                # Existing terminal evidence is returned by the hint helper and is
                # rejected by the alias helper.  The controller itself never retries
                # a nonterminal provider response in the same namespace.
                with private_provider_key(key_file):
                    if job["kind"] == "alias":
                        receipt = aliases.run_alias_authoring_request(
                            job["readiness"], provider_command, output, timeout_s=600)
                    else:
                        receipt = hints.run_source_hint_authoring_request(
                            job["readiness"], job["request"], provider_command,
                            output, timeout_s=600)
                jobs[index].update(receipt_summary(receipt, output))
                write_state(root, status="running", plan_path=plan_path, jobs=jobs)
                if receipt.get("provider_calls") != 1:
                    raise ValueError("Authoring helper did not record exactly one provider call")
            write_state(root, status="complete", plan_path=plan_path, jobs=jobs)
            return {"status": "complete", "jobs": jobs}
        except BaseException as exc:
            for job in jobs:
                if job["status"] == "running":
                    job["status"] = "failed"
            write_state(root, status="failed", plan_path=plan_path, jobs=jobs, error=exc)
            raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument(
        "--check-only", action="store_true",
        help="Verify the plan/release and print active marker count without reading the key",
    )
    args = parser.parse_args()
    plan = load_plan(args.plan)
    verify_release(plan)
    if args.check_only:
        active = active_markers(plan["worker_markers"])
        print(json.dumps({
            "release_commit": plan["release_commit"],
            "configured_worker_markers": len(active),
            "active_worker_count": sum(bool(pids) for pids in active.values()),
            "provider_capacity": plan["provider_capacity"],
        }, sort_keys=True))
        return 0
    result = run(args.plan)
    print(json.dumps({"status": result["status"], "jobs": len(result["jobs"])},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
