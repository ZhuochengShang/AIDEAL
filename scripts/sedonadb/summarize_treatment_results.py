#!/usr/bin/env python3
"""Verify and summarize completed SedonaDB treatment evidence.

The reporter counts only the fresh, hash-bound condition completions owned by a
completed treatment-evaluation controller.  It replays the package manifest,
condition specs, launch receipts, per-round result records, provider usage, and
native execution timers before producing JSON, CSV, and Markdown. Missing usage,
partial conditions, imported evidence, duplicate attempt directories, or a
changed binding stops reporting instead of silently undercounting cost.

Treatment-authoring calls are optional inputs and are reported separately from
audience evaluation.  Prices are explicit CLI inputs in USD per million tokens;
the defaults are the recorded Gemini 3.1 Flash-Lite text rates used by the
study, not a billing-statement reconciliation.
"""
from __future__ import annotations

from argparse import ArgumentParser
import csv
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import hashlib
import io
import json
import os
from pathlib import Path


CONTROLLER_SCHEMA = "aideal.sedonadb_treatment_evaluation_controller.v1"
PACKAGE_SCHEMA = "aideal.sedonadb_treatment_conditions_package.v1"
AUTHORING_SCHEMAS = {
    "aideal.registered-sql-alias-authoring/v1",
    "aideal.source_hint_authoring_result.v1",
}
REPORT_SCHEMA = "aideal.sedonadb_treatment_result_report.v1"
ROUND_NAMES = ("R0", "R1", "R2")
ATTEMPT_NAMES = dict(zip(ROUND_NAMES, ("Initial attempt", "First repair", "Second repair")))
RESOURCE_NAMES = {
    "A": ("Original documentation", "Aliases"),
    "H": ("Original documentation", "Embedded hints"),
    "A+H": ("Original documentation", "Aliases and embedded hints"),
    "D1+A": ("Generated README", "Aliases"),
    "D1+H": ("Generated README", "Embedded hints"),
    "D1+A+H": ("Generated README", "Aliases and embedded hints"),
}
MODEL = "google:gemini-3.1-flash-lite"
PROVIDER_MODEL = "gemini-3.1-flash-lite"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(path: Path) -> dict[str, str]:
    path = path.resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Expected a regular evidence file: " + str(path))
    return {"path": str(path), "sha256": sha(path)}


