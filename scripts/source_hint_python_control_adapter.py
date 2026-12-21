#!/usr/bin/env python3
"""Execute one paired Python source-hint control in an isolated runtime copy."""

import hashlib
import json
import os
from pathlib import Path
import runpy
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


def last_frame(trace):
    while trace is not None and trace.tb_next is not None:
        trace = trace.tb_next
    return trace


def observe_trigger(control, report):
    """Inspect the exception handled by the scaffold without editing the caller."""
    sys.argv = [control]
    sys.path[0] = str(Path(control).parent)
    try:
        runpy.run_path(control, run_name="__main__")
    except SystemExit as stop:
        # The pinned scaffold reports an exception and then raises SystemExit(1).
        # Its context retains the original traceback, even though no traceback
        # should be included in the model-visible diagnostic.
        exc = stop.__context__
        trace = last_frame(getattr(exc, "__traceback__", None))
        exit_frame = last_frame(stop.__traceback__).tb_frame.f_code
        origin = None
        if (stop.code == 1 and trace is not None and exit_frame.co_filename == control
                and exit_frame.co_name == "<module>"):
            frame = trace.tb_frame
            origin = {"file": frame.f_code.co_filename,
                      "module_file": frame.f_globals.get("__file__"),
                      "function": frame.f_code.co_name, "line": trace.tb_lineno,
                      "type": type(exc).__name__, "message": str(exc)}
        Path(report).write_text(json.dumps(origin))
        raise


def bound_trigger(site, request, source_root, package):
    """Require an exact exception location in the pinned isolated source."""
    if (not isinstance(site, dict) or set(site) != {"path", "function", "line"}
            or not isinstance(site["path"], str)
            or not isinstance(site["function"], str) or not site["function"].isidentifier()
            or type(site["line"]) is not int or site["line"] < 1):
        raise ValueError("Invalid Python trigger site")
    relative = Path(site["path"])
    if (relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py"
            or relative.parts[0] != package.name):
        raise ValueError("Trigger site escaped the package")
    baseline = (source_root / relative).resolve(strict=True)
    target = package.joinpath(*relative.parts[1:]).resolve(strict=True)
    if (not baseline.is_relative_to(source_root) or not target.is_relative_to(package)
            or not any(Path(ref["path"]).resolve() == baseline
                       for ref in request["source_bindings"])):
        raise ValueError("Unbound trigger source")
    binding = (request["source_overrides"].get(site["path"])
               if request["variant"] == "candidate" else {"sha256": file_sha(baseline)})
    if not binding or file_sha(target) != binding["sha256"]:
        raise ValueError("Unexpected trigger source in isolated runtime")
    return {"file": str(target), "module_file": str(target),
            "function": site["function"], "line": site["line"]}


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
    if (set(context) - {"trigger_site"} != required or context["schema_version"] != 1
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
    command = [context["interpreter"]["path"], str(test_file)]
    trigger = request["role"] == "trigger"
    expected = None
    if trigger and "trigger_site" in context:
        expected = bound_trigger(context["trigger_site"], request, source_root, package)
        report = Path.cwd() / "trigger_origin.json"
        command = [command[0], str(Path(__file__).resolve()), "--observe-trigger",
                   str(test_file), str(report)]
    try:
        child = subprocess.run(
            command,
            cwd=Path.cwd(), env=env, text=True, capture_output=True,
            timeout=context["timeout_s"])
        timed_out = False
    except subprocess.TimeoutExpired as exc:
        def as_text(value):
            return value.decode(errors="replace") if isinstance(value, bytes) else value or ""
        child = type("TimedOut", (), {
            "returncode": 124, "stdout": as_text(exc.stdout), "stderr": as_text(exc.stderr)})()
        timed_out = True
    error_type = error_message = ""
    errors = [line for line in (child.stderr + "\n" + child.stdout).splitlines()
              if line.startswith("__AIDEAL_ERROR__")]
    if len(errors) == 1:
        parsed = json.loads(errors[0][len("__AIDEAL_ERROR__"):])
        error_type, error_message = parsed["type"], parsed["message"]
    success = (child.returncode == 0 and not timed_out and not errors
               and "__AIDEAL_REACHED__" in child.stdout.splitlines())
    # A trigger fails before the normal completion marker. A matching error
    # string, an earlier exception or a caller-printed marker cannot prove reach.
    reached = success and not trigger
    if (expected and child.returncode == 1 and not timed_out and error_type
            and report.is_file() and errors[0] in child.stderr.splitlines()):
        reached = json.loads(report.read_text()) == dict(
            expected, type=error_type, message=error_message)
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
    if trigger:
        payload["verified_trigger_site"] = context["trigger_site"] if reached else None
    print(json.dumps(payload))


if __name__ == "__main__":
    if sys.argv[1:2] == ["--observe-trigger"]:
        observe_trigger(*sys.argv[2:])
    else:
        main()
