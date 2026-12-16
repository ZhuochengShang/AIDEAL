#!/usr/bin/env python3
"""Execute one paired Python source-hint control in an isolated runtime copy."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


def file_sha(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        allow_nan=False).encode()).hexdigest()


def verify(ref):
    path = Path(ref["path"])
    return (path.is_file() and path.stat().st_size == ref["bytes"]
            and file_sha(path) == ref["sha256"])


def tree_digest(root):
    """Hash regular runtime files while ignoring mutable interpreter caches."""
    root = Path(root).resolve(strict=True)
    rows = []
    for path in sorted(root.rglob("*")):
        if (not path.is_file() or path.is_symlink() or "__pycache__" in path.parts
                or path.suffix in {".pyc", ".pyo"}):
            continue
        rows.append([path.relative_to(root).as_posix(), path.stat().st_size,
                     file_sha(path)])
    return digest(rows)


def main():
    request = json.load(sys.stdin)
    if request.get("protocol") != "native_hint_development_v1" \
            or request.get("role") not in {
                "trigger", "corrected", "valid", "nearby_negative"} \
            or request.get("variant") not in {"baseline", "candidate"}:
        raise ValueError("Unknown paired-control request")
    context_path = Path(request["checker_context_path"]).resolve(strict=True)
    context = json.loads(context_path.read_text())
    required = {
        "schema_version", "language", "interpreter", "source_revision",
        "runtime_package_root", "runtime_tree_sha256", "package_name",
        "scaffold", "scaffold_marker", "timeout_s", "artifacts",
    }
    if (set(context) != required or context["schema_version"] != 1
            or context["language"] != "python"
            or not all(verify(ref) for ref in
                       [context["interpreter"], context["scaffold"],
                        *context["artifacts"]])
            or type(context["timeout_s"]) is not int or context["timeout_s"] <= 0):
        raise ValueError("Invalid Python control context")
    source_root = Path(request["source_root"]).resolve(strict=True)
    if subprocess.run(
            ["git", "-C", str(source_root), "rev-parse", "HEAD"],
            text=True, capture_output=True, check=True).stdout.strip() \
            != context["source_revision"]:
        raise ValueError("Control source revision changed")
    if subprocess.run(
            ["git", "-C", str(source_root), "status", "--porcelain=v1",
             "--untracked-files=all"], text=True, capture_output=True,
            check=True).stdout:
        raise ValueError("Control source checkout is not clean")
    for ref in request.get("source_bindings", []):
        if not verify(ref):
            raise ValueError("Baseline source binding changed")
    runtime_package = Path(context["runtime_package_root"]).resolve(strict=True)
    if runtime_package.name != context["package_name"] \
            or tree_digest(runtime_package) != context["runtime_tree_sha256"]:
        raise ValueError("Pinned Python runtime package changed")

    work = Path.cwd() / "isolated_runtime"
    package = work / context["package_name"]
    shutil.copytree(runtime_package, package, ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", "*.pyo"))
    overrides = request.get("source_overrides", {})
    if request["variant"] == "baseline" and overrides:
        raise ValueError("Baseline control cannot contain source overrides")
    for relative, ref in overrides.items():
        if not verify(ref):
            raise ValueError("Candidate source override changed")
        relative_path = Path(relative)
        if (relative_path.is_absolute() or ".." in relative_path.parts
                or not relative_path.parts
                or relative_path.parts[0] != context["package_name"]):
            raise ValueError("Candidate source override escaped the package")
        baseline = source_root / relative_path
        runtime_baseline = runtime_package.joinpath(*relative_path.parts[1:])
        if (not baseline.is_file() or not runtime_baseline.is_file()
                or file_sha(baseline) != file_sha(runtime_baseline)):
            raise ValueError("Runtime source differs from the pinned baseline")
        destination = work / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ref["path"], destination)

    scaffold = Path(context["scaffold"]["path"]).read_text()
    marker = context["scaffold_marker"]
    if scaffold.count(marker) != 1:
        raise ValueError("Control scaffold must contain one insertion marker")
    marker_line = next((line for line in scaffold.splitlines()
                        if line.strip() == marker), None)
    if marker_line is None:
        raise ValueError("Control scaffold marker must occupy its own line")
    indentation = marker_line[:len(marker_line) - len(marker_line.lstrip())]
    inserted = "\n".join(indentation + line if line else line
                         for line in request["code"].splitlines())
    test_file = Path.cwd() / "control.py"
    test_file.write_text(scaffold.replace(marker_line, inserted))
    env = dict(os.environ)
    env.pop("PYTHONHOME", None)
    env["PYTHONPATH"] = str(work)
    env.update(PYTHONDONTWRITEBYTECODE="1", OMP_NUM_THREADS="1",
               OPENBLAS_NUM_THREADS="1", NUMBA_NUM_THREADS="1",
               PYTHONHASHSEED="0")
    try:
        child = subprocess.run(
            [context["interpreter"]["path"], str(test_file)],
            cwd=Path.cwd(), env=env, text=True, capture_output=True,
            timeout=context["timeout_s"])
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        child = type("TimedOut", (), {
            "returncode": 124, "stdout": exc.stdout or "", "stderr": exc.stderr or ""})()
        timed_out = True
    error_type = error_message = ""
    for line in (child.stderr + "\n" + child.stdout).splitlines():
        if line.startswith("__AIDEAL_ERROR__"):
            parsed = json.loads(line[len("__AIDEAL_ERROR__"):])
            error_type, error_message = parsed["type"], parsed["message"]
    reached = "__AIDEAL_REACHED__" in child.stdout
    success = child.returncode == 0 and reached and not timed_out
    public = child.stderr + ("\n" if child.stderr and child.stdout else "") + child.stdout
    payload = {
        "request_sha256": digest(request),
        "execution_pass": success, "oracle_pass": success,
        "target_reached": reached, "public_feedback": public,
        "error_type": error_type, "error_message": error_message,
        "result_sha256": hashlib.sha256(child.stdout.encode()).hexdigest()
        if success else "", "returncode": child.returncode,
        "timed_out": timed_out,
        "import_root": str(work),
    }
    print(json.dumps(payload))


if __name__ == "__main__":
    main()