def verify_binding(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != {"path", "sha256"}:
        raise ValueError("Expected one exact file binding")
    path = Path(value["path"]).resolve(strict=True)
    if not path.is_file() or path.is_symlink() or sha(path) != value["sha256"]:
        raise ValueError("Evidence binding is missing or changed: " + str(path))
    return value


def load(path: Path):
    return json.loads(path.read_text())


def atomic_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(text)
    os.replace(temporary, path)


def atomic_json(path: Path, value) -> None:
    atomic_text(path, json.dumps(value, indent=2, sort_keys=True) + "\n")


def json_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def number(value: object, label: str) -> Decimal:
    if isinstance(value, bool):
        raise ValueError(label + " must be a nonnegative number")
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError(label + " must be a nonnegative number") from None
    if not result.is_finite() or result < 0:
        raise ValueError(label + " must be a nonnegative number")
    return result


def integer(value: object, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(label + " must be a nonnegative integer")
    return value


def cost(input_tokens: int, output_tokens: int,
         input_rate: Decimal, output_rate: Decimal) -> Decimal:
    return ((Decimal(input_tokens) * input_rate
             + Decimal(output_tokens) * output_rate) / Decimal(1_000_000))


def money(value: Decimal) -> str:
    return str(value.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP))


def contained(path: Path, root: Path, label: str) -> Path:
    path = path.resolve(strict=True)
    if not path.is_relative_to(root.resolve(strict=True)):
        raise ValueError(label + " is outside its condition namespace: " + str(path))
    return path


def provider_record(path: Path, *, allow_transport: bool = False) -> dict:
    """Read paid responses, including unusable output, and verify their usage."""
    value = load(path.resolve(strict=True))
    usage = value.get("usage")
    error = "Provider receipt lacks complete returned usage: " + str(path)
    if (not isinstance(usage, dict) or usage.get("usage_complete") is not True
            or integer(usage.get("missing_usage_calls"), "missing usage calls") != 0):
        raise ValueError(error)
    try:
        calls = integer(usage.get("calls"), "provider calls")
        incoming = integer(usage.get("input_tokens"), "provider input tokens")
        outgoing = integer(usage.get("output_tokens"), "provider output tokens")
    except ValueError as exc:
        raise ValueError(error) from exc

    status = value.get("status")
    rejected_output = value.get("category") in {
        "provider-incomplete-output", "provider-refused-output", "provider-empty-output",
    }
    if status == "error" and rejected_output:
        # The engine records SDK usage before rejecting a response. Confirm that
        # this specific reply accounts for the tokens charged to the attempt.
        response = value.get("provider_response")
        raw = response.get("usage_metadata") if isinstance(response, dict) else None
        if (calls != 1 or not isinstance(raw, dict)
                or integer(raw.get("input_tokens"), "response input tokens") != incoming
                or integer(raw.get("output_tokens"), "response output tokens") != outgoing):
            raise ValueError("Rejected output disagrees with provider usage: " + str(path))
        if (path.parent / "execution.json").exists():
            raise ValueError("Rejected output unexpectedly reached execution: " + str(path))
    elif status == "error":
        if (not allow_transport or (calls, incoming, outgoing) != (0, 0, 0)
                or value.get("provider_response")):
            raise ValueError(error)
    elif status not in {"returned", "complete"} or calls < 1:
        raise ValueError(error)
    return {
        "calls": calls, "input_tokens": incoming, "output_tokens": outgoing,
        "seconds": number(value.get("wall_s"), "provider wall_s"),
        "zero_call_transport": calls == 0,
    }


def execution_seconds(path: Path) -> Decimal:
    value = load(path.resolve(strict=True))
    if "wall_s" not in value:
        raise ValueError("Execution receipt lacks wall_s: " + str(path))
    return number(value["wall_s"], "execution wall_s")


def empty_round(round_number: int) -> dict:
    return {
        "round": ROUND_NAMES[round_number], "attempted_chains": 0,
        "newly_accepted": 0, "cumulative_accepted": 0,
        "model_calls": 0, "input_tokens": 0, "output_tokens": 0,
        "provider_attempt_receipts": 0, "unreferenced_provider_receipts": 0,
        "zero_call_transport_receipts": 0,
        "stable_model_calls": 0, "stable_input_tokens": 0,
        "stable_output_tokens": 0,
        "provider_seconds": Decimal(0), "native_execution_seconds": Decimal(0),
        "recorded_round_seconds": Decimal(0), "native_execution_receipts": 0,
    }


def verify_round(api: str, row: dict, number_: int, condition_root: Path,
                 seen_attempts: set[Path], condition_references: set[Path]) -> dict:
    if (not isinstance(row, dict) or row.get("logical_round") != number_
            or row.get("outcome") not in {
                "pass", "fail", "generation_invalid", "infra", "provider_pending"}):
        raise ValueError(f"Malformed {api} R{number_} row")
    result_path = contained(Path(row.get("result", "")), condition_root,
                            "Round result")
    round_result = load(result_path)
    if (not isinstance(round_result, dict)
            or set(round_result.get("metrics", {})) != {api}
            or round_result["metrics"][api] != row.get("metrics")):
        raise ValueError(f"Saved round result disagrees with {api} R{number_}")
    metric = row["metrics"]
    # The shared runner refines a native ``status=fail`` into terminal labels
    # such as ``generation_invalid`` from the error category.  A pass must still
    # be a native pass, and no nonpass may carry a native pass.
    if (not isinstance(metric, dict)
            or (row["outcome"] == "pass") != (metric.get("status") == "pass")):
        raise ValueError(f"Round metric outcome disagrees with {api} R{number_}")
    calls = integer(metric.get("llm_calls"), "metric llm_calls")
    incoming = integer(metric.get("input_tokens"), "metric input_tokens")
    outgoing = integer(metric.get("output_tokens"), "metric output_tokens")
    wall = number(metric.get("wall_s"), "metric wall_s")
    models = metric.get("by_model")
    if (not isinstance(models, dict) or set(models) != {MODEL}
            or models[MODEL].get("calls") != calls
            or models[MODEL].get("input_tokens") != incoming
            or models[MODEL].get("output_tokens") != outgoing
            or models[MODEL].get("missing_usage_calls") != 0
            or models[MODEL].get("usage_complete") is not True):
        raise ValueError(f"Metric lacks exact {MODEL} usage for {api} R{number_}")
    evidence = metric.get("attempt_evidence")
    if not isinstance(evidence, list) or len(evidence) != integer(
            metric.get("attempts"), "metric attempts") or not evidence:
        raise ValueError(f"Incomplete attempt evidence for {api} R{number_}")
    provider_calls = provider_in = provider_out = 0
    provider_s = native_s = Decimal(0)
    native_receipts = 0
    for raw in evidence:
        attempt = contained(Path(raw), condition_root, "Attempt evidence")
        if not attempt.is_dir() or attempt.is_symlink() or attempt in seen_attempts:
            raise ValueError("Duplicate or invalid attempt evidence: " + str(attempt))
        seen_attempts.add(attempt)
        condition_references.add(attempt)
        provider = provider_record(attempt / "provider.json")
        provider_calls += provider["calls"]
        provider_in += provider["input_tokens"]
        provider_out += provider["output_tokens"]
        provider_s += provider["seconds"]
        execution = attempt / "execution.json"
        if execution.is_file():
            native_s += execution_seconds(execution)
            native_receipts += 1
    if (provider_calls, provider_in, provider_out) != (calls, incoming, outgoing):
        raise ValueError(f"Provider usage disagrees with metric for {api} R{number_}")
    if row["outcome"] not in {"generation_invalid", "provider_pending"} \
            and native_receipts == 0:
        raise ValueError(f"Executable outcome lacks native execution for {api} R{number_}")
    return {
        "calls": calls, "input_tokens": incoming, "output_tokens": outgoing,
        "provider_seconds": provider_s, "native_execution_seconds": native_s,
        "recorded_round_seconds": wall, "native_execution_receipts": native_receipts,
    }


def scan_operational_round(condition_root: Path, round_number: int,
                           condition_references: set[Path],
                           seen_provider_paths: set[Path]) -> dict:
    """Count every terminal provider receipt, including abandoned paid attempts."""
    result = {
        "calls": 0, "input_tokens": 0, "output_tokens": 0,
        "provider_seconds": Decimal(0), "native_execution_seconds": Decimal(0),
        "native_execution_receipts": 0, "provider_attempt_receipts": 0,
        "unreferenced_provider_receipts": 0, "zero_call_transport_receipts": 0,
    }
    pattern = f"apis/*/round_{round_number:02d}/**/provider.json"
    for path in sorted(condition_root.glob(pattern)):
        path = path.resolve(strict=True)
        if path in seen_provider_paths:
            raise ValueError("Provider receipt is counted twice: " + str(path))
        seen_provider_paths.add(path)
        attempt = path.parent
        provider = provider_record(path, allow_transport=True)
        result["provider_attempt_receipts"] += 1
        result["calls"] += provider["calls"]
        result["input_tokens"] += provider["input_tokens"]
        result["output_tokens"] += provider["output_tokens"]
        result["provider_seconds"] += provider["seconds"]
        result["unreferenced_provider_receipts"] += attempt not in condition_references
        result["zero_call_transport_receipts"] += provider["zero_call_transport"]
        execution = attempt / "execution.json"
        if execution.is_file():
            result["native_execution_seconds"] += execution_seconds(execution)
            result["native_execution_receipts"] += 1
    return result


def summarize_condition(condition: str, paper: str, completion_ref: dict,
                        package: Path, package_manifest: dict,
                        selected: int, input_rate: Decimal, output_rate: Decimal,
                        seen_attempts: set[Path],
                        seen_provider_paths: set[Path]) -> dict:
    verify_binding(completion_ref)
    completion = Path(completion_ref["path"]).resolve(strict=True)
    root = completion.parent
    result_path = root / "result.json"
    if not result_path.is_file() or result_path.read_bytes() != completion.read_bytes():
        raise ValueError("Condition result/completion bytes differ: " + condition)
    value = load(completion)
    counts = value.get("terminal_counts")
    if (value.get("condition") != condition or value.get("complete") is not True
            or value.get("selected") != selected or not isinstance(counts, dict)
            or sum(integer(item, "terminal count") for item in counts.values()) != selected
            or counts.get("infra", 0) != 0 or counts.get("provider_pending", 0) != 0
            or value.get("imported_rounds", 0) != 0):
        raise ValueError("Condition is incomplete, imported, or contains infrastructure failures: "
                         + condition)
    launch_ref = value.get("launch")
    verify_binding(launch_ref)
    if Path(launch_ref["path"]).resolve() != (root / "LAUNCH.json").resolve():
        raise ValueError("Completion is not tied to its condition LAUNCH: " + condition)
    relative = f"specs/sedonadb.{condition}.json"
    files = package_manifest.get("files", {})
    spec_path = (package / relative).resolve(strict=True)
    if files.get(relative) != sha(spec_path):
        raise ValueError("Package does not bind condition spec: " + condition)
    spec = load(spec_path)
    ids = spec.get("api_ids")
    initial = spec.get("initial_round_plan", {})
    if (spec.get("condition") != condition or Path(spec.get("output", "")).resolve() != root
            or not isinstance(ids, list) or len(ids) != selected or len(set(ids)) != selected
            or initial.get("decision") != "fresh_r0_required"
            or initial.get("imported_outcomes") != 0):
        raise ValueError("Condition spec does not define one fresh exact bank: " + condition)
    rows = value.get("rows")
    if not isinstance(rows, dict) or set(rows) != set(ids):
        raise ValueError("Condition rows differ from the frozen API bank: " + condition)
    rounds = [empty_round(number_) for number_ in range(3)]
    condition_references: set[Path] = set()
    for api in ids:
        chain = rows[api]
        if not isinstance(chain, list) or not 1 <= len(chain) <= 3:
            raise ValueError("Malformed repair chain: " + api)
        passed = False
        for number_, row in enumerate(chain):
            if passed:
                raise ValueError("Repair chain continues after a pass: " + api)
            resources = verify_round(
                api, row, number_, root, seen_attempts, condition_references)
            summary = rounds[number_]
            summary["attempted_chains"] += 1
            summary["stable_model_calls"] += resources["calls"]
            summary["stable_input_tokens"] += resources["input_tokens"]
            summary["stable_output_tokens"] += resources["output_tokens"]
            summary["recorded_round_seconds"] += resources["recorded_round_seconds"]
            if row["outcome"] == "pass":
                summary["newly_accepted"] += 1
                passed = True
        if chain[-1]["outcome"] not in {"pass", "fail", "generation_invalid"}:
            raise ValueError("Condition has a nonterminal repair chain: " + api)
        if chain[-1]["outcome"] == "fail" and len(chain) != len(ROUND_NAMES):
            raise ValueError("Failed repair chain stopped before R2: " + api)
    cumulative = 0
    for number_, summary in enumerate(rounds):
        operational = scan_operational_round(
            root, number_, condition_references, seen_provider_paths)
        for field, amount in operational.items():
            summary["model_calls" if field == "calls" else field] = amount
        cumulative += summary["newly_accepted"]
        summary["cumulative_accepted"] = cumulative
        summary["cost_usd"] = money(cost(
            summary["input_tokens"], summary["output_tokens"], input_rate, output_rate))
        for field in ("provider_seconds", "native_execution_seconds",
                      "recorded_round_seconds"):
            summary[field] = float(summary[field])
    all_provider_paths = {path.resolve() for path in root.rglob("provider.json")}
    condition_provider_paths = {
        path for path in seen_provider_paths if path.is_relative_to(root)}
    if all_provider_paths != condition_provider_paths:
        raise ValueError("Condition contains provider receipts outside R0/R1/R2: "
                         + condition)
    if not condition_references <= {path.parent for path in condition_provider_paths}:
        raise ValueError("A stable attempt lacks a provider receipt: " + condition)
    expected_cumulative = value.get("cumulative_passes")
    if expected_cumulative != {name: row["cumulative_accepted"]
                               for name, row in zip(ROUND_NAMES, rounds)}:
        raise ValueError("Recomputed cumulative passes differ: " + condition)
    total_input = sum(row["input_tokens"] for row in rounds)
    total_output = sum(row["output_tokens"] for row in rounds)
    return {
        "condition": condition, "paper_condition": paper, "selected": selected,
        "terminal_counts": counts, "rounds": rounds,
        "totals": {
            "model_calls": sum(row["model_calls"] for row in rounds),
            "input_tokens": total_input, "output_tokens": total_output,
            "provider_seconds": sum(row["provider_seconds"] for row in rounds),
            "native_execution_seconds": sum(
                row["native_execution_seconds"] for row in rounds),
            "recorded_round_seconds": sum(row["recorded_round_seconds"] for row in rounds),
            "cost_usd": money(cost(total_input, total_output, input_rate, output_rate)),
            "accepted": cumulative,
        },
        "completion": completion_ref, "launch": launch_ref, "spec": bind(spec_path),
    }


def summarize_authoring(paths: list[Path], input_rate: Decimal,
                        output_rate: Decimal) -> list[dict]:
    def authoring_file(ref: dict) -> Path:
        # Development receipts also bind file size. Older receipts bind only the hash.
        if isinstance(ref, dict) and set(ref) == {"path", "sha256", "bytes"}:
            path = Path(verify_binding({k: ref[k] for k in ("path", "sha256")})["path"])
            if type(ref["bytes"]) is not int or path.stat().st_size != ref["bytes"]:
                raise ValueError("Authoring file size differs from the recorded size")
            return path
        return Path(verify_binding(ref)["path"])

    rows = []
    seen = set()
    for path in paths:
        path = path.resolve(strict=True)
        if path in seen:
            raise ValueError("Duplicate authoring receipt: " + str(path))
        seen.add(path)
        value = load(path)
        if (value.get("schema") not in AUTHORING_SCHEMAS
                or value.get("provider_calls") != 1
                or value.get("sha256") != json_digest(
                    {key: item for key, item in value.items() if key != "sha256"})):
            raise ValueError("Changed or unsupported authoring receipt: " + str(path))
        usage = value.get("usage")
        if (not isinstance(usage, dict)
                or type(usage.get("input_tokens")) is not int or usage["input_tokens"] < 0
                or type(usage.get("output_tokens")) is not int or usage["output_tokens"] < 0):
            raise ValueError("Authoring receipt lacks complete usage: " + str(path))
        request = load(authoring_file(value.get("request")))
        if request.get("model") != PROVIDER_MODEL:
            raise ValueError("Authoring receipt used another model: " + str(path))
        process_refs = [ref for ref in value.get("artifacts", [])
                        if isinstance(ref, dict) and Path(ref.get("path", "")).name == "process.json"]
        if len(process_refs) != 1:
            raise ValueError("Authoring receipt must bind one provider process: " + str(path))
        process = load(authoring_file(process_refs[0]))
        seconds = number(process.get("seconds", process.get("wall_s")),
                         "authoring provider seconds")
        rows.append({
            "kind": ("alias" if value["schema"].startswith("aideal.registered")
                     else "embedded_hint"),
            "status": value.get("status"), "provider_calls": 1,
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
            "provider_seconds": float(seconds),
            "cost_usd": money(cost(
                usage["input_tokens"], usage["output_tokens"], input_rate, output_rate)),
            "receipt": bind(path),
        })
    return rows


def rounds_csv(report: dict) -> str:
    """Keep each repair's recoveries, cumulative acceptance, and operational cost together."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(("Documentation", "Source changes", "Attempt", "Scheduled APIs",
                     "Attempted this round", "New passes", "Total passed so far", "Acceptance (%)",
                     "Model calls", "Input tokens", "Output tokens", "Provider seconds",
                     "SQL execution seconds", "Recorded work seconds", "Audience token cost (USD)",
                     "Extra provider receipts", "Zero-call transport receipts", "Completion SHA256"))
    for condition in report["conditions"]:
        document, changes = RESOURCE_NAMES[condition["paper_condition"]]
        selected = condition["selected"]
        for row in condition["rounds"]:
            passed = row["cumulative_accepted"]
            writer.writerow((document, changes, ATTEMPT_NAMES[row["round"]], selected,
                row["attempted_chains"], row["newly_accepted"], passed, round(100 * passed / selected, 2),
                row["model_calls"], row["input_tokens"], row["output_tokens"], row["provider_seconds"],
                row["native_execution_seconds"], row["recorded_round_seconds"], row["cost_usd"],
                row["unreferenced_provider_receipts"], row["zero_call_transport_receipts"],
                condition["completion"]["sha256"]))
    return out.getvalue()


def markdown(report: dict) -> str:
    lines = [
        "# SedonaDB treatment experiment report", "",
        "All conditions start with fresh programs on the same frozen API bank. "
        "Authoring usage is reported separately.", "",
        "## Program acceptance by repair round", "",
        "| Documentation | Source changes | APIs | Initial passes | Fixed on first repair | "
        "Fixed on second repair | Final acceptance |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for row in report["conditions"]:
        rounds = row["rounds"]
        document, changes = RESOURCE_NAMES[row["paper_condition"]]
        fields = [item["newly_accepted"] for item in rounds]
        lines.append(
            f'| {document} | {changes} | {row["selected"]} | {fields[0]} | '
            f'{fields[1]} | {fields[2]} | {row["totals"]["accepted"]}/'
            f'{row["selected"]} ({100 * row["totals"]["accepted"] / row["selected"]:.1f}%) |')
    lines += ["", "## Tokens, time, and listed cost by round", "",
              "| Documentation and source changes | Attempt | Calls | Receipts | Extra / zero-call | Input | "
              "Output | Provider s | Native s | Recorded work s | Cost |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for condition in report["conditions"]:
        document, changes = RESOURCE_NAMES[condition["paper_condition"]]
        for row in condition["rounds"]:
            lines.append(
                f'| {document}, {changes} | {ATTEMPT_NAMES[row["round"]]} | '
                f'{row["model_calls"]} | {row["provider_attempt_receipts"]} | '
                f'{row["unreferenced_provider_receipts"]} / '
                f'{row["zero_call_transport_receipts"]} | {row["input_tokens"]:,} | '
                f'{row["output_tokens"]:,} | {row["provider_seconds"]:.1f} | '
                f'{row["native_execution_seconds"]:.1f} | '
                f'{row["recorded_round_seconds"]:.1f} | ${row["cost_usd"]} |')
    totals = report["evaluation_totals"]
    lines += ["", "## Audience-evaluation total", "",
              f'- Conditions: **{totals["conditions"]}**',
              f'- API-condition chains: **{totals["api_condition_chains"]:,}**',
              f'- Model calls: **{totals["model_calls"]:,}**',
              f'- Tokens: **{totals["input_tokens"]:,} input / '
              f'{totals["output_tokens"]:,} output**',
              f'- Summed recorded work: **{totals["recorded_round_seconds"]:.1f} s**',
              f'- Listed token cost: **${totals["cost_usd"]}**', ""]
    if report["authoring"]:
        lines += ["## Treatment authoring (separate)", "",
                  "| Kind | Status | Calls | Input | Output | Provider s | Cost |",
                  "|---|---|---:|---:|---:|---:|---:|"]
        for row in report["authoring"]:
            lines.append(
                f'| {row["kind"]} | {row["status"]} | {row["provider_calls"]} | '
                f'{row["input_tokens"]:,} | {row["output_tokens"]:,} | '
                f'{row["provider_seconds"]:.1f} | ${row["cost_usd"]} |')
        total = report["authoring_totals"]
        lines += ["", f'Authoring total: **{total["provider_calls"]} calls, '
                  f'{total["input_tokens"]:,} input tokens, '
                  f'{total["output_tokens"]:,} output tokens, '
                  f'${total["cost_usd"]} listed cost**.', ""]
    lines += [
        "Provider seconds sum saved request-process timers. Native seconds sum saved "
        "compile/run/check timers. Recorded work sums per-round `metrics.wall_s`; these "
        "are overlapping operational views and must not be added together. None is the "
        "parallel calendar makespan.", "",
    ]
    return "\n".join(lines)


def build_report(controller_path: Path, authoring_paths: list[Path],
                 input_rate: Decimal, output_rate: Decimal) -> dict:
    controller_path = controller_path.resolve(strict=True)
    controller = load(controller_path)
    if controller.get("sha256") != json_digest(
            {key: value for key, value in controller.items() if key != "sha256"}):
        raise ValueError("Controller completion seal is missing or changed")
    if (controller.get("schema") != CONTROLLER_SCHEMA
            or controller.get("status") != "complete"
            or controller.get("fresh_r0_required") is not True
            or controller.get("imported_outcomes") != 0):
        raise ValueError("Controller is not a complete fresh SedonaDB evaluation")
    package_ref = verify_binding(controller.get("package"))
    package_manifest_path = Path(package_ref["path"])
    package = package_manifest_path.parent
    package_manifest = load(package_manifest_path)
    conditions = controller.get("conditions")
    completions = controller.get("completions")
    if (package_manifest.get("schema") != PACKAGE_SCHEMA
            or package_manifest.get("status") != "prepared_not_launched"
            or not isinstance(conditions, list) or len(set(conditions)) != len(conditions)
            or not isinstance(completions, dict) or set(completions) != set(conditions)
            or package_manifest.get("conditions", {}).keys() != completions.keys()):
        raise ValueError("Controller and frozen package conditions disagree")
    selected = integer(package_manifest.get("targets_per_condition"),
                       "targets_per_condition")
    if selected < 1:
        raise ValueError("Treatment bank is empty")
    seen_attempts: set[Path] = set()
    seen_provider_paths: set[Path] = set()
    rows = [summarize_condition(
        condition, package_manifest["conditions"][condition], completions[condition],
        package, package_manifest, selected, input_rate, output_rate,
        seen_attempts, seen_provider_paths,
    ) for condition in conditions]
    total_input = sum(row["totals"]["input_tokens"] for row in rows)
    total_output = sum(row["totals"]["output_tokens"] for row in rows)
    evaluation = {
        "conditions": len(rows), "api_condition_chains": len(rows) * selected,
        "model_calls": sum(row["totals"]["model_calls"] for row in rows),
        "input_tokens": total_input, "output_tokens": total_output,
        "provider_seconds": sum(row["totals"]["provider_seconds"] for row in rows),
        "native_execution_seconds": sum(
            row["totals"]["native_execution_seconds"] for row in rows),
        "recorded_round_seconds": sum(
            row["totals"]["recorded_round_seconds"] for row in rows),
        "cost_usd": money(cost(total_input, total_output, input_rate, output_rate)),
    }
    authoring = summarize_authoring(authoring_paths, input_rate, output_rate)
    authoring_input = sum(row["input_tokens"] for row in authoring)
    authoring_output = sum(row["output_tokens"] for row in authoring)
    authoring_totals = {
        "provider_calls": sum(row["provider_calls"] for row in authoring),
        "input_tokens": authoring_input, "output_tokens": authoring_output,
        "provider_seconds": sum(row["provider_seconds"] for row in authoring),
        "cost_usd": money(cost(
            authoring_input, authoring_output, input_rate, output_rate)),
    }
    report = {
        "schema": REPORT_SCHEMA, "status": "verified_complete",
        "controller": bind(controller_path), "package": package_ref,
        "pricing": {"currency": "USD", "unit_tokens": 1_000_000,
                    "model": MODEL,
                    "input_per_million": str(input_rate),
                    "output_per_million": str(output_rate),
                    "basis": "listed token-rate calculation; not billing reconciliation"},
        "conditions": rows, "evaluation_totals": evaluation,
        "authoring": authoring, "authoring_totals": authoring_totals,
    }
    report["sha256"] = json_digest(report)
    return report


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--controller-completion", type=Path, required=True)
    parser.add_argument("--authoring", type=Path, action="append", default=[])
    parser.add_argument("--input-price", default="0.25",
                        help="USD per million input tokens")
    parser.add_argument("--output-price", default="1.50",
                        help="USD per million output tokens")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    input_rate = number(args.input_price, "input price")
    output_rate = number(args.output_price, "output price")
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new result-report output directory")
    report = build_report(args.controller_completion, args.authoring,
                          input_rate, output_rate)
    output.mkdir(parents=True)
    atomic_json(output / "REPORT.json", report)
    atomic_text(output / "REPORT.md", markdown(report))
    atomic_text(output / "condition_rounds.csv", rounds_csv(report))
    print(json.dumps({
        "status": report["status"], "conditions": len(report["conditions"]),
        "chains": report["evaluation_totals"]["api_condition_chains"],
        "cost_usd": report["evaluation_totals"]["cost_usd"],
        "json": str(output / "REPORT.json"), "markdown": str(output / "REPORT.md"),
        "rounds_csv": str(output / "condition_rounds.csv"),
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
