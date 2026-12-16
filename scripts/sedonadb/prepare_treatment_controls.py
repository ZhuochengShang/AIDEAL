#!/usr/bin/env python3
"""Derive SedonaDB alias/hint controls from bound development executions.

The development ledger supplies the original trigger. For three SQL functions,
versioned reference queries supply the valid and nearby-invalid controls.
Their independent replay is recorded separately from audience trials.
"""
from __future__ import annotations

from argparse import ArgumentParser
import ast
import json
import os
from pathlib import Path
import re
import textwrap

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
            or value.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or value.get("causal_scope") != "adaptive_same_bank"
            or value.get("fresh_evaluation_required") is not True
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
                           for key in ("program", "process", "requested_target"))):
            raise ValueError("Development ledger has an unbound or unsupported record")
        process = load(row["process"]["path"])
        if (process.get("schema") != "aideal.sedonadb_development_execution.v1"
                or process.get("status") != row["status"]
                or process.get("sha256") != digest(
                    {key: item for key, item in process.items() if key != "sha256"})
                or not all(verify_artifact(ref) for ref in process.get("artifacts", []))):
            raise ValueError("Development execution receipt is missing or changed")
    split_ref = value.get("split_manifest", {})
    if not verify_artifact(split_ref):
        raise ValueError("Development ledger split designation changed")
    split = load(split_ref["path"])
    if (split.get("schema") != "aideal.sedonadb_development_split.v1"
            or split.get("status") != "reviewed"
            or split.get("held_out_evidence_included") is not False
            or split.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or split.get("causal_scope") != "adaptive_same_bank"
            or split.get("fresh_evaluation_required") is not True
            or not split.get("human_decision_reference")
            or split.get("sha256") != digest(
                {key: item for key, item in split.items() if key != "sha256"})
            or {(ref["path"], ref["sha256"]) for ref in split.get("results", [])}
            != {(ref["path"], ref["sha256"]) for ref in value.get("source_results", [])}):
        raise ValueError("Development ledger does not match its reviewed split")
    selected_ref = value.get("selected_manifest", {})
    if (not verify_artifact(selected_ref)
            or selected_ref != split.get("selected_manifest")
            or value.get("coverage") != {
                condition: 217 for condition in
                {row["condition"] for row in value["records"]}}):
        raise ValueError("Development ledger lacks exact selected-bank identity")
    smoke = value.get("runtime_smoke", {})
    if (not all(verify_artifact(smoke.get(key, {}))
                for key in ("program", "requested_target"))
            or not any(row["status"] == "pass" and row["api_id"] == smoke.get("api_id")
                       and row["program"] == smoke["program"]
                       and row["requested_target"] == smoke["requested_target"]
                       for row in value["records"])):
        raise ValueError("Development ledger lacks one bound passing runtime smoke")
    return path, value


def snippet(path: str) -> str:
    text = Path(path).read_text()
    start, end = "# TODO API_TEST_START", "# TODO API_TEST_END"
    if text.count(start) == text.count(end) == 1:
        # The audience region is nested inside the native runner. Dedent before
        # stripping the first line so inner Python blocks retain their indentation.
        text = textwrap.dedent(text.split(start, 1)[1].split(end, 1)[0])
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


def calls_function(sql: str, function: str) -> bool:
    tokens = [item for item in TOKEN.finditer(sql)
              if not item.group().startswith(("'", '"', "--", "/*"))]
    return any(item.group().casefold() == function.casefold()
               and index + 1 < len(tokens) and tokens[index + 1].group() == "("
               for index, item in enumerate(tokens))


def choose_unrelated(records: list[dict], api_id: str, canonical: str,
                     alias: str) -> tuple[dict, str]:
    """Choose one bound passing query that calls neither target nor alias."""
    candidates = [row for row in records if row["status"] == "pass"
                  and row["api_id"].casefold() != api_id.casefold()]
    candidates.sort(key=lambda row: (row.get("condition", ""),
                                     row.get("case_id", ""),
                                     row["program"]["sha256"]))
    for row in candidates:
        queries = sql_queries(snippet(row["program"]["path"]))
        if (len(queries) == 1
                and not calls_function(queries[0], canonical)
                and not calls_function(queries[0], alias)):
            return row, queries[0]
    raise ValueError(
        "Alias validation needs one bound passing query that excludes target and alias")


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


def diagnostic(row: dict) -> tuple[str, str]:
    process = load(row["process"]["path"])
    payload = process.get("payload") if isinstance(process, dict) else None
    if not isinstance(payload, dict):
        payload = process if isinstance(process, dict) else {}
    return str(payload.get("error_type") or ""), str(payload.get("error_message") or "")


def normalize_code(text: str) -> str:
    return "\n".join(line.rstrip() for line in
                     textwrap.dedent(text).strip().splitlines())


