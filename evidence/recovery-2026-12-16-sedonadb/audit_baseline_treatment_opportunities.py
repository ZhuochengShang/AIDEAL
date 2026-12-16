"""Find the proposed SedonaDB treatments' exact diagnostics in both frozen baselines.

Run after resource selection. This retrospective audit makes no provider calls.
It counts native errors, checks their next repair requests, and preserves the
target identity even when an error came from a helper SQL function.
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

from audit_paired_documentation import ARMS, HASHES, load_condition


NATIVE = "sedonadb._lib.SedonaError:"
ALIAS_ERROR = re.compile(r"\bInvalid function '(rs_fromgeotiff|st_fromgeoraster)'\.", re.I)
HINT_ERROR = "RS_Tile: nodata is only meaningful with pad_with_nodata = true"


def source_error(stderr, hint_message=None):
    """Tracebacks quote programs too. Inspect only reported engine exception lines."""
    found = {}
    for line in stderr.splitlines():
        if not line.startswith(NATIVE):
            continue
        alias = ALIAS_ERROR.search(line)
        if alias:
            found[alias.group(1).lower()] = alias.group(0)
        if HINT_ERROR in line:
            found["rs_tile_nodata"] = HINT_ERROR
        if hint_message and hint_message in line:
            found["embedded_hint"] = hint_message
    return found


def verified(path, references):
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != references[path]:
        raise ValueError(f"Changed evidence at {path}")
    return raw


def audit_chain(item, *, hint_message=None):
    root, api, chain = item
    events = []
    counts = Counter()
    prior = []
    for number, row in enumerate(chain):
        folder = root / "apis" / sha256(api.encode()).hexdigest()[:20] / f"round_{number:02d}"
        stable = json.loads((folder / "STABLE.json").read_bytes())
        bindings = {Path(b["path"]): b["sha256"] for b in stable["bindings"]}
        result = json.loads(verified(folder / "result.json", bindings))["metrics"][api]
        if (row["result"] != str(folder / "result.json") or row["logical_round"] != number
                or stable["outcome"] != row["outcome"]
                or result["attempt_evidence"] != row["metrics"]["attempt_evidence"]):
            raise ValueError(f"Round does not match the frozen completion for {api}")
        counts["rounds"] += 1
        record = json.loads(verified(folder / "ROUND.json", bindings))
        if record["api"] != api or record["logical_round"] != number:
            raise ValueError(f"Unexpected repair record for {api}")
        context = record["context"]
        delivered = json.loads(context)["ordinary_execution_feedback"] if number else ""
        if not isinstance(delivered, str):
            raise ValueError("Unexpected diagnostic format")
        if hint_message and hint_message in delivered and not any(
                event["diagnostic"] == "embedded_hint" for event in prior):
            counts["feedback_copies_without_preceding_native_emission"] += 1
        attempts = result["attempt_evidence"]
        latest = []
        for attempt_index, directory in enumerate(attempts):
            attempt = Path(directory)
            attempt.relative_to(folder)
            request = json.loads(verified(attempt / "request.json", bindings))
            if request["api"] != api or (number and context not in request["user"]):
                raise ValueError(f"Saved request lacks the recorded feedback for {api}")
            if hint_message and number == 0 and hint_message in request["user"]:
                raise ValueError(f"Initial request already contains the embedded hint for {api}")
            counts["referenced_attempts"] += 1
            execution = attempt / "execution.json"
            if execution not in bindings:
                if execution.exists():
                    raise ValueError(f"Unbound native execution at {attempt}")
                continue
            code = json.loads(verified(execution, bindings))["exit_code"]
            counts["executed_attempts"] += 1
            if code == 0:
                continue
            counts["nonzero_exits"] += 1
            stderr = attempt / "stderr.txt"
            for reason, text in source_error(verified(stderr, bindings).decode(), hint_message).items():
                event = {"api": api, "round": number, "diagnostic": reason, "text": text,
                         "stderr_sha256": bindings[stderr], "attempt": str(attempt.relative_to(root)),
                         "next_round": None, "delivered_in_next_feedback": None,
                         "next_round_outcome": None, "chain_outcome": chain[-1]["outcome"]}
                events.append(event)
                # The controller builds its next request from the last attempt.
                if attempt_index == len(attempts) - 1:
                    latest.append(event)
        for event in prior:
            event.update(next_round=number, delivered_in_next_feedback=event["text"] in delivered,
                         next_round_outcome=row["outcome"])
        prior = latest
    return counts, events


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--pair-saved", type=Path,
                   help="Produce the cross-tabulation of R0 outcomes from the saved diagnostic audit")
    args = p.parse_args()
    baseline = args.baseline.resolve(strict=True)
    if args.pair_saved:
        # A row follows the same API under both documents. A different error
        # after changing documents is a nonpass even if the first error vanishes.
        raw = args.pair_saved.read_bytes()
        if sha256(raw).hexdigest() != "da71740f6c33390ace6d360fe48e2852ff2dd7a19dcb8a3cb724fef99e283241":
            raise ValueError("Expected the published diagnostic audit for this cohort")
        audit = json.loads(raw)
        if audit["condition_sha256"] != HASHES:
            raise ValueError("The saved audit uses different completions")
        states = {}
        for arm in ARMS:
            _, rounds = load_condition(baseline, arm)
            group = audit["conditions"][arm]
            missing = {e["api"] for e in group["events"]
                       if e["round"] == 0 and e["diagnostic"] == "rs_fromgeotiff"}
            if (len(missing) != group["patterns"]["rs_fromgeotiff"]["R0_R1_R2"][0]
                    or any(rounds[api] == 0 for api in missing)):
                raise ValueError("Ambiguous first-attempt loader outcome")
            states[arm] = {api: ("pass" if r == 0 else
                                 "missing_loader" if api in missing else "other_nonpass")
                           for api, r in rounds.items()}
        original, d1 = (states[a] for a in ARMS)
        if original.keys() != d1.keys():
            raise ValueError("Baseline banks have different targets")
        counts = Counter((state, d1[api]) for api, state in original.items())
        categories = ("pass", "missing_loader", "other_nonpass")
        with args.output.open("x", newline="") as f:
            writer = csv.writer(f, lineterminator="\n")
            writer.writerow(("original_R0", *("D1_" + name for name in categories), "targets"))
            for before in categories:
                cells = [counts[before, after] for after in categories]
                writer.writerow((before, *cells, sum(cells)))
        return
    report = {"condition_sha256": HASHES, "conditions": {}, "provider_calls_by_audit": 0,
              "scope": "Exact error patterns on native nonzero exits in referenced attempts. "
                       "Other failure modes, unexecuted code and hypothetical effects are outside this count."}
    for arm in ARMS:
        rows, _ = load_condition(baseline, arm)
        counts, events = Counter(), []
        with ThreadPoolExecutor(max_workers=4) as pool:
            for n, matches in pool.map(audit_chain, [(baseline / arm, a, r) for a, r in rows.items()]):
                counts.update(n)
                events.extend(matches)
        patterns = {}
        for name in ("rs_fromgeotiff", "st_fromgeoraster", "rs_tile_nodata"):
            group = [e for e in events if e["diagnostic"] == name]
            by_round = Counter(e["round"] for e in group)
            patterns[name] = {"attempts": len(group), "distinct_targets": len({e["api"] for e in group}),
                              "R0_R1_R2": [by_round[r] for r in range(3)],
                              "feedback_delivered": sum(e["delivered_in_next_feedback"] is True for e in group),
                              "accepted_on_next_round": sum(e["next_round_outcome"] == "pass" for e in group)}
        report["conditions"][arm] = {"targets": len(rows), **counts,
                                     "patterns": patterns, "events": events}
    with args.output.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
