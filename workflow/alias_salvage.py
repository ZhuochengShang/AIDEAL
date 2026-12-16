"""Fail-closed salvage of old alias proposals for a current API bank.

The authoring model's proposal is evidence, not a treatment.  This module only
admits an alias source file when all aliases in that file still target the exact
current owner/signature, are simple direct delegates, and have a hash-bound
executable validation receipt.  A missing or unsupported check is a rejection.
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
from typing import Any


SCHEMA = "aideal.alias-salvage/v1"
RECEIPT_SCHEMA = "aideal.alias-salvage-validation/v1"
REQUIRED_CHECKS = (
    "import_build",
    "forwarding_equivalence",
    "output_equivalence",
    "error_equivalence",
    "installation",
    "runtime_smoke",
)


def _read_json(path: Path) -> Any:
    with path.open(encoding="utf-8") as stream:
        return json.load(stream)


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def _file_binding(path: Path) -> dict[str, Any]:
    path = path.expanduser().resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected a regular, non-symlink file: {path}")
    data = path.read_bytes()
    return {"path": str(path), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def _verify_binding(binding: Any, *, base: Path | None = None) -> Path:
    if not isinstance(binding, dict) or not isinstance(binding.get("path"), str):
        raise ValueError("Artifact binding must contain a path")
    path = Path(binding["path"]).expanduser()
    if not path.is_absolute():
        if base is None:
            raise ValueError("Relative artifact binding has no base directory")
        path = base / path
    actual = _file_binding(path)
    if (type(binding.get("bytes")) is not int
            or binding.get("bytes") != actual["bytes"]
            or binding.get("sha256") != actual["sha256"]):
        raise ValueError(f"Artifact size/hash mismatch: {path}")
    return Path(actual["path"])


def _inside_proposal(proposal_path: Path, binding: Any) -> Path:
    path = _verify_binding(binding)
    try:
        path.relative_to(proposal_path.parent.resolve())
    except ValueError as exc:
        raise ValueError("Proposal artifact escapes its batch directory") from exc
    return path


def _normal(value: Any) -> str:
    return re.sub(r"\s+", "", value if isinstance(value, str) else "")


def _selected_ids(payload: Any) -> tuple[set[str], dict[str, dict[str, Any]]]:
    """Read the supported selected-bank shapes without guessing missing IDs."""
    explicit: dict[str, dict[str, Any]] = {}
    if isinstance(payload, list):
        if all(isinstance(row, str) for row in payload):
            return set(payload), explicit
        if all(isinstance(row, dict) and isinstance(row.get("api_id"), str)
               for row in payload):
            for row in payload:
                explicit[row["api_id"]] = row
            return set(explicit), explicit
    if isinstance(payload, dict):
        ids = payload.get("api_ids")
        if not isinstance(ids, list) or not all(isinstance(row, str) for row in ids):
            raise ValueError("Selected manifest must contain a string api_ids list")
        targets = payload.get("targets", [])
        if not isinstance(targets, list):
            raise ValueError("Selected targets must be a list")
        for row in targets:
            if not isinstance(row, dict) or not isinstance(row.get("api_id"), str):
                raise ValueError("Selected target must contain api_id")
            explicit[row["api_id"]] = row
        if set(explicit) - set(ids):
            raise ValueError("Selected target is outside api_ids")
        return set(ids), explicit
    raise ValueError("Unsupported selected manifest shape")


def _selection_site_ids(payload: Any) -> set[str]:
    if payload is None:
        return set()
    if isinstance(payload, dict) and isinstance(payload.get("winner_site_ids"), list):
        values = payload["winner_site_ids"]
        if not all(isinstance(row, str) for row in values):
            raise ValueError("winner_site_ids must contain strings")
        return set(values)
    if isinstance(payload, list) and all(isinstance(row, dict) for row in payload):
        return {row["site_id"] for row in payload if isinstance(row.get("site_id"), str)}
    raise ValueError("Selection records must expose exact winner site IDs")


def _current_records(ledger: Any, selected: set[str], explicit: dict[str, dict[str, Any]],
                     winner_sites: set[str]) -> tuple[dict[str, dict[str, Any]], dict[str, str]]:
    if not isinstance(ledger, dict) or not isinstance(ledger.get("records"), list):
        raise ValueError("Ledger must contain records")
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in ledger["records"]:
        if isinstance(row, dict) and row.get("api_id") in selected:
            grouped.setdefault(row["api_id"], []).append(row)
    records: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    for api_id in sorted(selected):
        candidates = grouped.get(api_id, [])
        descriptor = explicit.get(api_id, {})
        if isinstance(descriptor.get("site_id"), str):
            candidates = [row for row in candidates
                          if row.get("site_id") == descriptor["site_id"]]
        elif isinstance(descriptor.get("signature"), str):
            candidates = [row for row in candidates
                          if _normal(row.get("signature")) == _normal(descriptor["signature"])]
        elif winner_sites:
            candidates = [row for row in candidates if row.get("site_id") in winner_sites]
        else:
            candidates = [row for row in candidates
                          if row.get("inventory_status") in (None, "candidate")]
        if len(candidates) == 1:
            records[api_id] = candidates[0]
        elif not candidates:
            errors[api_id] = "current_selected_record_missing"
        else:
            errors[api_id] = "current_selected_record_ambiguous"
    return records, errors


def _python_name(node: ast.AST, imports: dict[str, str]) -> str | None:
    if isinstance(node, ast.Name):
        return imports.get(node.id, node.id)
    if isinstance(node, ast.Attribute):
        prefix = _python_name(node.value, imports)
        return f"{prefix}.{node.attr}" if prefix else None
    if isinstance(node, ast.Call) and not node.args and not node.keywords:
        prefix = _python_name(node.func, imports)
        return f"{prefix}()" if prefix else None
    return None


def _target_paths(target: dict[str, Any]) -> set[str]:
    values = {
        target.get("preferred_public_path"), target.get("qualified_name"),
        target.get("api_id", "").split(":", 1)[-1],
    }
    values.update(target.get("public_access_paths") or [])
    owner, name = target.get("defining_owner"), target.get("name")
    if isinstance(owner, str) and isinstance(name, str):
        values.add(f"{owner}.{name}")
    return {_normal(str(value).replace("()", "")) for value in values if value}


def _simple_forwarded_arguments(call: ast.Call) -> bool:
    def simple(node: ast.AST) -> bool:
        return isinstance(node, ast.Name) or (
            isinstance(node, ast.Starred) and isinstance(node.value, ast.Name))
    return (all(simple(arg) for arg in call.args)
            and all(isinstance(item.value, ast.Name)
                    for item in call.keywords))


def _python_delegate(source: str, alias: str, target: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return False, "alias_source_parse_error", {"detail": str(exc)}
    imports: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module:
            for item in node.names:
                imports[item.asname or item.name] = f"{node.module}.{item.name}"
        elif isinstance(node, ast.Import):
            for item in node.names:
                imports[item.asname or item.name.split(".")[0]] = item.name
    functions = [node for node in tree.body
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == alias]
    if len(functions) != 1:
        return False, "alias_definition_not_unique", {"definitions": len(functions)}
    body = list(functions[0].body)
    if (body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        body.pop(0)
    if len(body) != 1 or not isinstance(body[0], ast.Return) or not isinstance(body[0].value, ast.Call):
        return False, "wrapper_not_single_return_call", {}
    call = body[0].value
    calls = [node for node in ast.walk(call) if isinstance(node, ast.Call)]
    # A parameterless receiver constructor is the only permitted nested call.
    if len(calls) > 2 or (len(calls) == 2 and not (
            isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call)
            and not call.func.value.args and not call.func.value.keywords)):
        return False, "wrapper_has_extra_call_or_computation", {"call_count": len(calls)}
    if not _simple_forwarded_arguments(call):
        return False, "wrapper_transforms_arguments", {}
    callee = _python_name(call.func, imports)
    direct = bool(callee and _normal(callee.replace("()", "")) in _target_paths(target))
    # A standalone ``self`` wrapper is only owner-bound when the same source
    # explicitly attaches it to the exact imported target class.  Do not infer a
    # receiver type merely from a friendly parameter name such as ``instance``.
    if not direct and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
        receiver = call.func.value.id
        first = functions[0].args.args[0].arg if functions[0].args.args else None
        owner = str(target.get("defining_owner") or target.get("owner") or "")
        attachments = []
        for node in tree.body:
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Attribute)
                    and node.targets[0].attr == alias
                    and isinstance(node.targets[0].value, ast.Name)
                    and isinstance(node.value, ast.Name) and node.value.id == alias):
                attachments.append(imports.get(node.targets[0].value.id,
                                               node.targets[0].value.id))
        if receiver == first == "self" and attachments == [owner]:
            direct = call.func.attr == target.get("name")
    if not direct:
        return False, "wrapper_does_not_call_exact_target", {"resolved_callee": callee}
    return True, "direct_delegate_static_pass", {"resolved_callee": callee}


def _strip_comments(source: str) -> str:
    source = re.sub(r"/\*.*?\*/", "", source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def _split_args(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


def _java_delegate(source: str, alias: str, target: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    text = _strip_comments(source)
    pattern = re.compile(
        r"(?:public\s+)?(?:static\s+)?[\w.$<>\[\], ?]+\s+" + re.escape(alias)
        + r"\s*\((?P<params>[^)]*)\)\s*\{(?P<body>.*?)\}", re.DOTALL)
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        return False, "alias_definition_not_unique", {"definitions": len(matches)}
    body = matches[0].group("body").strip()
    statement = re.fullmatch(r"return\s+(.+?)\s*;", body, re.DOTALL)
    if statement is None:
        statement = re.fullmatch(r"(.+?)\s*;", body, re.DOTALL)
    if statement is None:
        return False, "wrapper_not_single_delegate_statement", {}
    expression = statement.group(1).strip()
    call = re.fullmatch(r"(?:(new)\s+)?([\w.$]+)\s*\((.*)\)", expression, re.DOTALL)
    if call is None:
        return False, "wrapper_delegate_expression_unsupported", {"expression": expression[:160]}
    constructor, callee, args = call.groups()
    target_name = str(target.get("name") or target.get("api_id", "").rsplit(".", 1)[-1])
    owner = str(target.get("defining_owner") or target.get("owner") or "")
    expected = owner.rsplit(".", 1)[-1] if constructor else target_name
    if callee.rsplit(".", 1)[-1] != expected:
        return False, "wrapper_does_not_call_exact_target", {"resolved_callee": callee}
    params = {}
    for item in _split_args(matches[0].group("params")):
        words = item.replace("final ", "").split()
        if len(words) >= 2:
            params[words[-1]] = words[-2].split("<", 1)[0].replace("[]", "")
    arg_names = [part.strip() for part in _split_args(args)]
    if any(not re.fullmatch(r"[A-Za-z_$][\w$]*", item) or item not in params for item in arg_names):
        return False, "wrapper_transforms_arguments", {"arguments": arg_names}
    if not constructor and "." in callee:
        receiver = callee.rsplit(".", 1)[0]
        owner_simple = owner.rsplit(".", 1)[-1]
        if receiver in params and params[receiver].rsplit(".", 1)[-1] != owner_simple:
            return False, "wrapper_receiver_type_mismatch", {"receiver": receiver}
        if receiver not in params and receiver.rsplit(".", 1)[-1] != owner_simple:
            return False, "wrapper_receiver_owner_unproven", {"receiver": receiver}
    return True, "direct_delegate_static_pass", {"resolved_callee": callee}


def _scala_delegate(source: str, alias: str, target: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    text = _strip_comments(source)
    pattern = re.compile(
        r"\bdef\s+" + re.escape(alias) + r"(?:\[[^\]]*\])?\s*\((?P<params>[^)]*)\)"
        r"\s*(?::\s*[^=\n]+)?\s*=\s*(?:\{\s*(?P<block>[^{};]+?)\s*\}|"
        r"(?P<expr>[^\n;{}]+))", re.DOTALL)
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        return False, "alias_definition_not_unique", {"definitions": len(matches)}
    expression = (matches[0].group("block") or matches[0].group("expr") or "").strip()
    call = re.fullmatch(r"([\w.]+)(?:\((.*)\))?", expression)
    if call is None:
        return False, "wrapper_delegate_expression_unsupported", {"expression": expression[:160]}
    callee, args = call.groups()
    target_name = str(target.get("name") or target.get("api_id", "").rsplit(".", 1)[-1])
    if callee.rsplit(".", 1)[-1] != target_name:
        return False, "wrapper_does_not_call_exact_target", {"resolved_callee": callee}
    params = {}
    for item in _split_args(matches[0].group("params")):
        if ":" in item:
            name, kind = item.split(":", 1)
            params[name.strip()] = re.sub(r"\[.*", "", kind.strip()).rsplit(".", 1)[-1]
    arg_names = _split_args(args or "")
    if any(not re.fullmatch(r"[A-Za-z_$][\w$]*", item) or item not in params for item in arg_names):
        return False, "wrapper_transforms_arguments", {"arguments": arg_names}
    owner = str(target.get("defining_owner") or target.get("owner") or "").rsplit(".", 1)[-1]
    if "." in callee:
        receiver = callee.rsplit(".", 1)[0]
        if receiver in params and params[receiver] != owner:
            return False, "wrapper_receiver_type_mismatch", {"receiver": receiver}
        if receiver not in params and receiver.rsplit(".", 1)[-1] != owner:
            return False, "wrapper_receiver_owner_unproven", {"receiver": receiver}
    return True, "direct_delegate_static_pass", {"resolved_callee": callee}


def _direct_delegate(language: str, source: str, alias: str,
                     target: dict[str, Any]) -> tuple[bool, str, dict[str, Any]]:
    language = language.casefold()
    if language == "python":
        return _python_delegate(source, alias, target)
    if language == "java":
        return _java_delegate(source, alias, target)
    if language == "scala":
        return _scala_delegate(source, alias, target)
    return False, "unsupported_alias_language", {"language": language}


def _validation_receipt(path: Path, *, proposal_sha256: str, source_sha256: str,
                        selected_sha256: str, ledger_sha256: str,
                        alias_ids: list[str]) -> tuple[bool, str, dict[str, Any]]:
    if not path.exists():
        return False, "missing_executable_validation_receipt", {"expected": str(path)}
    try:
        receipt = _read_json(path)
        if receipt.get("schema") != RECEIPT_SCHEMA or receipt.get("status") != "passed":
            raise ValueError("Receipt schema/status is not passed")
        expected = {
            "proposal_sha256": proposal_sha256,
            "source_artifact_sha256": source_sha256,
            "selected_manifest_sha256": selected_sha256,
            "ledger_sha256": ledger_sha256,
        }
        if any(receipt.get(key) != value for key, value in expected.items()):
            raise ValueError("Receipt input binding mismatch")
        if sorted(receipt.get("covered_alias_ids") or []) != sorted(alias_ids):
            raise ValueError("Receipt does not cover exactly this source file's aliases")
        checks = receipt.get("checks")
        if not isinstance(checks, dict):
            raise ValueError("Receipt checks are missing")
        verified = {}
        for name in REQUIRED_CHECKS:
            check = checks.get(name)
            if not isinstance(check, dict) or check.get("status") != "passed":
                raise ValueError(f"Required check did not pass: {name}")
            evidence = check.get("evidence")
            _verify_binding(evidence, base=path.parent)
            verified[name] = evidence
        return True, "all_executable_checks_passed", {
            "receipt": _file_binding(path), "checks": verified,
        }
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
        return False, "invalid_executable_validation_receipt", {"detail": str(exc)}


def salvage_aliases(*, library: str, language: str, proposals_root: Path,
                    ledger_path: Path, selected_path: Path, output: Path,
                    selection_records_path: Path | None = None,
                    receipts_root: Path | None = None) -> dict[str, Any]:
    """Validate old proposals and create an immutable accepted-treatment package.

    This function never runs a model, build, or evaluation.  It consumes prior
    executable receipts and rejects candidates when any required evidence is absent.
    The output path must not exist.
    """
    proposals_root = proposals_root.expanduser().resolve(strict=True)
    ledger_path = ledger_path.expanduser().resolve(strict=True)
    selected_path = selected_path.expanduser().resolve(strict=True)
    output = output.expanduser().absolute()
    if output.exists():
        raise FileExistsError(f"Output already exists: {output}")
    ledger = _read_json(ledger_path)
    selected_payload = _read_json(selected_path)
    selected, explicit = _selected_ids(selected_payload)
    selection_payload = (_read_json(selection_records_path.expanduser().resolve(strict=True))
                         if selection_records_path else None)
    winners = _selection_site_ids(selection_payload)
    records, record_errors = _current_records(ledger, selected, explicit, winners)
    ledger_binding, selected_binding = _file_binding(ledger_path), _file_binding(selected_path)
    baseline = (ledger.get("source_snapshot") or {}).get("commit")
    if not isinstance(baseline, str) or not re.fullmatch(r"[0-9a-f]{40,64}", baseline):
        raise ValueError("Ledger lacks an exact source commit")
    proposals = sorted(proposals_root.glob("batch-*/proposal.json"))
    if not proposals:
        raise ValueError("No proposal.json files found")
    inventory: list[dict[str, Any]] = []
    accepted_sources: list[dict[str, Any]] = []
    for proposal_path in proposals:
        proposal_binding = _file_binding(proposal_path)
        proposal = _read_json(proposal_path)
        row: dict[str, Any] = {
            "batch": proposal_path.parent.name,
            "proposal": proposal_binding,
            "status": "rejected",
            "reasons": [],
            "aliases": [],
        }
        if proposal.get("status") != "proposed_unvalidated":
            row["reasons"].append("proposal_status_not_unvalidated_candidate")
        if proposal.get("baseline_revision") != baseline:
            row["reasons"].append("proposal_baseline_not_current_source")
        preview_path = proposal_path.parent / "preview.json"
        try:
            preview = _read_json(preview_path)
            if proposal.get("preview_sha256") != preview.get("preview_sha256"):
                raise ValueError("Proposal and preview identity differ")
            preview_apis = (preview.get("context") or {}).get("apis")
            if not isinstance(preview_apis, list):
                raise ValueError("Preview API context is missing")
            preview_by_id: dict[str, list[dict[str, Any]]] = {}
            for item in preview_apis:
                if isinstance(item, dict) and isinstance(item.get("api_id"), str):
                    preview_by_id.setdefault(item["api_id"], []).append(item)
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            row["reasons"].append("invalid_proposal_preview")
            row["preview_error"] = str(exc)
            preview_by_id = {}
        artifacts = proposal.get("artifacts") or {}
        source_binding = artifacts.get("alias")
        interface_binding = artifacts.get("alias_interface")
        try:
            source_path = _inside_proposal(proposal_path, source_binding)
            interface_path = _inside_proposal(proposal_path, interface_binding)
            source = source_path.read_text(encoding="utf-8")
        except (OSError, UnicodeError, ValueError, TypeError) as exc:
            row["reasons"].append("invalid_alias_artifact")
            row["artifact_error"] = str(exc)
            source_path = interface_path = None
            source = ""
        proposal_aliases = proposal.get("aliases")
        if not isinstance(proposal_aliases, list) or not proposal_aliases:
            row["reasons"].append("proposal_has_no_aliases")
            proposal_aliases = []
        for alias in proposal_aliases:
            alias_row = {
                "alias_id": alias.get("alias_id") if isinstance(alias, dict) else None,
                "name": alias.get("name") if isinstance(alias, dict) else None,
                "target_function": alias.get("target_function") if isinstance(alias, dict) else None,
                "status": "rejected",
                "reasons": [],
            }
            target_id = alias_row["target_function"]
            if not all(isinstance(alias_row[key], str) and alias_row[key]
                       for key in ("alias_id", "name", "target_function")):
                alias_row["reasons"].append("invalid_alias_metadata")
            if target_id not in selected:
                alias_row["reasons"].append("target_not_in_current_selected_bank")
            if target_id in record_errors:
                alias_row["reasons"].append(record_errors[target_id])
            current = records.get(target_id)
            prior = preview_by_id.get(target_id, [])
            if len(prior) != 1:
                alias_row["reasons"].append("proposal_target_context_not_unique")
            if current is not None and len(prior) == 1:
                if _normal(prior[0].get("defining_owner")) != _normal(current.get("defining_owner")):
                    alias_row["reasons"].append("target_owner_changed")
                if _normal(prior[0].get("signature")) != _normal(current.get("signature")):
                    alias_row["reasons"].append("target_signature_changed")
                if source_path is not None and not alias_row["reasons"]:
                    passed, reason, details = _direct_delegate(language, source, alias_row["name"], current)
                    alias_row["static_delegation"] = details
                    if not passed:
                        alias_row["reasons"].append(reason)
                    else:
                        alias_row["static_status"] = reason
            row["aliases"].append(alias_row)
        static_ok = bool(row["aliases"]) and not row["reasons"] and all(
            not alias_row["reasons"] for alias_row in row["aliases"])
        if static_ok and source_path is not None:
            receipt_path = ((receipts_root.expanduser().resolve() / f"{proposal_binding['sha256']}.json")
                            if receipts_root else Path("/__aideal_missing_receipt__"))
            directory_receipt = receipt_path.with_suffix("") / "RECEIPT.json"
            if not receipt_path.exists() and directory_receipt.exists():
                receipt_path = directory_receipt
            passed, reason, details = _validation_receipt(
                receipt_path,
                proposal_sha256=proposal_binding["sha256"],
                source_sha256=source_binding["sha256"],
                selected_sha256=selected_binding["sha256"],
                ledger_sha256=ledger_binding["sha256"],
                alias_ids=[item["alias_id"] for item in row["aliases"]],
            )
            row["executable_validation"] = details
            if passed:
                row["status"] = "accepted"
                for alias_row in row["aliases"]:
                    alias_row["status"] = "accepted"
                accepted_sources.append({
                    "proposal": proposal_binding,
                    "source_path": source_path,
                    "source_binding": source_binding,
                    "interface_path": interface_path,
                    "interface_binding": interface_binding,
                    "target": source_binding.get("target"),
                    "aliases": row["aliases"],
                    "validation": details,
                })
            else:
                row["reasons"].append(reason)
        inventory.append(row)

    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=output.name + ".tmp-", dir=output.parent))
    try:
        treatment_artifacts = []
        if accepted_sources:
            treatment_dir = stage / "treatment"
            treatment_dir.mkdir()
            interface_parts = []
            used_targets = set()
            for number, accepted in enumerate(accepted_sources, 1):
                target = accepted["target"]
                if not isinstance(target, str) or not target or target.casefold() in used_targets:
                    raise ValueError("Accepted alias artifact has a missing/duplicate install target")
                used_targets.add(target.casefold())
                suffix = accepted["source_path"].suffix
                copy = treatment_dir / f"alias_{number:04d}{suffix}"
                shutil.copyfile(accepted["source_path"], copy)
                copied = _file_binding(copy)
                if copied["sha256"] != accepted["source_binding"]["sha256"]:
                    raise ValueError("Accepted source changed while packaging")
                copied["path"] = f"treatment/{copy.name}"
                copied["target"] = target
                treatment_artifacts.append(copied)
                interface_parts.append(accepted["interface_path"].read_text(encoding="utf-8"))
            interface = treatment_dir / "ALIASES.md"
            interface.write_text("# Validated alias interfaces\n\n" + "\n\n".join(interface_parts),
                                 encoding="utf-8")
            interface_binding = _file_binding(interface)
            interface_binding["path"] = "treatment/ALIASES.md"
            treatment_manifest = {
                "schema": "aideal.validated-alias-treatment/v1",
                "library": library,
                "language": language,
                "baseline_revision": baseline,
                "ledger_sha256": ledger_binding["sha256"],
                "selected_manifest_sha256": selected_binding["sha256"],
                "status": "validated_installable",
                "artifacts": treatment_artifacts,
                "interface": interface_binding,
                "source_proposal_sha256": [row["proposal"]["sha256"] for row in inventory
                                            if row["status"] == "accepted"],
                "model_calls": 0,
            }
            treatment_manifest["treatment_sha256"] = _digest(treatment_manifest)
            (stage / "TREATMENT_MANIFEST.json").write_bytes(
                _canonical_bytes(treatment_manifest) + b"\n")
        accepted_aliases = sum(len(row["aliases"]) for row in inventory
                               if row["status"] == "accepted")
        reason_counts: dict[str, int] = {}
        for row in inventory:
            for reason in row["reasons"]:
                reason_counts[reason] = reason_counts.get(reason, 0) + 1
            for alias in row["aliases"]:
                for reason in alias["reasons"]:
                    reason_counts[reason] = reason_counts.get(reason, 0) + 1
        report = {
            "schema": SCHEMA,
            "library": library,
            "language": language,
            "status": "validated_treatment_available" if accepted_sources else "no_validated_aliases",
            "baseline_revision": baseline,
            "inputs": {
                "proposals_root": str(proposals_root),
                "ledger": ledger_binding,
                "selected_manifest": selected_binding,
                "selection_records": (_file_binding(selection_records_path)
                                      if selection_records_path else None),
                "receipts_root": str(receipts_root.expanduser().resolve()) if receipts_root else None,
            },
            "counts": {
                "selected_apis": len(selected),
                "proposal_files": len(inventory),
                "proposal_aliases": sum(len(row["aliases"]) for row in inventory),
                "accepted_source_files": len(accepted_sources),
                "accepted_aliases": accepted_aliases,
                "rejected_aliases": sum(len(row["aliases"]) for row in inventory) - accepted_aliases,
            },
            "reason_counts": dict(sorted(reason_counts.items())),
            "inventory": inventory,
            "model_calls": 0,
        }
        report["inventory_sha256"] = _digest(report)
        (stage / "INVENTORY.json").write_bytes(_canonical_bytes(report) + b"\n")
        stage.rename(output)
        return report
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise

