"""Paired development controls for pre-attributed source-message hints.

The authoring model is not called here.  Four distinct programs run against the
unchanged baseline and the candidate source: the original trigger, the model's
corrected program, an independent valid use, and a nearby different failure.
"""

from pathlib import Path

from .ablation import bind, bytes_sha256, digest, load, seal_record, verify_artifact
from .execution import atomic_json, invoke, ownership
from .native_hints import (PROTOCOL, ROLES, _check_pair, _payload,
                           _validation_inputs)
from .source_hint_authoring import _replacement, _suffix


SCHEMA = "aideal.source_hint_control_validation.v1"


def _open_proposal(path):
    path = Path(path).resolve(strict=True)
    value = load(path)
    if (value.get("schema_version") != 2 or value.get("status") != "unvalidated"
            or value.get("patch_protocol") !=
            "pre_attributed_message_expression_suffix_v1"
            or value.get("sha256") != digest(
                {k: v for k, v in value.items() if k != "sha256"})
            or not value.get("hints")
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Changed or unsupported source-hint authoring proposal")
    hints = {row["evidence_id"]: row for row in value["hints"]}
    if len(hints) != len(value["hints"]):
        raise ValueError("Duplicate source-hint evidence ID")
    for source in value["sources"]:
        baseline = Path(source["baseline"]["path"]).read_text()
        candidate = Path(source["candidate"]["path"]).read_text()
        edits = source.get("edits")
        if (not isinstance(edits, list) or not edits
                or source.get("changed_spans") != [row.get("changed_span") for row in edits]
                or source.get("candidate_sha256") != bytes_sha256(candidate.encode())
                or source.get("source_bytes_outside_message_spans_unchanged") is not True):
            raise ValueError("Candidate source lacks exact message-edit evidence")
        expected = baseline
        previous = len(baseline)
        for edit in reversed(edits):
            hint = hints.get(edit.get("evidence_id"))
            span = edit.get("changed_span")
            if (hint is None or not isinstance(span, list) or len(span) != 2
                    or any(type(item) is not int for item in span)
                    or not 0 <= span[0] < span[1] <= previous):
                raise ValueError("Invalid or overlapping candidate message span")
            expression = baseline[span[0]:span[1]]
            replacement = _replacement(
                {"message_expression": expression,
                 "message_kind": hint["message_kind"]},
                _suffix(hint["requirement_id"], hint["action"]))
            if edit.get("replacement") != replacement:
                raise ValueError("Candidate replacement was not locally reconstructed")
            expected = expected[:span[0]] + replacement + expected[span[1]:]
            previous = span[0]
        if expected != candidate:
            raise ValueError("Candidate source changes bytes outside message spans")
    return path, value


def validate_source_hint_controls(proposal_path, plan_path, output):
    """Execute and record all eight baseline/candidate control processes."""
    proposal_path, proposal = _open_proposal(proposal_path)
    plan_path = Path(plan_path).resolve(strict=True)
    plan = load(plan_path)
    output = Path(output).resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new source-hint validation output directory")
    refs, requests = _validation_inputs(proposal, plan)
    refs += [bind(proposal_path), *proposal["artifacts"], bind(plan_path),
             bind(Path(__file__))]
    records, payloads = [], {}
    with ownership(output):
        for hint, role, variant, request in requests:
            directory = output / hint["evidence_id"] / role / variant
            process = invoke(plan["adapter"]["command"], request, directory,
                             plan["adapter"]["timeout_s"], checker=True)
            payloads[(hint["evidence_id"], role, variant)] = _payload(process, request)
            record = {
                "case_id": hint["evidence_id"], "role": role,
                "variant": variant, "request": bind(directory / "request.json"),
                "process": bind(directory / "process.json"),
                "stdout": bind(directory / "stdout.txt"),
                "stderr": bind(directory / "stderr.txt"),
            }
            records.append(record)
            refs.extend(record[key] for key in ("request", "process", "stdout", "stderr"))
        checks = [{
            "case_id": hint["evidence_id"], "role": role,
            "valid": bool(_check_pair(
                hint, role,
                payloads[(hint["evidence_id"], role, "baseline")],
                payloads[(hint["evidence_id"], role, "candidate")]))}
            for hint in proposal["hints"] for role in ROLES]
        if not all(verify_artifact(ref) for ref in refs):
            raise ValueError("Development inputs changed during paired controls")
        result = seal_record({
            "schema": SCHEMA, "protocol": PROTOCOL,
            "status": "validated" if all(row["valid"] for row in checks) else "rejected",
            "proposal": bind(proposal_path), "plan": bind(plan_path),
            "checks": checks, "records": records,
            "provider_calls": 0, "installation_performed": False,
            "artifacts": list({ref["path"]: ref for ref in refs}.values()),
        })
        atomic_json(output / "validation.json", result)
    return {"validation": str(output / "validation.json"),
            "status": result["status"], "provider_calls": 0}


def verify_source_hint_controls(path):
    """Replay the saved control verdicts and candidate reconstruction."""
    path = Path(path).resolve(strict=True)
    result = load(path)
    if (result.get("schema") != SCHEMA or result.get("status") != "validated"
            or result.get("protocol") != PROTOCOL
            or result.get("provider_calls") != 0
            or result.get("installation_performed") is not False
            or result.get("sha256") != digest(
                {k: v for k, v in result.items() if k != "sha256"})
            or not all(verify_artifact(ref) for ref in result.get("artifacts", []))):
        raise ValueError("Source-hint controls are absent, changed, or not validated")
    _, proposal = _open_proposal(result["proposal"]["path"])
    plan = load(result["plan"]["path"])
    _, requests = _validation_inputs(proposal, plan)
    expected = {(hint["evidence_id"], role, variant): (hint, request)
                for hint, role, variant, request in requests}
    payloads = {}
    for row in result["records"]:
        key = row["case_id"], row["role"], row["variant"]
        if key not in expected or key in payloads \
                or load(row["request"]["path"]) != expected[key][1]:
            raise ValueError("Missing or changed paired-control request")
        payloads[key] = _payload(load(row["process"]["path"]), expected[key][1])
    if set(payloads) != set(expected):
        raise ValueError("Paired-control evidence is incomplete")
    checks = [{
        "case_id": hint["evidence_id"], "role": role,
        "valid": bool(_check_pair(
            hint, role, payloads[(hint["evidence_id"], role, "baseline")],
            payloads[(hint["evidence_id"], role, "candidate")]))}
        for hint in proposal["hints"] for role in ROLES]
    if checks != result["checks"] or not all(row["valid"] for row in checks):
        raise ValueError("Paired controls do not establish the saved verdict")
    return proposal
