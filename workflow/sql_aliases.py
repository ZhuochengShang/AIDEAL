"""Source-bound alias treatments for registered SQL APIs.

The audience-facing API is a SQL function name, while the implementation is a
Rust UDF constructor.  This module bridges those identities without treating a
documentation page as implementation source.  The model may propose only a
new SQL name and rationale; AIDEAL owns the bounded ``with_aliases`` edit.
"""
from __future__ import annotations

from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re

from .ablation import bind, digest, load, seal_record, verify_artifact
from .execution import atomic_json, invoke, ownership


REQUEST_SCHEMA = "aideal.registered-sql-alias-request/v1"
TREATMENT_SCHEMA = "aideal.registered-sql-alias-treatment/v1"
READINESS_SCHEMA = "aideal.registered-sql-alias-readiness/v1"
AUTHORING_SCHEMA = "aideal.registered-sql-alias-authoring/v1"
CANDIDATE_SCHEMA = "aideal.registered-sql-alias-candidate/v1"
_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_relative(value: object) -> str:
    if not isinstance(value, str) or not value or "\\" in value or "\0" in value:
        raise ValueError("Rust source path must be a safe relative filename")
    path = PurePosixPath(value)
    if path.is_absolute() or path.suffix != ".rs" or any(part in ("", ".", "..") for part in path.parts):
        raise ValueError("Registered SQL aliases require a relative Rust source file")
    return path.as_posix()


def _load(path: Path) -> dict:
    value = json.loads(path.read_text())
    if not isinstance(value, dict):
        raise ValueError("Registration-origin audit must be an object")
    return value


def load_registration_origins(origin_path, source_root, *, expected_revision=None) -> dict[str, dict]:
    """Verify the source audit and return selected, uniquely source-bound targets."""
    origin_path = Path(origin_path).expanduser().resolve(strict=True)
    source_root = Path(source_root).expanduser().resolve(strict=True)
    audit = _load(origin_path)
    if audit.get("schema") != 2 or audit.get("kind") != "registered_sql_origin_audit":
        raise ValueError("Unsupported registered SQL origin audit")
    revision = audit.get("source_commit")
    if expected_revision is not None and revision != expected_revision:
        raise ValueError("Registration-origin audit belongs to a different source revision")
    records = audit.get("records")
    if not isinstance(records, list) or not records:
        raise ValueError("Registration-origin audit has no records")
    targets: dict[str, dict] = {}
    for record in records:
        if not isinstance(record, dict) or record.get("selection_status") != "selected":
            continue
        api_id = record.get("api_id")
        name = record.get("name")
        bindings = record.get("source_registration_bindings")
        if (not isinstance(api_id, str) or not api_id.startswith("sql:")
                or not isinstance(name, str) or api_id != "sql:" + name
                or record.get("origin_status") != "owned_registration_source_bound"
                or not isinstance(bindings, list) or len(bindings) != 1
                or bindings[0].get("binding_kind") != "registered_owned_udf_constructor"):
            continue
        binding = bindings[0]
        relative = _safe_relative(binding.get("defining_file"))
        path = (source_root / relative).resolve(strict=True)
        if not path.is_relative_to(source_root) or not path.is_file() or path.is_symlink():
            raise ValueError("Bound Rust source escapes the pinned source root")
        data = path.read_bytes()
        if _sha(data) != binding.get("source_sha256"):
            raise ValueError("Bound Rust source differs from the origin audit: " + relative)
        text = data.decode("utf-8")
        # The source audit records Python string offsets, not UTF-8 byte offsets.
        # Rust comments may contain non-ASCII text, so slicing bytes would bind a
        # different span even when the complete file hash is unchanged.
        start, end = binding.get("start"), binding.get("end")
        if (type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text)
                or _sha(text[start:end].encode("utf-8")) != binding.get("source_span_sha256")):
            raise ValueError("Bound Rust constructor span differs from the origin audit: " + relative)
        if api_id in targets:
            raise ValueError("Duplicate selected SQL API identity: " + api_id)
        targets[api_id] = {
            "api_id": api_id,
            "name": name,
            "signature": record.get("signature", ""),
            "registration_kind": record.get("registration_kind"),
            "source_revision": revision,
            "source": {**binding, "defining_file": relative},
        }
    if not targets:
        raise ValueError("No uniquely source-bound selected SQL APIs")
    return targets


