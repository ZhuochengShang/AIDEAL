#!/usr/bin/env python3
"""Derive SedonaDB alias/hint controls from bound development executions.

The input ledger must contain Original/D1 *development* evidence only.  This
script does not accept hand-written SQL templates or unbound code strings.  It
extracts controls from the exact saved programs and process records, and fails
when an alias or hint lacks a passing, failing, or nearby-negative example.
"""
from __future__ import annotations

from argparse import ArgumentParser
import ast
import json
import os
from pathlib import Path
import re

from workflow.ablation import bind, digest, load, verify_artifact


TOKEN = re.compile(
    r"'(?:''|[^'])*'|--[^\n]*|/\*[\s\S]*?\*/|\"(?:\"\"|[^\"])*\"|"
    r"[A-Za-z_][A-Za-z_0-9]*|[^\s]", re.M)


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def open_ledger(path: Path) -> tuple[Path, dict]:
    path = path.resolve(strict=True)
    value = load(path)
    if (value.get("schema") != "aideal.sedonadb_development_execution_ledger.v1"
            or value.get("split") != "development"
            or value.get("held_out_evidence_included") is not False
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))
            or not isinstance(value.get("records"), list)
            or not value["records"]):
        raise ValueError("Use an explicit development-only SedonaDB execution ledger")
    for row in value["records"]:
        if (row.get("condition") not in {"original", "generated_readme"}
                or row.get("status") not in {"pass", "fail"}
                or not isinstance(row.get("api_id"), str)
                or not row["api_id"].startswith("sql:")
                or not all(verify_artifact(row.get(key, {}))
                           for key in ("program", "process"))):
            raise ValueError("Development ledger has an unbound or unsupported record")
        process = load(row["process"]["path"])
        if (process.get("schema") != "aideal.sedonadb_development_execution.v1"
                or process.get("status") != row["status"]
                or process.get("sha256") != digest(
                    {key: item for key, item in process.items() if key != "sha256"})
                or not all(verify_artifact(ref) for ref in process.get("artifacts", []))):
            raise ValueError("Development execution receipt is missing or changed")
    return path, value


def snippet(path: str) -> str:
    text = Path(path).read_text()
    start, end = "# TODO API_TEST_START", "# TODO API_TEST_END"
    if text.count(start) == text.count(end) == 1:
        text = text.split(start, 1)[1].split(end, 1)[0]
    return text.strip() + "\n"


def sql_queries(program: str, target: str | None = None) -> list[str]:
    tree = ast.parse(program)
    result = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "sql" and node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)):
            sql = node.args[0].value
            if target is None or any(
                    token.group().casefold() == target.casefold()
                    and index + 1 < len(tokens) and tokens[index + 1].group() == "("
                    for tokens in [[item for item in TOKEN.finditer(sql)
                                    if not item.group().startswith(("'", '"', "--", "/*"))]]
                    for index, token in enumerate(tokens)):
                result.append(sql)
    return result


def template(sql: str, function: str) -> str:
    tokens = [item for item in TOKEN.finditer(sql)
              if not item.group().startswith(("'", '"', "--", "/*"))]
    matches = [item for index, item in enumerate(tokens)
               if item.group().casefold() == function.casefold()
               and index + 1 < len(tokens) and tokens[index + 1].group() == "("]
    if len(matches) != 1:
        raise ValueError("A derived alias SQL control must call its target exactly once")
    match = matches[0]
    return sql[:match.start()] + "{function}" + sql[match.end():]


def error_message(row: dict) -> str:
    process = load(row["process"]["path"])
    payload = process.get("payload") if isinstance(process, dict) else None
    if not isinstance(payload, dict):
        payload = process if isinstance(process, dict) else {}
    return str(payload.get("error_message") or "")


def choose(records: list[dict], api_id: str, status: str, *, exclude_message="") -> dict:
    candidates = [row for row in records if row["api_id"].casefold() == api_id.casefold()
                  and row["status"] == status]
    if status == "fail":
        candidates = [row for row in candidates if row.get("failure_stage") == "runtime"
                      and error_message(row) and error_message(row) != exclude_message]
    if not candidates:
        raise ValueError(f"No exact {status} development execution for {api_id}")
    # Stable order makes preparation reproducible and reviewable.
    return sorted(candidates, key=lambda row: (row.get("condition", ""),
                                               row.get("case_id", ""),
                                               row["program"]["sha256"]))[0]


