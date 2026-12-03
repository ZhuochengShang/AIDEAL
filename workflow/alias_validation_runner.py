"""Execute a hash-bound alias validation plan in a new isolated directory."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tempfile
import time
from typing import Any

from .alias_salvage import RECEIPT_SCHEMA, _canonical_bytes, _file_binding, _read_json, _verify_binding


PLAN_SCHEMA = "aideal.alias-executable-validation-plan/v1"
COMMAND_CHECKS = (
    "import_build",
    "forwarding_equivalence",
    "output_equivalence",
    "error_equivalence",
    "runtime_smoke",
)


def _safe_relative(value: Any) -> str:
    if (not isinstance(value, str) or not value or "\\" in value
            or PurePosixPath(value).is_absolute()
            or any(part in ("", ".", "..") for part in value.split("/"))):
        raise ValueError(f"Unsafe validation target: {value!r}")
    return value


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_bytes(value) + b"\n")


def _copy_binding(binding: dict[str, Any], target: Path, base: Path) -> dict[str, Any]:
    source = _verify_binding(binding, base=base)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
    copied = _file_binding(target)
    if copied["sha256"] != binding["sha256"] or copied["bytes"] != binding["bytes"]:
        raise ValueError("Validation input changed while copying")
    return copied


def run_validation_plan(plan_path: Path, output: Path) -> dict[str, Any]:
    """Run an explicit developer-authored plan; never invoke a model or a shell."""
    plan_path = plan_path.expanduser().resolve(strict=True)
    output = output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(f"Validation output already exists: {output}")
    plan = _read_json(plan_path)
    if plan.get("schema") != PLAN_SCHEMA:
        raise ValueError("Unsupported alias validation plan schema")
    proposal_path = _verify_binding(plan.get("proposal"), base=plan_path.parent)
    selected_path = _verify_binding(plan.get("selected_manifest"), base=plan_path.parent)
    ledger_path = _verify_binding(plan.get("ledger"), base=plan_path.parent)
    source_path = _verify_binding(plan.get("source_artifact"), base=plan_path.parent)
    proposal = _read_json(proposal_path)
    alias_binding = (proposal.get("artifacts") or {}).get("alias")
    if (not isinstance(alias_binding, dict)
            or alias_binding.get("sha256") != plan["source_artifact"].get("sha256")
            or alias_binding.get("bytes") != plan["source_artifact"].get("bytes")):
        raise ValueError("Plan source is not the proposal's exact alias artifact")
    alias_ids = sorted(row.get("alias_id") for row in proposal.get("aliases", [])
                       if isinstance(row, dict) and isinstance(row.get("alias_id"), str))
    if sorted(plan.get("covered_alias_ids") or []) != alias_ids or not alias_ids:
        raise ValueError("Plan must cover every alias in the source artifact")
    target = _safe_relative(plan.get("source_target"))
    if target != alias_binding.get("target"):
        raise ValueError("Plan installation target differs from proposal")
    commands = plan.get("commands")
    if not isinstance(commands, dict) or set(commands) != set(COMMAND_CHECKS):
        raise ValueError("Plan must define exactly the five executable checks")
    support = plan.get("support_files", [])
    if not isinstance(support, list):
        raise ValueError("support_files must be a list")
    timeout = plan.get("timeout_seconds", 180)
    if type(timeout) is not int or not 1 <= timeout <= 600:
        raise ValueError("timeout_seconds must be between 1 and 600")

    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=output.name + ".tmp-", dir=output.parent))
    try:
        workspace = stage / "workspace"
        installed_source = workspace / "installed" / target
        copied_source = _copy_binding(plan["source_artifact"], installed_source, plan_path.parent)
        copied_support = []
        for row in support:
            if not isinstance(row, dict) or not isinstance(row.get("artifact"), dict):
                raise ValueError("Support file must contain an artifact binding")
            destination = workspace / "support" / _safe_relative(row.get("target"))
            copied_support.append({"target": row["target"],
                                   "artifact": _copy_binding(row["artifact"], destination,
                                                             plan_path.parent)})
        classes = workspace / "classes"
        classes.mkdir(parents=True)
        installation = {
            "check": "installation", "status": "passed",
            "installed_source": {**copied_source, "target": target},
            "support_files": copied_support,
            "proposal_sha256": plan["proposal"]["sha256"],
            "model_calls": 0,
        }
        install_evidence = stage / "evidence" / "installation.json"
        _write_json(install_evidence, installation)
        checks: dict[str, Any] = {
            "installation": {"status": "passed", "evidence": {
                **_file_binding(install_evidence), "path": "evidence/installation.json"}},
        }
        failed = False
        replacements = {
            "workspace": str(workspace),
            "source": str(installed_source),
            "support": str(workspace / "support"),
            "classes": str(classes),
        }
        for name in COMMAND_CHECKS:
            spec = commands[name]
            if (not isinstance(spec, dict) or not isinstance(spec.get("argv"), list)
                    or not spec["argv"] or not all(isinstance(arg, str) and arg for arg in spec["argv"])
                    or not isinstance(spec.get("marker"), str)
                    or (name != "import_build" and not spec["marker"])):
                raise ValueError(f"Invalid command specification: {name}")
            argv = [arg.format(**replacements) for arg in spec["argv"]]
            if Path(argv[0]).name.casefold() in {
                    "sh", "bash", "zsh", "fish", "cmd", "cmd.exe", "powershell", "pwsh"}:
                raise ValueError("Validation plans may not invoke a command shell")
            cwd_relative = _safe_relative(spec.get("cwd", "workspace"))
            cwd = stage / cwd_relative
            cwd.mkdir(parents=True, exist_ok=True)
            started = time.monotonic()
            process = subprocess.run(argv, cwd=cwd, text=True, capture_output=True,
                                     timeout=timeout, shell=False)
            elapsed = time.monotonic() - started
            passed = (process.returncode == 0
                      and (not spec["marker"] or spec["marker"] in process.stdout))
            evidence = {
                "check": name, "status": "passed" if passed else "failed",
                "argv": argv, "cwd": str(cwd), "returncode": process.returncode,
                "stdout": process.stdout, "stderr": process.stderr,
                "required_stdout_marker": spec["marker"], "elapsed_seconds": elapsed,
                "proposal_sha256": plan["proposal"]["sha256"], "model_calls": 0,
            }
            evidence_path = stage / "evidence" / f"{name}.json"
            _write_json(evidence_path, evidence)
            checks[name] = {"status": evidence["status"], "evidence": {
                **_file_binding(evidence_path), "path": f"evidence/{name}.json"}}
            if not passed:
                failed = True
                break
        receipt = {
            "schema": RECEIPT_SCHEMA,
            "status": "failed" if failed else "passed",
            "proposal_sha256": plan["proposal"]["sha256"],
            "source_artifact_sha256": plan["source_artifact"]["sha256"],
            "selected_manifest_sha256": plan["selected_manifest"]["sha256"],
            "ledger_sha256": plan["ledger"]["sha256"],
            "covered_alias_ids": alias_ids,
            "checks": checks,
            "plan": _file_binding(plan_path),
            "model_calls": 0,
        }
        _write_json(stage / "RECEIPT.json", receipt)
        stage.rename(output)
        return receipt
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise

