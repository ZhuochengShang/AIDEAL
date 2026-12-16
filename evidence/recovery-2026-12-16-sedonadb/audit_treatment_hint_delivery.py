"""Trace the installed SedonaDB hint from a native exception to the next audience request."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from functools import partial
import json
from pathlib import Path

from audit_baseline_treatment_opportunities import audit_chain
from scripts.sedonadb.summarize_treatment_results import (
    REPORT_SCHEMA, RESOURCE_NAMES, json_digest, load, verify_binding,
)


def exposure_rows(report):
    if (report["schema"] != REPORT_SCHEMA or report["status"] != "verified_complete"
            or report["sha256"] != json_digest({k: v for k, v in report.items() if k != "sha256"})):
        raise ValueError("Expected a verified and complete audience report")
    controller = load(Path(verify_binding(report["controller"])["path"]))
    conditions = report["conditions"]
    if ({c["paper_condition"] for c in conditions} != set(RESOURCE_NAMES)
            or len(conditions) != len(RESOURCE_NAMES)):
        raise ValueError("The report must contain all six source conditions")
    inputs = []
    messages = set()
    for condition in conditions:
        name = condition["condition"]
        if controller["completions"][name] != condition["completion"]:
            raise ValueError(f"Completion does not match the controller for {name}")
        path = Path(verify_binding(condition["completion"])["path"])
        spec = load(Path(verify_binding(condition["spec"])["path"]))
        trials = load(path)["rows"]
        if (spec["condition"] != name or Path(spec["output"]).resolve() != path.parent
                or set(trials) != set(spec["api_ids"]) or len(trials) != condition["selected"]):
            raise ValueError(f"Case identities differ for {name}")
        runtime = spec["runtime"]
        enabled = runtime["native_hints_installed"]
        guidance = runtime.get("native_hint_messages", [])
        if enabled != ("H" in condition["paper_condition"]) or len(guidance) != int(enabled):
            raise ValueError(f"Expected one verified hint in each enabled condition for {name}")
        messages.update(guidance)
        inputs.append((condition["paper_condition"], path.parent, trials, enabled))
    if len(messages) != 1 or "[AIDEAL fix:" not in next(iter(messages)):
        raise ValueError("The hint conditions must share the same embedded diagnostic")
    message, = messages
    for code, root, trials, enabled in inputs:
        check = partial(audit_chain, hint_message=message)
        counts = Counter()
        events = []
        with ThreadPoolExecutor(max_workers=4) as pool:
            chains = pool.map(check, ((root, api, chain) for api, chain in trials.items()))
            for chain_counts, matches in chains:
                counts.update(chain_counts)
                events.extend(e for e in matches if e["diagnostic"] == "embedded_hint")
        if events and not enabled:
            raise ValueError(f"The embedded message appeared with hints disabled in {code}")
        delivered = [e for e in events if e["delivered_in_next_feedback"] is True]
        document, changes = RESOURCE_NAMES[code]
        yield {
            "Documentation": document, "Source changes": changes, "Scheduled APIs": len(trials),
            "Native executions emitting the hint": len(events),
            "Distinct APIs emitting the hint": len({e["api"] for e in events}),
            "Emissions at last repair": sum(e["round"] == 2 for e in events),
            "Next program attempts receiving full hint": len(delivered),
            "Passes on those next attempts": sum(e["next_round_outcome"] == "pass" for e in delivered),
            "Other repair feedback containing the hint": counts["feedback_copies_without_preceding_native_emission"],
        }, events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Completed final-report/REPORT.json")
    parser.add_argument("output", type=Path, help="New directory for the summary and linked events")
    args = parser.parse_args()
    rows = list(exposure_rows(load(args.report)))
    args.output.mkdir(exist_ok=False)
    with (args.output / "hint_delivery.csv").open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0][0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(row for row, _ in rows)
    (args.output / "hint_events.json").write_text(json.dumps(
        [{"summary": row, "events": events} for row, events in rows], indent=2) + "\n")


if __name__ == "__main__":
    main()