def prepare_alias(candidate_path: Path, ledger_path: Path, output: Path) -> dict:
    ledger_path, ledger = open_ledger(ledger_path)
    candidate_path = candidate_path.resolve(strict=True)
    candidate = load(candidate_path)
    if (candidate.get("schema") != "aideal.registered-sql-alias-candidate/v1"
            or candidate.get("status") != "unvalidated"
            or candidate.get("sha256") != digest(
                {key: value for key, value in candidate.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in candidate.get("artifacts", []))):
        raise ValueError("Changed or unsupported SQL alias candidate")
    cases, evidence = [], {}
    for alias in candidate["aliases"]:
        api_id, name = alias["target_function"], alias["name"]
        canonical = api_id.removeprefix("sql:")
        passed = choose(ledger["records"], api_id, "pass")
        failed = choose(ledger["records"], api_id, "fail")
        unrelated = next((row for row in ledger["records"]
                          if row["status"] == "pass"
                          and row["api_id"].casefold() != api_id.casefold()), None)
        if unrelated is None:
            raise ValueError("Alias validation needs one unrelated passing development query")
        valid_queries = sql_queries(snippet(passed["program"]["path"]), canonical)
        error_queries = sql_queries(snippet(failed["program"]["path"]), canonical)
        unrelated_queries = sql_queries(snippet(unrelated["program"]["path"]))
        if len(valid_queries) != 1 or len(error_queries) != 1 or len(unrelated_queries) != 1:
            raise ValueError("Development program must expose one unambiguous SQL control query")
        cases.append({
            "target_function": api_id, "alias": name,
            "valid_sql_template": template(valid_queries[0], canonical),
            "error_sql_template": template(error_queries[0], canonical),
            "unrelated_sql": unrelated_queries[0],
        })
        evidence[name] = {
            "passing_program": passed["program"], "passing_process": passed["process"],
            "failing_program": failed["program"], "failing_process": failed["process"],
            "unrelated_program": unrelated["program"],
            "unrelated_process": unrelated["process"],
        }
    plan = {
        "schema": "aideal.sedonadb_alias_control_plan.v1",
        "split": "development", "held_out_evidence_included": False,
        "candidate": bind(candidate_path), "ledger": bind(ledger_path),
        "cases": cases, "evidence": evidence,
        "provider_calls": 0, "evaluation_trials": 0,
    }
    plan["sha256"] = digest(plan)
    atomic_json(output / "alias-plan.json", plan)
    return {"alias_plan": str(output / "alias-plan.json")}


def prepare_hints(proposal_path: Path, ledger_path: Path, output: Path) -> dict:
    ledger_path, ledger = open_ledger(ledger_path)
    proposal_path = proposal_path.resolve(strict=True)
    proposal = load(proposal_path)
    if (proposal.get("schema_version") != 2 or proposal.get("status") != "unvalidated"
            or proposal.get("sha256") != digest(
                {key: value for key, value in proposal.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in proposal.get("artifacts", []))):
        raise ValueError("Changed or unsupported source-hint proposal")
    controls, evidence = {}, {}
    for hint in proposal["hints"]:
        triggers = [row for row in ledger["records"]
                    if row.get("case_id") == hint["evidence_id"]]
        if len(triggers) != 1 or triggers[0]["status"] != "fail":
            raise ValueError("Hint evidence ID must bind one failed development execution")
        trigger = triggers[0]
        passed = choose(ledger["records"], trigger["api_id"], "pass")
        nearby = choose(ledger["records"], trigger["api_id"], "fail",
                        exclude_message=hint["original_message"])
        case_root = output / "hint-code" / hint["evidence_id"]
        case_root.mkdir(parents=True, exist_ok=True)
        valid_path, nearby_path = case_root / "valid.py", case_root / "nearby.py"
        valid_path.write_text(snippet(passed["program"]["path"]))
        nearby_path.write_text(snippet(nearby["program"]["path"]))
        if len({hint["trigger_code"].strip(), hint["corrected_code"].strip(),
                valid_path.read_text().strip(), nearby_path.read_text().strip()}) != 4:
            raise ValueError("Hint validation requires four distinct development programs")
        controls[hint["evidence_id"]] = {
            "valid_code": bind(valid_path), "nearby_code": bind(nearby_path),
        }
        evidence[hint["evidence_id"]] = {
            "trigger_program": trigger["program"], "trigger_process": trigger["process"],
            "valid_program": passed["program"], "valid_process": passed["process"],
            "nearby_program": nearby["program"], "nearby_process": nearby["process"],
        }
    manifest = {
        "schema": "aideal.sedonadb_hint_independent_controls.v1",
        "split": "development", "held_out_evidence_included": False,
        "proposal": bind(proposal_path), "ledger": bind(ledger_path),
        "controls": controls, "evidence": evidence,
        "provider_calls": 0, "evaluation_trials": 0,
    }
    manifest["sha256"] = digest(manifest)
    atomic_json(output / "hint-controls.json", manifest)
    return {"hint_controls": str(output / "hint-controls.json")}


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--alias-candidate", type=Path)
    parser.add_argument("--hint-proposal", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.alias_candidate) == bool(args.hint_proposal):
        parser.error("choose exactly one of --alias-candidate and --hint-proposal")
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new treatment-control preparation directory")
    output.mkdir(parents=True)
    result = (prepare_alias(args.alias_candidate, args.ledger, output)
              if args.alias_candidate else
              prepare_hints(args.hint_proposal, args.ledger, output))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