def validate_hint_trigger(hint: dict, trigger: dict) -> tuple[str, str]:
    """Bind one proposed hint to the exact saved native failure."""
    trigger_type, trigger_message = diagnostic(trigger)
    if (trigger.get("failure_stage") != "runtime"
            or trigger_type != "sedonadb._lib.SedonaError"
            or hint.get("error_type") != trigger_type
            or hint.get("original_message") != trigger_message
            or normalize_code(hint.get("trigger_code", ""))
            != normalize_code(snippet(trigger["program"]["path"]))):
        raise ValueError(
            "Hint trigger code and native diagnostic must match bound execution")
    return trigger_type, trigger_message


def choose(records: list[dict], api_id: str, status: str, *, exclude_message="") -> dict:
    candidates = [row for row in records if row["api_id"].casefold() == api_id.casefold()
                  and row["status"] == status]
    if status == "fail":
        candidates = [row for row in candidates
                      if row.get("failure_stage") == "runtime"
                      and diagnostic(row)[0] == "sedonadb._lib.SedonaError"
                      and diagnostic(row)[1]
                      and diagnostic(row)[1] != exclude_message]
    if not candidates:
        raise ValueError(f"No exact {status} development execution for {api_id}")
    # Stable order makes preparation reproducible and reviewable.
    return sorted(candidates, key=lambda row: (row.get("condition", ""),
                                               row.get("case_id", ""),
                                               row["program"]["sha256"]))[0]


def alias_control_queries(candidate, records, target, replay_path, replay):
    """Reuse a measured constant-input upstream example, or extract the actual R0 pair."""
    name = target.removeprefix("sql:")
    if candidate.get("source_revision") == replay["source_revision"] and target in replay["cases"]:
        case = replay["cases"][target]
        doc = Path(candidate["source_root"]) / "docs/reference/sql" / (name.lower() + ".qmd")
        if (case["source_doc"] != doc.relative_to(candidate["source_root"]).as_posix()
                or bind(doc)["sha256"] != case["source_sha256"]
                or case["error_type"] != "sedonadb._lib.SedonaError"
                or name.casefold() not in case["error_message"].casefold()):
            raise ValueError("Alias reference example differs from its source or native replay")
        templates = [case[k] for k in ("valid_sql_template", "error_sql_template")]
        for sql in templates:
            if sql.count("{function}") != 1 or not calls_function(sql.replace("{function}", name), name):
                raise ValueError("The control must invoke the selected alias target")
        return templates[0], templates[1], {"upstream_example": bind(doc), "original_sql_replay": bind(replay_path)}
    chosen = [choose(records, target, status) for status in ("pass", "fail")]
    templates = []
    for row in chosen:
        queries = sql_queries(snippet(row["program"]["path"]), name)
        if len(queries) != 1:
            raise ValueError("Development program must expose one unambiguous SQL control query")
        templates.append(template(queries[0], name))
    passed, failed = chosen
    return templates[0], templates[1], {"passing_program": passed["program"], "passing_process": passed["process"],
                        "failing_program": failed["program"], "failing_process": failed["process"]}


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
    replay_path = Path(__file__).resolve().parents[2] / "studies/sedonadb/evidence/alias_reference_replay.json"
    replay = load(replay_path)
    for alias in candidate["aliases"]:
        api_id, name = alias["target_function"], alias["name"]
        canonical = api_id.removeprefix("sql:")
        valid_sql, invalid_sql, source = alias_control_queries(
            candidate, ledger["records"], api_id, replay_path, replay)
        unrelated, unrelated_query = choose_unrelated(
            ledger["records"], api_id, canonical, name)
        cases.append({
            "target_function": api_id, "alias": name,
            "valid_sql_template": valid_sql,
            "error_sql_template": invalid_sql,
            "unrelated_sql": unrelated_query,
        })
        evidence[name] = {
            **source,
            "unrelated_program": unrelated["program"],
            "unrelated_process": unrelated["process"],
        }
    plan = {
        "schema": "aideal.sedonadb_alias_control_plan.v1",
        "split": "development", "held_out_evidence_included": False,
        "evidence_relation": "adaptive_same_api_bank_prior_r0",
        "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
        "candidate": bind(candidate_path), "ledger": bind(ledger_path),
        "selected_manifest": ledger["selected_manifest"],
        "development_results": ledger["source_results"],
        "cases": cases, "evidence": evidence,
        "provider_calls": 0, "evaluation_trials": 0,
    }
    plan["sha256"] = digest(plan)
    atomic_json(output / "alias-plan.json", plan)
    return {"alias_plan": str(output / "alias-plan.json")}


