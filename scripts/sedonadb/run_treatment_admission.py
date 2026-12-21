#!/usr/bin/env python3
"""Complete SedonaDB treatment development after authoring receipts exist.

This cluster driver makes no provider calls.  It waits for the already launched
alias and hint authoring receipts, verifies and renders their source candidates,
derives every control from bound development evidence, builds isolated native
runtimes, runs the controls required by each available factor, and emits
``RUNTIMES.json``.  An authoring result with no aliases does not block a hint-only
package, and a result with no supported hints does not block an alias-only
package.  Combined runtimes are built only when both factors exist.
It never starts an evaluation condition.
"""
from __future__ import annotations

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from workflow.ablation import bind, bytes_sha256, digest, load, seal_record, verify_artifact
from workflow.execution import atomic_json, ownership
from workflow.source_hint_authoring import prepare_source_hint_candidate
from workflow.source_hint_controls import _open_proposal, validate_source_hint_controls
from workflow.sql_aliases import prepare_alias_candidate
from scripts.sedonadb.build_treatment_runtimes import bind as bind_runtime_file
from scripts.sedonadb.validate_alias_runtimes import open_build
from scripts.sedonadb.prepare_treatment_controls import prepare_alias, prepare_hints


def wait_for_json(path: Path, deadline: float, poll_s: int) -> dict:
    """Wait for one complete, stable JSON file without reading partial writes."""
    last = None
    while time.monotonic() < deadline:
        try:
            data = path.resolve(strict=True).read_bytes()
            value = json.loads(data)
        except (FileNotFoundError, json.JSONDecodeError, UnicodeError):
            time.sleep(poll_s)
            continue
        current = bytes_sha256(data)
        if current == last:
            return value
        last = current
        time.sleep(poll_s)
    raise TimeoutError("Timed out waiting for authoring receipt: " + str(path))


def run(argv, output: Path, *, timeout=21600) -> dict:
    started = time.monotonic()
    environment = dict(os.environ)
    repository = str(Path(__file__).resolve().parents[2])
    environment["PYTHONPATH"] = os.pathsep.join(
        [repository, environment.get("PYTHONPATH", "")]).rstrip(os.pathsep)
    completed = subprocess.run([str(item) for item in argv], text=True,
                               capture_output=True, timeout=timeout, check=False,
                               env=environment)
    result = {"argv": [str(item) for item in argv],
              "returncode": completed.returncode, "stdout": completed.stdout,
              "stderr": completed.stderr, "seconds": time.monotonic() - started}
    atomic_json(output, result)
    if completed.returncode:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


