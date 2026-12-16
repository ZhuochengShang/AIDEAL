#!/usr/bin/env python3
"""Bind completed SedonaDB Original/D1 R0 programs as development controls."""
from __future__ import annotations

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import re
import textwrap

from workflow.ablation import bind, digest, load, seal_record, verify_artifact
from scripts.sedonadb.freeze_treatment_conditions import selected_ids


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def artifact(path: Path) -> dict:
    path = path.resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Development evidence must be a regular file")
    return bind(path)


def readiness_case_map(path: Path | None) -> tuple[dict[str, str], list[dict]]:
    if path is None:
        return {}, []
    path = path.resolve(strict=True)
    value = load(path)
    if (value.get("schema") != "aideal.source_hint_authoring.v1"
            or value.get("status") != "ready_for_human_review_before_provider"
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Changed or unsupported source-hint readiness record")
    mapping = {}
    for case in value["candidates"]:
        program = str(Path(case["evidence"]["executed_program"]["path"]).resolve(strict=True))
        if program in mapping:
            raise ValueError("Hint readiness repeats an executed program")
        mapping[program] = case["case_id"]
    return mapping, [artifact(path), *value["artifacts"]]


def parse_result_argument(text: str) -> tuple[str, Path]:
    if "=" not in text:
        raise ValueError("Use --result original=/path/result.json")
    condition, filename = text.split("=", 1)
    if condition not in {"original", "generated_readme"}:
        raise ValueError("Development result condition must be original or generated_readme")
    return condition, Path(filename).resolve(strict=True)


def native_error(stderr: str) -> tuple[str, str]:
    matches = re.findall(r"sedonadb\._lib\.SedonaError:\s*([^\n]+)", stderr)
    return ("sedonadb._lib.SedonaError", matches[-1].strip()) if matches else ("", "")


def executed_snippet(path: Path) -> str:
    text = path.read_text()
    start, end = "# TODO API_TEST_START", "# TODO API_TEST_END"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("Executed development program lacks one audience-code region")
    return textwrap.dedent(text.split(start, 1)[1].split(end, 1)[0]).strip()


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--result", action="append", required=True,
                        help="condition=/absolute/path/result.json")
    parser.add_argument("--hint-readiness", type=Path)
    parser.add_argument("--split-manifest", type=Path, required=True,
                        help="Reviewed designation of these exact results as development evidence")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new development-ledger output directory")
    output.mkdir(parents=True)
    split_path = args.split_manifest.resolve(strict=True)
    split = load(split_path)
    result_arguments = list(map(parse_result_argument, args.result))
    if (split.get("schema") != "aideal.sedonadb_development_split.v1"
            or split.get("status") != "reviewed"
            or split.get("held_out_evidence_included") is not False
            or split.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or split.get("causal_scope") != "adaptive_same_bank"
            or split.get("fresh_evaluation_required") is not True
            or not split.get("human_decision_reference")
            or not verify_artifact(split.get("selected_manifest", {}))
            or split.get("sha256") != digest(
                {key: item for key, item in split.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in split.get("results", []))
            or {(ref["path"], ref["sha256"]) for ref in split["results"]}
            != {(str(path), artifact(path)["sha256"]) for _, path in result_arguments}):
        raise ValueError("Exact Original/D1 results lack a reviewed development split")
    selected_ref = split["selected_manifest"]
    bank = set(selected_ids(Path(selected_ref["path"])))
    case_map, readiness_refs = readiness_case_map(args.hint_readiness)
    records, top_artifacts = [], [*readiness_refs, artifact(split_path)]
    seen = set()
    for condition, result_path in result_arguments:
        result = load(result_path)
        permitted_doc_sources = {
            "original": {"original"},
            "generated_readme": {"aideal", "generated_readme", "README only"},
        }
        if (result.get("doc_source") not in permitted_doc_sources[condition]
                or not isinstance(result.get("details"), dict)
                or set(result["details"]) != bank):
            raise ValueError("Unsupported SedonaDB native R0 result")
        top_artifacts.append(artifact(result_path))
        for api_id, detail in sorted(result["details"].items()):
            if (not api_id.startswith("sql:") or detail.get("status") not in {"pass", "fail"}
                    or (condition, api_id) in seen):
                raise ValueError("Result has duplicate or unsupported SQL detail")
            seen.add((condition, api_id))
            execution_root = Path(detail["scala_file"]).resolve(strict=True).parent
            attempts = sorted(execution_root.glob("attempt_*/ApiTest.py"))
            if len(attempts) != 1:
                raise ValueError("Development ledger requires one native R0 attempt per target")
            program = attempts[0]
            attempt = program.parent
            required = {name: attempt / name for name in (
                "execution.json", "provider.json", "request.json", "response.txt",
                "stdout.txt", "stderr.txt")}
            refs = {name: artifact(path) for name, path in required.items()}
            program_ref = artifact(program)
            target_ref = artifact(execution_root / "requested_target.json")
            code = detail.get("code", "").strip()
            normalize = lambda text: "\n".join(line.rstrip() for line in text.splitlines()).strip()
            executed = normalize(executed_snippet(program))
            code = normalize(code)
            # Older result summaries cap the saved code field, so accept only an
            # exact prefix of the independently bound executed snippet.
            if not code or not executed.startswith(code):
                raise ValueError(
                    "Saved detail code differs from the executed R0 program: "
                    + condition + "/" + api_id)
            stderr = required["stderr.txt"].read_text()
            error_type, message = native_error(stderr)
            status = detail["status"]
            process = seal_record({
                "schema": "aideal.sedonadb_development_execution.v1",
                "status": status,
                "payload": {"error_type": error_type, "error_message": message},
                "program": program_ref, "artifacts": [program_ref, *refs.values()],
            })
            process_path = output / "processes" / condition / (api_id.removeprefix("sql:") + ".json")
            atomic_json(process_path, process)
            case_id = case_map.get(str(program), f"{condition}:{api_id}")
            records.append({
                "case_id": case_id, "condition": condition, "api_id": api_id,
                "status": status,
                "failure_stage": ("runtime" if status == "fail" and error_type
                                  else "other" if status == "fail" else None),
                "program": program_ref, "process": artifact(process_path),
                "requested_target": target_ref,
            })
    if not records:
        raise ValueError("Development ledger has no execution records")
    passing = [row for row in records if row["status"] == "pass"]
    smoke = next((row for row in passing if row["api_id"].casefold() == "sql:st_area"),
                 passing[0] if passing else None)
    if smoke is None:
        raise ValueError("Development ledger needs one passing native command smoke")
    ledger = seal_record({
        "schema": "aideal.sedonadb_development_execution_ledger.v1",
        "split": "development", "held_out_evidence_included": False,
        "evidence_relation": "adaptive_same_api_bank_prior_r0",
        "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
        "records": records,
        "split_manifest": artifact(split_path),
        "selected_manifest": selected_ref,
        "coverage": {condition: len(bank) for condition, _ in result_arguments},
        "runtime_smoke": {"api_id": smoke["api_id"],
                          "program": smoke["program"],
                          "requested_target": smoke["requested_target"]},
        "source_results": [artifact(path) for _, path in result_arguments],
        "artifacts": list({ref["path"]: ref for ref in top_artifacts}.values()),
        "provider_calls": 0, "evaluation_trials": 0,
    })
    atomic_json(output / "LEDGER.json", ledger)
    counts = {"pass": sum(row["status"] == "pass" for row in records),
              "runtime_fail": sum(row["failure_stage"] == "runtime" for row in records),
              "other_fail": sum(row["failure_stage"] == "other" for row in records)}
    print(json.dumps({"ledger": str(output / "LEDGER.json"), "counts": counts}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