def alias_authoring_request(targets: dict[str, dict], *, development_failures=None) -> dict:
    """Create a bounded model request; no Rust code is requested from the model."""
    if not isinstance(targets, dict) or not targets:
        raise ValueError("Alias authoring requires verified SQL targets")
    failures = development_failures or []
    if not isinstance(failures, list):
        raise ValueError("Development failures must be a list")
    supplied = []
    for api_id in sorted(targets):
        target = targets[api_id]
        supplied.append({key: target.get(key) for key in
                         ("api_id", "name", "signature", "registration_kind")})
    return {
        "schema": REQUEST_SCHEMA,
        "system": (
            "Propose clearer executable SQL aliases for the supplied registered SQL APIs. "
            "Return JSON only with schema_version=1 and aliases. Each alias has name, "
            "target_function, and rationale. Use an exact supplied API ID. Propose an alias "
            "only when it improves discoverability; returning an empty list is valid. Do not "
            "write Rust, SQL wrappers, or implementation code. AIDEAL will construct and "
            "validate the bounded Rust registration edit."
        ),
        "user": {"apis": supplied, "development_failures": failures},
    }


def validate_alias_proposals(value, targets: dict[str, dict], *, registered_names=()) -> list[dict]:
    """Validate model alias metadata against exact source-bound SQL targets."""
    if (not isinstance(value, dict) or value.get("schema_version") != 1
            or set(value) != {"schema_version", "aliases"}
            or not isinstance(value["aliases"], list) or len(value["aliases"]) > 20):
        raise ValueError("Invalid registered SQL alias response")
    reserved = {str(name).casefold() for name in registered_names}
    reserved.update(target["name"].casefold() for target in targets.values())
    seen, result = set(), []
    for row in value["aliases"]:
        if not isinstance(row, dict) or set(row) != {"name", "target_function", "rationale"}:
            raise ValueError("Invalid registered SQL alias record")
        name, target_id, rationale = row["name"], row["target_function"], row["rationale"]
        if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
            raise ValueError("SQL alias name must be an unquoted identifier")
        folded = name.casefold()
        if folded in reserved or folded in seen:
            raise ValueError("SQL alias name collides with an existing or proposed name")
        if target_id not in targets:
            raise ValueError("SQL alias target was not in the verified model input")
        if not isinstance(rationale, str) or not rationale.strip():
            raise ValueError("SQL alias rationale must be nonempty text")
        seen.add(folded)
        result.append({"name": folded, "target_function": target_id,
                       "rationale": rationale.strip()})
    return result


def _masked_rust(text: str) -> str:
    """Mask Rust comments and quoted literals while preserving byte-like offsets."""
    out, index, state, depth = list(text), 0, "code", 0
    while index < len(text):
        pair = text[index:index + 2]
        char = text[index]
        if state == "code":
            if pair == "//":
                out[index:index + 2] = "  "; index += 2; state = "line"; continue
            if pair == "/*":
                out[index:index + 2] = "  "; index += 2; state = "block"; depth = 1; continue
            if char == '"':
                out[index] = " "; index += 1; state = "string"; continue
            if char == "'" and index + 2 < len(text):
                # Rust lifetimes use a leading apostrophe without a closing quote.
                end = text.find("'", index + 1, min(len(text), index + 8))
                if end > index + 1:
                    out[index] = " "; index += 1; state = "char"; continue
            index += 1; continue
        if state == "line":
            if char == "\n": state = "code"
            else: out[index] = " "
            index += 1; continue
        if state == "block":
            if pair == "/*": depth += 1; out[index:index + 2] = "  "; index += 2; continue
            if pair == "*/": depth -= 1; out[index:index + 2] = "  "; index += 2; state = "code" if depth == 0 else "block"; continue
            if char != "\n": out[index] = " "
            index += 1; continue
        if char == "\\":
            out[index] = " ";
            if index + 1 < len(text): out[index + 1] = " "
            index += 2; continue
        if (state == "string" and char == '"') or (state == "char" and char == "'"):
            out[index] = " "; index += 1; state = "code"; continue
        if char != "\n": out[index] = " "
        index += 1
    return "".join(out)