def combine_hint_proposals(paths: list[Path], output: Path) -> Path:
    """Combine disjoint, individually verified message-only hint candidates."""
    proposals = []
    for path in paths:
        _, value = _open_proposal(path.resolve(strict=True))
        proposals.append((path.resolve(strict=True), value))
    if not proposals:
        raise ValueError("No supported source-hint candidate was produced")
    roots = {value["source_root"] for _, value in proposals}
    revisions = {value["source_revision"] for _, value in proposals}
    if len(roots) != 1 or len(revisions) != 1:
        raise ValueError("Hint candidates belong to different source revisions")
    hints, unsupported, sources = [], [], {}
    artifacts = []
    for path, proposal in proposals:
        artifacts.extend([bind(path), *proposal["artifacts"]])
        unsupported.extend(proposal.get("unsupported", []))
        for hint in proposal["hints"]:
            if hint["evidence_id"] in {row["evidence_id"] for row in hints}:
                raise ValueError("Hint candidates repeat a development case")
            hints.append(hint)
        for row in proposal["sources"]:
            target = sources.setdefault(row["path"], {
                "baseline": row["baseline"], "edits": []})
            if target["baseline"] != row["baseline"]:
                raise ValueError("Hint candidates disagree on baseline source bytes")
            target["edits"].extend(row["edits"])
    with ownership(output):
        combined_sources = []
        for relative, row in sorted(sources.items()):
            baseline = Path(row["baseline"]["path"]).read_text()
            edits = sorted(row["edits"], key=lambda item: item["changed_span"])
            for left, right in zip(edits, edits[1:]):
                if left["changed_span"][1] > right["changed_span"][0]:
                    raise ValueError("Hint candidates contain overlapping message edits")
            edited = baseline
            for edit in reversed(edits):
                start, end = edit["changed_span"]
                edited = edited[:start] + edit["replacement"] + edited[end:]
            candidate = output / "source" / relative
            candidate.parent.mkdir(parents=True, exist_ok=True)
            candidate.write_text(edited)
            source = {
                "path": relative, "baseline": row["baseline"],
                "candidate": bind(candidate),
                "candidate_sha256": bytes_sha256(edited.encode()),
                "changed_spans": [edit["changed_span"] for edit in edits],
                "edits": edits,
                "source_bytes_outside_message_spans_unchanged": True,
            }
            combined_sources.append(source)
            artifacts.append(source["candidate"])
        result = seal_record({
            "schema_version": 2, "status": "unvalidated",
            "delivery": "native_exception_message",
            "patch_protocol": "pre_attributed_message_expression_suffix_v1",
            "source_root": roots.pop(), "source_revision": revisions.pop(),
            "hints": hints, "sources": combined_sources,
            "unsupported": unsupported,
            "required_later_controls": ["trigger", "corrected", "valid", "nearby_negative"],
            "source_modified": False, "installation_performed": False,
            "artifacts": list({ref["path"]: ref for ref in artifacts}.values()),
        })
        atomic_json(output / "proposal.json", result)
    _open_proposal(output / "proposal.json")
    return output / "proposal.json"


