#!/usr/bin/env python3
"""Execute one paired native-hint control against an isolated SedonaDB wheel.

The adapter receives the standard source-hint control request on stdin.  Its
hash-bound checker context selects either the baseline wheel or one candidate
wheel before SedonaDB is imported.  It reports explicit success/error fields;
it never calls a model and never changes the source checkout or wheel tree.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

try:
    from scripts.sedonadb.python_entrypoint import verify_python_entrypoint
except ModuleNotFoundError:  # Direct script execution sets this directory on sys.path.
    from python_entrypoint import verify_python_entrypoint


def sha(path: Path) -> str:
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def digest(value) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode()).hexdigest()


def verify(ref) -> bool:
    return (isinstance(ref, dict) and Path(ref.get("path", "")).is_file()
            and sha(Path(ref["path"])) == ref.get("sha256"))


def tree_digest(root: Path) -> str:
    root = root.resolve(strict=True)
    rows = []
    for path in sorted(root.rglob("*")):
        if (not path.is_file() or path.is_symlink() or "__pycache__" in path.parts
                or path.suffix in {".pyc", ".pyo"}):
            continue
        rows.append([path.relative_to(root).as_posix(), sha(path)])
    return digest(rows)


def main() -> int:
    request = json.load(sys.stdin)
    if (request.get("protocol") != "native_hint_development_v1"
            or request.get("role") not in
            {"trigger", "corrected", "valid", "nearby_negative"}
            or request.get("variant") not in {"baseline", "candidate"}):
        raise ValueError("Unknown paired-control request")
    context_path = Path(request["checker_context_path"]).resolve(strict=True)
    context = json.loads(context_path.read_text())
    required = {
        "schema_version", "language", "python", "source_revision",
        "runtimes", "runtime_helper", "scaffold", "scaffold_marker",
        "timeout_s", "allowed_candidate_sources", "artifacts",
    }
    if (set(context) != required or context["schema_version"] != 1
            or context["language"] != "sedonadb-wheel"
            or not isinstance(context["timeout_s"], int)
            or context["timeout_s"] <= 0
            or not all(verify(ref) for ref in [
                context["runtime_helper"], context["scaffold"],
                *context["artifacts"], *context["allowed_candidate_sources"].values(),
            ])):
        raise ValueError("Invalid SedonaDB control context")
    python = verify_python_entrypoint(context["python"])
    source_root = Path(request["source_root"]).resolve(strict=True)
    revision = subprocess.run(
        ["git", "-C", str(source_root), "rev-parse", "HEAD"], text=True,
        capture_output=True, check=True).stdout.strip()
    if revision != context["source_revision"]:
        raise ValueError("Control source revision changed")
    for ref in request.get("source_bindings", []):
        if not verify(ref):
            raise ValueError("Baseline source binding changed")
    overrides = request.get("source_overrides", {})
    expected_overrides = ({} if request["variant"] == "baseline"
                          else context["allowed_candidate_sources"])
    if overrides != expected_overrides:
        raise ValueError("Control source overrides differ from the admitted hint proposal")

    runtime = context["runtimes"].get(request["variant"])
    if (not isinstance(runtime, dict) or set(runtime) != {"site_packages", "tree_sha256"}
            or tree_digest(Path(runtime["site_packages"])) != runtime["tree_sha256"]):
        raise ValueError("Selected SedonaDB wheel tree changed")
    scaffold = Path(context["scaffold"]["path"]).read_text()
    marker = context["scaffold_marker"]
    if scaffold.count(marker) != 1:
        raise ValueError("Control scaffold must contain one exact insertion marker")
    marker_line = next((line for line in scaffold.splitlines()
                        if line.strip() == marker), None)
    if marker_line is None:
        raise ValueError("Control scaffold marker must occupy its own line")
    indentation = marker_line[:len(marker_line) - len(marker_line.lstrip())]
    inserted = "\n".join(indentation + line if line else line
                         for line in request["code"].splitlines())
    program = Path.cwd() / "control.py"
    program.write_text(scaffold.replace(marker_line, inserted))
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    helper_root = str(Path(context["runtime_helper"]["path"]).resolve().parent)
    env["PYTHONPATH"] = os.pathsep.join((runtime["site_packages"], helper_root))
    env.update(PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0",
               OMP_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1")
    try:
        child = subprocess.run(
            [python["path"], program], cwd=Path.cwd(), env=env,
            text=True, capture_output=True, timeout=context["timeout_s"])
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        # TimeoutExpired can carry raw bytes even when subprocess.run uses text mode.
        def decoded(output):
            return output.decode(errors="replace") if isinstance(output, bytes) else output or ""
        child = type("TimedOut", (), {
            "returncode": 124, "stdout": decoded(exc.stdout), "stderr": decoded(exc.stderr)})()
        timed_out = True
    error_type = error_message = ""
    terminal = None
    for line in (child.stderr + "\n" + child.stdout).splitlines():
        if line.startswith("__AIDEAL_ERROR__"):
            value = json.loads(line.removeprefix("__AIDEAL_ERROR__"))
            error_type, error_message = value["type"], value["message"]
            terminal = value.get("terminal", value)
    reached = "__AIDEAL_REACHED__" in child.stdout
    success = child.returncode == 0 and reached and not timed_out
    public = child.stderr + ("\n" if child.stderr and child.stdout else "") + child.stdout
    payload = {
        "request_sha256": digest(request),
        "execution_pass": success, "oracle_pass": success,
        "target_reached": reached, "public_feedback": public,
        "error_type": error_type, "error_message": error_message,
        "result_sha256": sha(Path.cwd() / "result.txt")
        if success and (Path.cwd() / "result.txt").is_file() else
        (hashlib.sha256(child.stdout.encode()).hexdigest() if success else ""),
        "returncode": child.returncode, "timed_out": timed_out,
        "terminal_error": terminal,
        "runtime_site_packages": runtime["site_packages"],
    }
    print(json.dumps(payload))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
