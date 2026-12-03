"""Offline salvage and current-source rebinding for native fix hints.

This module never calls a model, executes an audience task, patches a library, or
installs a treatment.  It answers a narrower question: can previously recorded
development evidence still support a source-embedded hint against the exact
current source revision?

Only a successful four-role native-hint validation is ready for installation
review.  A failure preview can make a case ready for authoring, and an
unvalidated proposal can make it ready for paired controls, but neither admits
an Error Hints evaluation condition.
"""

from collections import Counter
from pathlib import Path
import re

from .ablation import bind, digest, load, seal_record, verify_artifact
from .execution import atomic_json, ownership
from .native_hints import (_literal_site, _open as open_native_record,
                           patch_messages, verify_native_validation)
from .source_hint_development import _open as open_failure_preview
from .source_hints import _identity
from .treatment_versions import _run as git


SCHEMA = "aideal.source_hint_salvage.v1"
RECEIPT = "READINESS.json"


def _baseline(root, revision):
    """Verify a read-only pristine checkout, including repos with gitlinks.

    Treatment installation deliberately rejects submodules. Salvage does not
    install anything, so it may audit a repository containing pinned gitlinks;
    it still requires the exact top-level commit and an entirely clean status.
    """
    root = Path(root).resolve(strict=True)
    if (git(root, "rev-parse", "--show-toplevel") != str(root)
            or git(root, "rev-parse", "HEAD") != revision
            or git(root, "status", "--porcelain=v1", "--untracked-files=all")):
        raise ValueError("Salvage source is not the exact clean pinned Git revision")
    return root


def _paths(value, field):
    """Require a duplicate-free list of absolute, existing artifact paths."""
    paths = value.get(field)
    if not isinstance(paths, list) or any(not isinstance(p, str) for p in paths):
        raise ValueError(f"{field} must be a list of artifact paths")
    resolved = [Path(p).resolve(strict=True) for p in paths]
    if len(resolved) != len(set(resolved)) or any(not p.is_file() for p in resolved):
        raise ValueError(f"{field} contains a duplicate or non-file artifact")
    return resolved