def _function_body(span: str, owner: str) -> tuple[int, int]:
    name = owner.rsplit("::", 1)[-1]
    masked = _masked_rust(span)
    matches = list(re.finditer(r"\bpub\s+fn\s+" + re.escape(name) + r"\s*\(", masked))
    if len(matches) != 1:
        raise ValueError("Origin span does not contain one exact public UDF constructor")
    opening = masked.find("{", matches[0].end())
    if opening < 0:
        raise ValueError("Rust UDF constructor lacks a braced body")
    depth, index = 1, opening + 1
    while index < len(masked) and depth:
        depth += (masked[index] == "{") - (masked[index] == "}")
        index += 1
    if depth:
        raise ValueError("Rust UDF constructor braces are unbalanced")
    if masked[index:].strip():
        raise ValueError("Origin span contains content after the UDF constructor")
    return opening + 1, index - 1


def _patch_function_span(span: str, binding: dict, aliases: list[str]) -> tuple[str, dict]:
    if not aliases:
        return span, {"aliases": [], "edit": "none"}
    owner = binding.get("defining_owner")
    if not isinstance(owner, str) or not owner:
        raise ValueError("Rust registration binding lacks its defining owner")
    body_start, body_end = _function_body(span, owner)
    body = span[body_start:body_end]
    masked = _masked_rust(body)
    existing = list(re.finditer(r"\.with_aliases\s*\(\s*vec!\s*\[", masked))
    rendered = [f'"{alias}".to_string()' for alias in aliases]
    if existing:
        if len(existing) != 1:
            raise ValueError("Rust UDF constructor has multiple alias lists")
        begin = existing[0].end()
        close = masked.find("]", begin)
        if close < 0:
            raise ValueError("Rust UDF alias vector is not statically bounded")
        old = body[begin:close]
        present = set(re.findall(r'"([A-Za-z_][A-Za-z0-9_]*)"\s*\.to_string\(\)', old))
        if present.intersection(aliases):
            raise ValueError("Proposed SQL alias is already registered on the target")
        separator = ", " if old.strip() else ""
        replacement = old.rstrip() + separator + ", ".join(rendered) + old[len(old.rstrip()):]
        edited_body = body[:begin] + replacement + body[close:]
        mode = "extend_existing_with_aliases"
    else:
        tail = len(body.rstrip())
        expression = body[:tail]
        if not expression.strip() or expression.rstrip().endswith(";"):
            raise ValueError("Rust UDF constructor does not end in a returned expression")
        suffix = f'.with_aliases(vec![{", ".join(rendered)}])'
        edited_body = expression + suffix + body[tail:]
        mode = "append_with_aliases"
    edited = span[:body_start] + edited_body + span[body_end:]
    if edited == span:
        raise ValueError("Rust alias patch made no source change")
    return edited, {"aliases": aliases, "edit": mode,
                    "source_span_before_sha256": _sha(span.encode()),
                    "source_span_after_sha256": _sha(edited.encode())}