def stop_receipt(root: Path, reason: str, refs: list[dict]) -> int:
    receipt = seal_record({
        "schema": "aideal.sedonadb_treatment_admission_stop.v1",
        "status": "stopped_without_evaluation", "reason": reason,
        "provider_calls_by_this_driver": 0, "evaluation_trials": 0,
        "artifacts": refs,
    })
    atomic_json(root / "STOPPED.json", receipt)
    print(json.dumps(receipt, indent=2, sort_keys=True))
    return 2


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--alias-readiness", type=Path, required=True)
    parser.add_argument("--alias-authoring", type=Path, required=True)
    parser.add_argument("--hint-readiness", type=Path, required=True)
    parser.add_argument("--hint-authoring", type=Path, action="append", required=True)
    parser.add_argument("--development-ledger", type=Path)
    parser.add_argument("--development-split", type=Path,
                        help="Reviewed split manifest required when building the ledger")
    parser.add_argument("--original-result", type=Path)
    parser.add_argument("--generated-result", type=Path)
    parser.add_argument("--baseline-source", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--selected-manifest", type=Path, required=True)
    parser.add_argument("--maturin", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--expected-registry", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--wait-seconds", type=int, default=86400)
    parser.add_argument("--poll-seconds", type=int, default=10)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new treatment-admission driver output directory")
    output.mkdir(parents=True)
    root = Path(__file__).resolve().parents[2]
    scripts = root / "scripts/sedonadb"
    if args.development_ledger:
        ledger_path = args.development_ledger.resolve(strict=True)
    else:
        if args.original_result is None:
            parser.error("supply --development-ledger or --original-result")
        if args.development_split is None:
            parser.error("--original-result requires --development-split")
        ledger_root = output / "development-ledger"
        ledger_argv = [
            args.python, scripts / "build_development_ledger.py",
            "--result", "original=" + str(args.original_result),
            "--hint-readiness", args.hint_readiness,
            "--split-manifest", args.development_split,
            "--output", ledger_root,
        ]
        if args.generated_result:
            ledger_argv.extend(["--result", "generated_readme=" + str(args.generated_result)])
        run(ledger_argv, output / "steps/00-development-ledger.json")
        ledger_path = ledger_root / "LEDGER.json"
    deadline = time.monotonic() + args.wait_seconds
    alias_result = wait_for_json(args.alias_authoring, deadline, args.poll_seconds)
    hint_results = [wait_for_json(path, deadline, args.poll_seconds)
                    for path in args.hint_authoring]
    waited = {
        "alias": bind(args.alias_authoring.resolve(strict=True)),
        "hints": [bind(path.resolve(strict=True)) for path in args.hint_authoring],
        "provider_calls_by_this_driver": 0,
    }
    atomic_json(output / "AUTHORING_RECEIPTS.json", waited)
    alias_available = alias_result.get("status") == "response_validated_source_unchanged"
    if alias_result.get("status") not in {
            "response_validated_source_unchanged", "validated_no_alias_proposed"}:
        return stop_receipt(output, "alias_authoring_not_usable", [waited["alias"]])
    alias_candidate = None
    if alias_available:
        alias_candidate_root = output / "candidates/alias"
        prepare_alias_candidate(args.alias_readiness, args.alias_authoring,
                                alias_candidate_root)
        alias_candidate = alias_candidate_root / "CANDIDATE.json"

    hint_candidates = []
    for number, (path, result) in enumerate(zip(args.hint_authoring, hint_results), 1):
        if result.get("status") not in {
                "response_validated_source_unchanged", "validated_no_supported_proposals"}:
            return stop_receipt(output, "hint_authoring_not_usable",
                                [bind(path.resolve(strict=True))])
        candidate_root = output / f"candidates/hint-{number:02d}"
        prepared = prepare_source_hint_candidate(
            args.hint_readiness, path, candidate_root)
        proposal = candidate_root / "proposal.json"
        if prepared["hint_count"]:
            hint_candidates.append(proposal)
    hint_available = bool(hint_candidates)
    hint_proposal = (combine_hint_proposals(
        hint_candidates, output / "candidates/hint-combined")
                     if hint_available else None)
    if not alias_available and not hint_available:
        return stop_receipt(output, "authors_proposed_no_treatment_factor",
                            [waited["alias"], *waited["hints"]])
    factor_status = seal_record({
        "schema": "aideal.sedonadb_treatment_factor_status.v1",
        "status": "ready_for_native_validation",
        "available_factors": [name for name, available in
                              (("alias", alias_available), ("hint", hint_available))
                              if available],
        "alias_authoring": waited["alias"], "hint_authoring": waited["hints"],
        "empty_factor_policy": "continue_unrelated_arms",
        "provider_calls_by_this_driver": 0, "evaluation_trials": 0,
    })
    atomic_json(output / "FACTOR_STATUS.json", factor_status)

    controls_root = output / "controls"
    controls_root.mkdir()
    alias_plan = None
    if alias_available:
        alias_controls = controls_root / "alias"
        alias_controls.mkdir()
        alias_plan = Path(prepare_alias(alias_candidate, ledger_path,
                                        alias_controls)["alias_plan"])
    independent = None
    if hint_available:
        hint_controls = controls_root / "hint"
        hint_controls.mkdir()
        independent = Path(prepare_hints(hint_proposal, ledger_path,
                                         hint_controls)["hint_controls"])

    build_root = output / "build"
    build_argv = [
        args.python, scripts / "build_treatment_runtimes.py",
        "--baseline-source", args.baseline_source,
        "--source-revision", args.source_revision,
        "--maturin", args.maturin, "--python", args.python,
        "--preflight", scripts / "preflight.py",
        "--expected-registry", args.expected_registry,
        "--runtime-helper", scripts / "run_snippet.py",
        "--runtime-launcher", scripts / "treatment_runtime_launcher.py",
        "--output", build_root,
    ]
    if alias_available:
        build_argv.extend(["--alias-candidate", alias_candidate])
    if hint_available:
        build_argv.extend(["--hint-proposal", hint_proposal])
    run(build_argv, output / "steps/01-build.json")
    return validate_built_treatments(
        build_root / "BUILD.json", args.python, alias_plan, independent,
        ledger_path, args.selected_manifest, output)


def validate_built_treatments(build: Path, python: Path, alias_plan: Path | None,
                              independent: Path | None, ledger_path: Path,
                              selected_manifest: Path, output: Path) -> int:
    """Run the same admission checks for freshly built and resumed sealed wheels."""
    scripts = Path(__file__).resolve().parent
    build_record = open_build(build)
    alias_available = "alias" in build_record["available_factors"]
    hint_available = "hint" in build_record["available_factors"]
    if alias_available != bool(alias_plan) or hint_available != bool(independent):
        raise ValueError("Control plans must cover exactly the built treatment factors")
    alias_candidate = Path(build_record["alias_candidate"]["path"]) if alias_available else None
    hint_proposal = Path(build_record["hint_proposal"]["path"]) if hint_available else None
    alias_validation_root = None
    if alias_available:
        alias_validation_root = output / "validation/alias"
        run([
            python, scripts / "validate_alias_runtimes.py",
            "--build", build, "--alias-candidate", alias_candidate,
            "--plan", alias_plan, "--python", python,
            "--worker", scripts / "alias_control_worker.py",
            "--output", alias_validation_root,
        ], output / "steps/02-alias-validation.json")

    hint_validation_root = None
    combined_validation_root = None
    if hint_available:
        hint_plans_root = output / "controls/hint-plans"
        run([
            python, scripts / "prepare_hint_controls.py",
            "--build", build, "--proposal", hint_proposal,
            "--independent-controls", independent,
            "--python", python,
            "--adapter", scripts / "treatment_control_adapter.py",
            "--runtime-helper", scripts / "sedona_runtime.py",
            "--scaffold", scripts / "treatment_control_scaffold.py",
            "--output", hint_plans_root,
        ], output / "steps/03-hint-plans.json")
        hint_validation_root = output / "validation/hint"
        validate_source_hint_controls(
            hint_proposal, hint_plans_root / "hint-plan.json", hint_validation_root)
        validations = {"hint": bind(hint_validation_root / "validation.json")}
        if alias_available:
            combined_validation_root = output / "validation/combined-hint"
            validate_source_hint_controls(
                hint_proposal, hint_plans_root / "combined-plan.json",
                combined_validation_root)
            validations["combined"] = bind(
                combined_validation_root / "validation.json")
        atomic_json(output / "steps/04-hint-validations.json", {
            **validations, "provider_calls": 0, "evaluation_trials": 0,
        })

    admission_root = output / "admission"
    admission_argv = [
        python, scripts / "admit_treatment_runtimes.py",
        "--build", build, "--selected-manifest", selected_manifest,
        "--development-ledger", ledger_path,
        "--output", admission_root,
    ]
    if alias_available:
        admission_argv.extend([
            "--alias-candidate", alias_candidate,
            "--alias-validation", alias_validation_root / "VALIDATION.json",
        ])
    if hint_available:
        admission_argv.extend([
            "--hint-proposal", hint_proposal,
            "--hint-validation", hint_validation_root / "validation.json",
        ])
    if combined_validation_root:
        admission_argv.extend([
            "--combined-hint-validation",
            combined_validation_root / "validation.json",
        ])
    run(admission_argv, output / "steps/05-admission.json")
    final = seal_record({
        "schema": "aideal.sedonadb_treatment_admission_driver.v1",
        "status": "validated_not_evaluated",
        "runtimes": bind_runtime_file(admission_root / "RUNTIMES.json"),
        "available_factors": build_record["available_factors"],
        "alias_candidate": (bind(alias_candidate) if alias_candidate else None),
        "hint_proposal": (bind(hint_proposal) if hint_proposal else None),
        "provider_calls_by_this_driver": 0, "evaluation_trials": 0,
    })
    atomic_json(output / "COMPLETE.json", final)
    print(json.dumps(final, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