def _manifest(path):
    """Read the exact offline-salvage schema and bind its pristine source."""
    path = Path(path).resolve(strict=True)
    value = load(path)
    required = {
        "schema_version", "library_id", "source_root", "source_revision",
        "failure_previews", "existing_native_proposals",
        "existing_native_validations", "evidence_artifacts",
    }
    if not isinstance(value, dict) or set(value) != required or value["schema_version"] != 1:
        raise ValueError("Expected source-hint salvage manifest schema_version 1")
    if (not isinstance(value["library_id"], str)
            or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", value["library_id"]) is None):
        raise ValueError("Unsafe library_id")
    if re.fullmatch(r"[0-9a-f]{40}", str(value["source_revision"])) is None:
        raise ValueError("source_revision must be an exact Git commit")
    root = _baseline(value["source_root"], value["source_revision"])
    groups = {field: _paths(value, field) for field in (
        "failure_previews", "existing_native_proposals",
        "existing_native_validations", "evidence_artifacts")}
    return path, value, root, groups


def _candidate(case, root):
    """Rebind one accepted failure to one existing literal exception path."""
    identifier = case.get("evidence_id")
    function_id = case.get("function_id")
    attribution = case.get("attribution")
    diagnostic = case.get("diagnostic")
    if (not isinstance(identifier, str) or not identifier
            or not isinstance(function_id, str)
            or not isinstance(attribution, dict)
            or attribution.get("function_id") != function_id
            or not isinstance(diagnostic, str)):
        raise ValueError("Failure case lacks an exact attributed function and diagnostic")
    error_line = attribution.get("error_line")
    original = attribution.get("original_message")
    if type(error_line) is not int or not isinstance(original, str) or original not in diagnostic:
        raise ValueError("Failure case lacks its observed existing exception message")
    relative, _, _ = _identity(function_id)
    source = (root / relative).resolve(strict=True)
    if not source.is_relative_to(root) or source.is_symlink():
        raise ValueError("Failure function escaped the pristine source checkout")
    _, _, actual = _literal_site(source.read_text(), relative, function_id, error_line)
    if actual != original:
        raise ValueError("Failure message differs from the current exception path")
    return {
        "evidence_id": identifier,
        "function_id": function_id,
        "error_line": error_line,
        "original_message": original,
        "source": bind(source),
        "source_quote_required": True,
        "violated_requirement_required": True,
    }


def _preview(path, root, revision):
    """Verify a development preview and retain only supported current-source cases."""
    value = open_failure_preview(path)
    if (Path(value.get("source_root", "")).resolve() != root
            or value.get("baseline_revision") != revision
            or value.get("split") != "development"
            or value.get("condition") != "original"):
        raise ValueError("Failure preview is not Original development evidence for this source")
    accepted, rejected = [], []
    for case in value.get("cases", []):
        try:
            accepted.append(_candidate(case, root))
        except (ValueError, SyntaxError) as exc:
            rejected.append({"evidence_id": case.get("evidence_id"), "reason": str(exc)})
    return value, accepted, rejected


def _check_proposal_value(value, root, cases, *, require_unvalidated):
    """Reconstruct one verified message-only proposal against current source."""
    if ((require_unvalidated and value.get("status") != "unvalidated")
            or value.get("delivery") != "native_exception_message"
            or Path(value.get("source_root", "")).resolve() != root):
        raise ValueError("Existing proposal is not a native-message proposal for this source")
    by_id = {case["evidence_id"]: case for case in cases}
    if len(by_id) != len(cases):
        raise ValueError("Current failure previews contain duplicate evidence IDs")
    for hint in value.get("hints", []):
        case = by_id.get(hint.get("evidence_id"))
        if (case is None or hint.get("function_id") != case["function_id"]
                or hint.get("error_line") != case["error_line"]
                or hint.get("original_message") != case["original_message"]
                or not isinstance(hint.get("source_quote"), str)
                or not hint["source_quote"].strip()
                or not isinstance(hint.get("requirement_id"), str)
                or not isinstance(hint.get("action"), str) or not hint["action"].strip()):
            raise ValueError("Proposal does not identify the current failing function and requirement")
    for source in value.get("sources", []):
        relative = source.get("path")
        baseline = (root / str(relative)).resolve(strict=True)
        if (not baseline.is_relative_to(root) or source.get("baseline") != bind(baseline)):
            raise ValueError("Proposal baseline is not the current source file")
        hints = [h for h in value["hints"] if _identity(h["function_id"])[0] == relative]
        reconstructed = patch_messages(baseline.read_text(), relative, hints).encode()
        if reconstructed != Path(source["candidate"]["path"]).read_bytes():
            raise ValueError("Proposal changes more than its existing exception messages")
    return value


def _proposal(path, root, cases):
    """Open and rebind an unvalidated message-only proposal."""
    return _check_proposal_value(open_native_record(path), root, cases,
                                 require_unvalidated=True)


def _record_from_validation(path, root, cases):
    """Replay the paired controls and then rebind their proposal to current failures."""
    return _check_proposal_value(verify_native_validation(path), root, cases,
                                 require_unvalidated=False)


def _audit(manifest_path):
    """Compute a deterministic readiness record without calls, execution, or writes."""
    manifest_path, manifest, root, groups = _manifest(manifest_path)
    artifacts = [bind(manifest_path), bind(Path(__file__)),
                 bind(Path(__file__).with_name("native_hints.py"))]
    artifacts += [bind(path) for paths in groups.values() for path in paths]
    candidates, rejected, preview_summaries = [], [], []
    for path in groups["failure_previews"]:
        value, accepted, omitted = _preview(path, root, manifest["source_revision"])
        candidates.extend(accepted)
        rejected.extend(omitted)
        preview_summaries.append({
            "preview": bind(path), "accepted_cases": len(accepted),
            "rejected_cases": len(omitted), "recorded_skips": len(value.get("skipped", [])),
            "recorded_skip_reasons": dict(sorted(Counter(
                row.get("reason", "unspecified") for row in value.get("skipped", [])).items())),
        })
    if len({c["evidence_id"] for c in candidates}) != len(candidates):
        raise ValueError("Failure previews overlap on evidence_id")
    proposals, proposal_errors = [], []
    for path in groups["existing_native_proposals"]:
        try:
            value = _proposal(path, root, candidates)
            proposals.append({"proposal": bind(path), "hints": len(value.get("hints", []))})
        except (ValueError, SyntaxError) as exc:
            proposal_errors.append({"proposal": bind(path), "reason": str(exc)})
    validations, validation_errors, validated_hints = [], [], 0
    for path in groups["existing_native_validations"]:
        try:
            value = _record_from_validation(path, root, candidates)
            count = len(value.get("hints", []))
            validated_hints += count
            validations.append({"validation": bind(path), "hints": count})
        except (ValueError, SyntaxError) as exc:
            validation_errors.append({"validation": bind(path), "reason": str(exc)})
    blockers = []
    if not groups["failure_previews"]:
        blockers.append("no_verified_current_failure_preview")
    elif not candidates:
        blockers.append("no_current_failure_at_supported_existing_exception_path")
    if candidates and not proposals and not validations:
        blockers.append("no_current_source_native_hint_proposal")
    if proposals and not validations:
        blockers.append("paired_trigger_corrected_valid_and_different_error_controls_missing")
    if proposal_errors:
        blockers.append("existing_proposal_failed_current_source_rebinding")
    if validation_errors:
        blockers.append("existing_validation_failed_replay_or_current_source_rebinding")
    if validated_hints:
        status, next_stage = "validated_ready_for_installation_review", "human_review_then_separate_installation"
    elif proposals:
        status, next_stage = "blocked", "run_offline_paired_controls"
    elif candidates:
        status, next_stage = "blocked", "author_requirement_grounded_proposal"
    else:
        status, next_stage = "blocked", "collect_current_development_failure_at_supported_exception_path"
    artifacts = list({ref["path"]: ref for ref in artifacts}.values())
    if not all(verify_artifact(ref) for ref in artifacts):
        raise ValueError("Salvage input changed during audit")
    return seal_record({
        "schema": SCHEMA,
        "manifest": bind(manifest_path),
        "library_id": manifest["library_id"],
        "status": status,
        "next_stage": next_stage,
        "source_root": str(root),
        "source_revision": manifest["source_revision"],
        "provider_calls": 0,
        "library_executions": 0,
        "source_modified": False,
        "installation_performed": False,
        "evaluation_performed": False,
        "evaluation_admitted": bool(validated_hints),
        "counts": {
            "supported_current_failures": len(candidates),
            "rejected_preview_cases": len(rejected),
            "rebound_proposals": len(proposals),
            "rebound_validations": len(validations),
            "validated_hints": validated_hints,
        },
        "failure_previews": preview_summaries,
        "supplemental_evidence": [bind(path) for path in groups["evidence_artifacts"]],
        "candidates": candidates,
        "rejected_cases": rejected,
        "proposals": proposals,
        "proposal_errors": proposal_errors,
        "validations": validations,
        "validation_errors": validation_errors,
        "blockers": blockers,
        "required_controls": ["trigger", "corrected", "valid", "nearby_negative"],
        "artifacts": artifacts,
    })


def prepare_source_hint_salvage(manifest_path, output):
    """Write one immutable offline readiness receipt for a fresh package."""
    output = Path(output).resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new source-hint salvage output directory")
    record = _audit(manifest_path)
    with ownership(output):
        atomic_json(output / RECEIPT, record)
    return {"receipt": str(output / RECEIPT), "status": record["status"],
            "provider_calls": 0, "evaluation_admitted": record["evaluation_admitted"]}


def verify_source_hint_salvage(path):
    """Recompute a saved receipt from its bound manifest and current artifacts."""
    path = Path(path).resolve(strict=True)
    record = load(path)
    if (record.get("schema") != SCHEMA
            or record.get("sha256") != digest({k: v for k, v in record.items() if k != "sha256"})
            or record.get("provider_calls") != 0
            or record.get("library_executions") != 0
            or record.get("source_modified") is not False
            or not all(verify_artifact(ref) for ref in record.get("artifacts", []))):
        raise ValueError("Changed or unsafe source-hint salvage receipt")
    manifest = record.get("manifest")
    if (not isinstance(manifest, dict) or not verify_artifact(manifest)
            or _audit(manifest["path"]) != record):
        raise ValueError("Source-hint salvage receipt does not replay")
    return record