def build_alias_treatment(origin_path, source_root, response, *, expected_revision=None,
                          registered_names=()) -> dict:
    """Render verified Rust edits in memory; callers decide where to install them."""
    source_root = Path(source_root).expanduser().resolve(strict=True)
    targets = load_registration_origins(origin_path, source_root,
                                        expected_revision=expected_revision)
    aliases = validate_alias_proposals(response, targets, registered_names=registered_names)
    by_target: dict[str, list[str]] = defaultdict(list)
    for alias in aliases:
        by_target[alias["target_function"]].append(alias["name"])
    by_file: dict[str, list[tuple[dict, list[str], str]]] = defaultdict(list)
    for target_id, names in by_target.items():
        binding = targets[target_id]["source"]
        by_file[binding["defining_file"]].append((binding, sorted(names), target_id))
    files, proofs = {}, []
    for relative, edits in sorted(by_file.items()):
        path = (source_root / relative).resolve(strict=True)
        original = path.read_bytes()
        text = original.decode("utf-8")
        # Descending character offsets keep every unedited audit span stable.
        for binding, names, target_id in sorted(edits, key=lambda item: item[0]["start"], reverse=True):
            start, end = binding["start"], binding["end"]
            span = text[start:end]
            if _sha(span.encode("utf-8")) != binding["source_span_sha256"]:
                raise ValueError("Rust UDF span changed before alias construction: " + target_id)
            replacement, proof = _patch_function_span(span, binding, names)
            text = text[:start] + replacement + text[end:]
            proofs.append({"target_function": target_id, "file": relative, **proof})
        files[relative] = {"original_sha256": _sha(original),
                           "content": text,
                           "treated_sha256": _sha(text.encode("utf-8"))}
    return {"schema": TREATMENT_SCHEMA, "source_revision": expected_revision,
            "aliases": aliases, "files": files, "proofs": proofs,
            "requires_native_build_and_paired_execution_validation": True}


def _all_registered_names(origin_path) -> list[str]:
    """Return the complete selected-name set used for collision checks."""
    audit = _load(Path(origin_path).expanduser().resolve(strict=True))
    records = audit.get("records")
    if not isinstance(records, list):
        raise ValueError("Registration-origin audit has no records")
    names = [row.get("name") for row in records
             if isinstance(row, dict) and row.get("selection_status") == "selected"]
    if any(not isinstance(name, str) or not _IDENTIFIER.fullmatch(name) for name in names):
        raise ValueError("Selected SQL registry contains an unsafe name")
    if len({name.casefold() for name in names}) != len(names):
        raise ValueError("Selected SQL registry contains case-insensitive duplicates")
    return sorted(names, key=str.casefold)


def prepare_alias_authoring(origin_path, source_root, development_failures, output, *,
                            expected_revision, model="gemini-3.1-flash-lite",
                            max_output_tokens=4096, temperature=0,
                            development_failures_path=None) -> dict:
    """Freeze one unsent, source-bound SQL-alias authoring request.

    ``development_failures`` is deliberately supplied by the caller so this
    layer cannot silently inspect held-out evaluation records.  The request
    asks the model for metadata only; AIDEAL constructs every Rust edit later.
    """
    output = Path(output).expanduser().resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new SQL-alias authoring output directory")
    if (not isinstance(model, str) or not model or type(max_output_tokens) is not int
            or not 256 <= max_output_tokens <= 16384
            or not isinstance(temperature, (int, float)) or not 0 <= temperature <= 1):
        raise ValueError("Invalid SQL-alias authoring model settings")
    targets = load_registration_origins(
        origin_path, source_root, expected_revision=expected_revision)
    if not isinstance(development_failures, list):
        raise ValueError("Development failures must be an explicit list")
    failure_ref = None
    if development_failures_path is not None:
        raw_failure_path = Path(development_failures_path).expanduser()
        if raw_failure_path.is_symlink():
            raise ValueError("Development failures must be a regular file")
        failure_path = raw_failure_path.resolve(strict=True)
        if not failure_path.is_file():
            raise ValueError("Development failures must be a regular file")
        try:
            recorded_failures = json.loads(failure_path.read_text())
        except json.JSONDecodeError as exc:
            raise ValueError("Development-failure evidence is not valid JSON") from exc
        if recorded_failures != development_failures:
            raise ValueError("Development-failure evidence differs from the model request")
        failure_ref = bind(failure_path)
    registered = _all_registered_names(origin_path)
    request = alias_authoring_request(targets, development_failures=development_failures)
    request.update({"model": model, "max_output_tokens": max_output_tokens,
                    "temperature": temperature, "sent": False, "provider_calls": 0})
    request["input_characters"] = len(request["system"]) + len(
        json.dumps(request["user"], sort_keys=True, ensure_ascii=False))
    request["estimated_input_tokens"] = math.ceil(request["input_characters"] / 4)
    source_root = Path(source_root).expanduser().resolve(strict=True)
    origin_ref = bind(Path(origin_path).expanduser().resolve(strict=True))
    source_refs = []
    for target in targets.values():
        path = source_root / target["source"]["defining_file"]
        ref = bind(path)
        if ref not in source_refs:
            source_refs.append(ref)
    with ownership(output):
        request_path = output / "REQUEST.json"
        atomic_json(request_path, seal_record(request))
        readiness = {
            "schema": READINESS_SCHEMA, "status": "ready_for_review",
            "source_root": str(source_root), "source_revision": expected_revision,
            "origin": origin_ref,
            "request": bind(request_path), "source_files": source_refs,
            "registered_names": registered, "eligible_targets": len(targets),
            "provider_calls": 0, "source_modified": False,
            "installation_performed": False,
            "held_out_content_included": False,
            "artifacts": [bind(request_path), origin_ref, *source_refs,
                          bind(Path(__file__).resolve(strict=True))],
        }
        if failure_ref is not None:
            readiness["development_failures"] = failure_ref
            readiness["artifacts"].append(failure_ref)
        readiness = seal_record(readiness)
        atomic_json(output / "READINESS.json", readiness)
    return {"readiness": str(output / "READINESS.json"),
            "eligible_targets": len(targets), "provider_calls": 0}