def hint_control_programs(records: list[dict], target: str, revision: str,
                          trigger_message: str) -> tuple[str, str, str, str, dict]:
    """Bind the two independent checks without treating reference SQL as an audience pass."""
    evidence_root = Path(__file__).resolve().parents[2] / "studies/sedonadb/evidence"
    query_file = evidence_root / "hint_control_queries.json"
    corpus = load(query_file)
    key = target.casefold()
    if revision == corpus["source_revision"] and key in corpus["cases"]:
        case = corpus["cases"][key]
        receipt_path = evidence_root / "hint_control_replay.json"
        replay = load(receipt_path)
        observed = replay["cases"][key]
        exception = "sedonadb._lib.SedonaError"
        if (replay["fixtures_sha256"] != bind(query_file)["sha256"]
                or replay["source_revision"] != revision
                or observed != {"values": case["expected_values"], "error_type": exception,
                                "error_message": case["expected_error"]}
                or not all(calls_function(case[k], key.removeprefix("sql:"))
                           for k in ("valid_sql", "nearby_sql"))):
            raise ValueError("The reference SQL and its measured Original replay disagree")
        valid = (f"values = sd.sql({case['valid_sql']!r}).to_arrow_table().column(0).to_pylist()\n"
                 f"assert values == {case['expected_values']!r}, values\nprint(values)\n")
        nearby = (f"try:\n    sd.sql({case['nearby_sql']!r}).to_arrow_table()\n"
                  f"except Exception as error:\n    if str(error) != {case['expected_error']!r}:\n"
                  "        raise AssertionError('Unexpected nearby diagnostic') from None\n"
                  "    raise\n")
        return valid, nearby, exception, case["expected_error"], {
            "origin": "reference_development_queries", "queries": bind(query_file),
            "original_runtime_replay": bind(receipt_path)}
    passed = choose(records, target, "pass")
    nearby = choose(records, target, "fail", exclude_message=trigger_message)
    error_type, message = diagnostic(nearby)
    return (snippet(passed["program"]["path"]), snippet(nearby["program"]["path"]),
            error_type, message, {"origin": "development_execution_ledger",
                "valid_program": passed["program"], "valid_process": passed["process"],
                "nearby_program": nearby["program"], "nearby_process": nearby["process"]})


def check_corrected_caller(hint: dict) -> None:
    """Check the model supplied caller guidance and an executable SQL client snippet."""
    action = hint["action"].strip()
    if action.casefold() in {"append", "message_suffix_only", "single_exception_argument_expression_suffix"}:
        raise ValueError("Hint describes an edit operation instead of a correction for the caller")
    try:
        tree = ast.parse(hint["corrected_code"])
    except SyntaxError as error:
        raise ValueError("Corrected caller must be executable Python") from error
    if not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
               and n.func.attr == "sql" for n in ast.walk(tree)):
        raise ValueError("Corrected caller must execute a SedonaDB SQL query")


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
        check_corrected_caller(hint)
        triggers = [row for row in ledger["records"]
                    if row.get("case_id") == hint["evidence_id"]]
        if len(triggers) != 1 or triggers[0]["status"] != "fail":
            raise ValueError("Hint evidence ID must bind one failed development execution")
        trigger = triggers[0]
        trigger_type, trigger_message = validate_hint_trigger(hint, trigger)
        valid_code, nearby_code, nearby_type, nearby_message, source = hint_control_programs(
            ledger["records"], trigger["api_id"], proposal["source_revision"], trigger_message)
        if (nearby_type != trigger_type or nearby_message == trigger_message):
            raise ValueError("Nearby-negative control must be a different same-API diagnostic")
        case_root = output / "hint-code" / hint["evidence_id"]
        case_root.mkdir(parents=True, exist_ok=True)
        valid_path, nearby_path = case_root / "valid.py", case_root / "nearby.py"
        valid_path.write_text(valid_code)
        nearby_path.write_text(nearby_code)
        if len({hint["trigger_code"].strip(), hint["corrected_code"].strip(),
                valid_path.read_text().strip(), nearby_path.read_text().strip()}) != 4:
            raise ValueError("Hint validation requires four distinct development programs")
        controls[hint["evidence_id"]] = {
            "valid_code": bind(valid_path), "nearby_code": bind(nearby_path),
            "nearby_locality": {
                "scope": "same_api_native_runtime_different_diagnostic",
                "api_id": trigger["api_id"],
                "trigger_error_type": trigger_type,
                "trigger_error_message": trigger_message,
                "nearby_error_type": nearby_type,
                "nearby_error_message": nearby_message,
            },
        }
        evidence[hint["evidence_id"]] = {
            "trigger_program": trigger["program"], "trigger_process": trigger["process"],
            **source,
        }
    manifest = {
        "schema": "aideal.sedonadb_hint_independent_controls.v1",
        "split": "development", "held_out_evidence_included": False,
        "evidence_relation": "adaptive_same_api_bank_prior_r0",
        "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
        "proposal": bind(proposal_path), "ledger": bind(ledger_path),
        "selected_manifest": ledger["selected_manifest"],
        "development_results": ledger["source_results"],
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