def verify_alias_authoring(path) -> dict:
    """Verify an unsent SQL-alias request and every bound source byte."""
    path = Path(path).expanduser().resolve(strict=True)
    value = load(path)
    if (value.get("schema") != READINESS_SCHEMA
            or value.get("status") != "ready_for_review"
            or value.get("sha256") != digest({k: v for k, v in value.items() if k != "sha256"})
            or value.get("provider_calls") != 0
            or value.get("source_modified") is not False
            or value.get("held_out_content_included") is not False
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Changed or unsafe SQL-alias authoring package")
    request = load(value["request"]["path"])
    if (request.get("schema") != REQUEST_SCHEMA or request.get("sent") is not False
            or request.get("provider_calls") != 0
            or request.get("sha256") != digest(
                {k: v for k, v in request.items() if k != "sha256"})):
        raise ValueError("Changed SQL-alias request")
    failure_ref = value.get("development_failures")
    if failure_ref is not None:
        if not verify_artifact(failure_ref):
            raise ValueError("Changed SQL-alias development failures")
        failures = load(failure_ref["path"])
        if failures != request.get("user", {}).get("development_failures"):
            raise ValueError("SQL-alias request differs from its development failures")
    targets = load_registration_origins(
        value["origin"]["path"], value["source_root"],
        expected_revision=value["source_revision"])
    if len(targets) != value["eligible_targets"]:
        raise ValueError("Eligible SQL alias target set changed")
    return value


def run_alias_authoring_request(readiness_path, command, output, *, timeout_s=300) -> dict:
    """Send the reviewed alias request once and retain the exact provider record."""
    readiness_path = Path(readiness_path).expanduser().resolve(strict=True)
    readiness = verify_alias_authoring(readiness_path)
    if (not isinstance(command, (list, tuple)) or not command
            or any(not isinstance(part, str) or not part for part in command)
            or type(timeout_s) is not int or timeout_s <= 0):
        raise ValueError("Pin a provider command and positive timeout")
    command_refs = [bind(part) for part in command if Path(part).is_file()]
    if not command_refs:
        raise ValueError("Provider command must contain a hash-bound executable or script")
    request = load(readiness["request"]["path"])
    provider_request = {
        "model": request["model"], "system": request["system"],
        "prompt": json.dumps(request["user"], sort_keys=True, ensure_ascii=False),
        "temperature": request["temperature"],
        "max_output_tokens": request["max_output_tokens"],
    }
    output = Path(output).expanduser().resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new SQL-alias provider output directory")
    with ownership(output):
        attempt = output / "provider" / "attempt_0001"
        process = invoke(list(command), provider_request, attempt, timeout_s)
        verify_alias_authoring(readiness_path)
        payload = process.get("payload") if process.get("status") == "ok" else None
        artifacts = [bind(readiness_path), *command_refs,
                     bind(attempt / "request.json"), bind(attempt / "process.json"),
                     bind(attempt / "stdout.txt"), bind(attempt / "stderr.txt")]
        receipt = {
            "schema": AUTHORING_SCHEMA, "readiness": bind(readiness_path),
            "request": readiness["request"], "provider_calls": 1,
            "provider_command": list(command), "usage": (payload or {}).get("usage"),
            "source_modified": False, "installation_performed": False,
            "artifacts": artifacts,
        }
        from .response_status import solution_state, strip_code_fence
        state = solution_state(payload or {})
        receipt["solution_state"] = state
        if not state["executable"]:
            receipt["status"] = "provider_response_not_usable"
        else:
            raw = strip_code_fence(payload["code"]).strip()
            response_path = output / "response.txt"
            response_path.write_text(raw + "\n")
            receipt["response"] = bind(response_path)
            receipt["artifacts"].append(receipt["response"])
            targets = load_registration_origins(
                readiness["origin"]["path"], readiness["source_root"],
                expected_revision=readiness["source_revision"])
            try:
                aliases = validate_alias_proposals(
                    json.loads(raw), targets,
                    registered_names=readiness["registered_names"])
            except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
                receipt["status"] = "response_rejected"
                receipt["rejection"] = {"type": type(exc).__name__,
                                        "message": str(exc)[:2000]}
            else:
                validated_path = output / "validated_aliases.json"
                atomic_json(validated_path, {"schema_version": 1, "aliases": aliases})
                receipt["validated_aliases"] = bind(validated_path)
                receipt["artifacts"].append(receipt["validated_aliases"])
                receipt["status"] = ("response_validated_source_unchanged" if aliases
                                     else "validated_no_alias_proposed")
        sealed = seal_record(receipt)
        atomic_json(output / "AUTHORING.json", sealed)
    return sealed


def prepare_alias_candidate(readiness_path, authoring_path, output) -> dict:
    """Construct candidate Rust files locally from validated alias metadata."""
    readiness_path = Path(readiness_path).expanduser().resolve(strict=True)
    readiness = verify_alias_authoring(readiness_path)
    authoring_path = Path(authoring_path).expanduser().resolve(strict=True)
    authoring = load(authoring_path)
    if (authoring.get("schema") != AUTHORING_SCHEMA
            or authoring.get("status") != "response_validated_source_unchanged"
            or authoring.get("readiness") != bind(readiness_path)
            or authoring.get("sha256") != digest(
                {k: v for k, v in authoring.items() if k != "sha256"})
            or not all(verify_artifact(ref) for ref in authoring.get("artifacts", []))):
        raise ValueError("Use one verified nonempty SQL-alias authoring result")
    response = load(authoring["validated_aliases"]["path"])
    treatment = build_alias_treatment(
        readiness["origin"]["path"], readiness["source_root"], response,
        expected_revision=readiness["source_revision"],
        registered_names=readiness["registered_names"])
    output = Path(output).expanduser().resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new SQL-alias candidate output directory")
    with ownership(output):
        sources = []
        for relative, row in sorted(treatment["files"].items()):
            source = Path(readiness["source_root"]) / relative
            candidate = output / "source" / relative
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(row["content"])
            if bind(source)["sha256"] != row["original_sha256"] \
                    or bind(candidate)["sha256"] != row["treated_sha256"]:
                raise ValueError("SQL-alias candidate source hash mismatch")
            sources.append({"path": relative, "baseline": bind(source),
                            "candidate": bind(candidate)})
        candidate_record = seal_record({
            "schema": CANDIDATE_SCHEMA, "status": "unvalidated",
            "source_root": readiness["source_root"],
            "source_revision": readiness["source_revision"],
            "aliases": treatment["aliases"], "proofs": treatment["proofs"],
            "sources": sources, "requires_native_build": True,
            "requires_paired_execution_validation": True,
            "provider_calls": authoring["provider_calls"],
            "installation_performed": False,
            "artifacts": [bind(readiness_path), bind(authoring_path),
                          *[row["baseline"] for row in sources],
                          *[row["candidate"] for row in sources]],
        })
        atomic_json(output / "CANDIDATE.json", candidate_record)
    return {"candidate": str(output / "CANDIDATE.json"),
            "aliases": len(treatment["aliases"]), "status": "unvalidated"}
