"""Export one condition comparison and one attempt ledger per library. No model calls."""
import argparse
import csv
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path


BANKS = {"RDPro Java": "rdpro", "RDPro Scala": "rdpro", "SedonaDB": "sedonadb",
         "MDAnalysis": "mdanalysis", "tslearn": "tslearn", "mir_eval": "mir_eval",
         "Thumbnailator": "thumbnailator"}
CONDITIONS = {
    "O": ("Original documentation", False, False), "A": ("Original documentation", True, False),
    "H": ("Original documentation", False, True), "AH": ("Original documentation", True, True),
    "R": ("Generated README", False, False), "RA": ("Generated README", True, False),
    "RH": ("Generated README", False, True), "RAH": ("Generated README", True, True),
    "D2": ("Revised README", False, False), "D2AH": ("Revised README", True, True)}
STAGES = ("Initial attempt", "First repair", "Second repair")
SUMMARY_FIELDS = ("Bank", "Documentation", "Aliases", "Embedded hints", "Study", "Result status",
                  "Selected APIs", "Initial passes", "First repair attempted", "Fixed at first repair",
                  "Passed through first repair", "Second repair attempted", "Fixed at second repair",
                  "Passed through second repair", "Final nonpasses", "Initial acceptance (%)",
                  "Acceptance after first repair (%)", "Final acceptance (%)",
                  "First repair success among attempted (%)", "Second repair success among attempted (%)",
                  "Comparison baseline", "Initial change vs baseline (pp)",
                  "Change after first repair vs baseline (pp)", "Final change vs baseline (pp)",
                  "Model calls", "Input tokens", "Output tokens", "Recorded work (seconds)",
                  "Audience token cost (USD)", "Completion SHA256")
ATTEMPT_FIELDS = ("Bank", "Documentation", "Aliases", "Embedded hints", "API", "Attempt",
                  "Outcome", "Failure category", "Model calls", "Input tokens", "Output tokens",
                  "Recorded seconds", "Completion SHA256")
ROUND_FIELDS = ("Bank", "Documentation", "Source changes", "Attempt", "Scheduled APIs",
                "Attempted this round", "New passes", "Total passed so far", "Acceptance (%)",
                "Comparison baseline", "Change vs baseline (pp)")
ROUND_COLUMNS = (
    ("Selected APIs", "Initial passes", "Initial passes", "Initial acceptance (%)",
     "Initial change vs baseline (pp)"),
    ("First repair attempted", "Fixed at first repair", "Passed through first repair",
     "Acceptance after first repair (%)", "Change after first repair vs baseline (pp)"),
    ("Second repair attempted", "Fixed at second repair", "Passed through second repair",
     "Final acceptance (%)", "Final change vs baseline (pp)"),
)


def round_view(summary, library):
    """Show new and cumulative passes side by side for completed conditions."""
    changes = {("No", "No"): "None", ("Yes", "No"): "Aliases", ("No", "Yes"): "Embedded hints",
               ("Yes", "Yes"): "Aliases and embedded hints"}
    for owner, values in summary:
        if owner != library:
            continue
        row = dict(zip(SUMMARY_FIELDS, values))
        if row["Result status"] != "Complete":
            continue
        source = changes[row["Aliases"], row["Embedded hints"]]
        for stage, columns in zip(STAGES, ROUND_COLUMNS):
            attempted, new, cumulative, percent, delta = (row[field] for field in columns)
            yield (row["Bank"], row["Documentation"], source, stage, row["Selected APIs"],
                   attempted, new, cumulative, percent, row["Comparison baseline"], delta)


def write_csv(path, header, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def export_shared_repairs(directory):
    """Pair only APIs that actually reached the same retry under both documents."""
    comparisons = []
    for library in dict.fromkeys(BANKS.values()):
        with (directory / "attempts" / (library + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            retries = {}
            for row in csv.DictReader(stream):
                if (row["Documentation"] not in (CONDITIONS["O"][0], CONDITIONS["R"][0])
                        or row["Aliases"] != "No" or row["Embedded hints"] != "No"
                        or row["Attempt"] == STAGES[0]):
                    continue
                key = row["Bank"], row["Attempt"], row["Documentation"]
                outcomes = retries.setdefault(key, {})
                if row["API"] in outcomes:
                    raise ValueError(f"Duplicate repair for {key} and {row['API']}")
                outcomes[row["API"]] = row["Outcome"] == "pass"
        for bank, owner in BANKS.items():
            if owner != library:
                continue
            for stage in STAGES[1:]:
                original, generated = (retries.get((bank, stage, CONDITIONS[code][0]), {})
                                       for code in ("O", "R"))
                shared = original.keys() & generated.keys()
                both = sum(original[api] and generated[api] for api in shared)
                left = sum(original[api] for api in shared)
                right = sum(generated[api] for api in shared)
                comparisons.append((bank, stage, len(shared), left, right, both,
                                    left - both, right - both, len(shared) - left - right + both))
    write_csv(directory / "shared-repairs.csv",
              ("Bank", "Attempt", "APIs reaching this repair under both documents",
               "Original passes", "Generated README passes", "Both passed",
               "Only original passed", "Only generated passed", "Neither passed"), comparisons)


def load_result(study, record):
    source = study / record["completion_under_study_root"]
    content = source.read_bytes()
    data = json.loads(content)
    size = int(record["targets"])
    if (hashlib.sha256(content).hexdigest() != record["completion_sha256"]
            or not data["complete"] or len(data["rows"]) != size or data["selected"] != size
            or any(data["terminal_counts"].get(k, 0) for k in ("infra", "provider_pending"))):
        raise ValueError(f"Incomplete or changed result: {source}")
    return data["rows"]


def export_failure_recovery(directory):
    """Follow each initially unsuccessful API to its first pass or terminal outcome."""
    counts = defaultdict(Counter)
    for library in dict.fromkeys(BANKS.values()):
        chains = defaultdict(dict)
        with (directory / "attempts" / (library + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                trial = tuple(row[key] for key in ("Bank", "Documentation", "Aliases", "Embedded hints", "API"))
                stage = row["Attempt"]
                if stage in chains[trial]:
                    raise ValueError(f"Duplicate {stage} for {trial}")
                chains[trial][stage] = row
        for trial, chain in chains.items():
            initial = chain[STAGES[0]]
            if initial["Outcome"] == "pass":
                continue
            group = (*trial[:-1], initial["Failure category"])
            repaired_at = next((stage for stage in STAGES[1:] if chain.get(stage, {}).get("Outcome") == "pass"), "No pass")
            counts[group][repaired_at] += 1
    write_csv(directory / "failure-recovery.csv",
              ("Bank", "Documentation", "Aliases", "Embedded hints", "Initial failure category",
               "Initial nonpasses", "Passed on first repair", "Passed on second repair", "Still without a pass"),
              ((*group, sum(c.values()), c[STAGES[1]], c[STAGES[2]], c["No pass"])
               for group, c in sorted(counts.items())))


def collect(study, records):
    summary, attempts = [], []
    for bank, library in BANKS.items():
        baseline_record = records[bank, "O"]
        size = int(baseline_record["targets"])
        targets = None
        for code, (doc, alias, hint) in CONDITIONS.items():
            enabled = (doc, "Yes" if alias else "No", "Yes" if hint else "No")
            revision = doc == "Revised README"
            info = [bank, *enabled, "README revision follow-up" if revision else "Main comparison"]
            record = records.get((bank, code))
            if record is None:
                status = ("Awaiting revised README evaluation" if revision else
                          "No validated hint" if hint and bank in {"RDPro Java", "RDPro Scala", "tslearn"}
                          else "No verified completion")
                summary.append((library, info + [status, size] + [""] * (len(SUMMARY_FIELDS) - 7)))
                continue
            rows = load_result(study, record)
            if targets is None:
                targets = set(rows)
            if set(rows) != targets or len(targets) != size:
                raise ValueError(f"Target bank differs for {bank}/{code}")
            tried, passed = [0, 0, 0], [0, 0, 0]
            calls = incoming = outgoing = 0
            seconds = Decimal(0)
            for api, chain in sorted(rows.items()):
                if not 1 <= len(chain) <= 3:
                    raise ValueError(f"Invalid chain length for {api}")
                for n, turn in enumerate(chain):
                    outcome, metric = turn["outcome"], turn["metrics"]
                    if turn["logical_round"] != n or (outcome == "pass" and n != len(chain) - 1):
                        raise ValueError(f"Invalid repair sequence for {api}")
                    tried[n] += 1
                    passed[n] += outcome == "pass"
                    calls += metric["llm_calls"]
                    incoming += metric["input_tokens"]
                    outgoing += metric["output_tokens"]
                    seconds += Decimal(str(metric["wall_s"]))
                    attempts.append((library, [bank, *enabled, api, STAGES[n], outcome,
                        (metric.get("error_category") or outcome) if outcome != "pass" else "",
                        metric["llm_calls"], metric["input_tokens"], metric["output_tokens"],
                        metric["wall_s"], record["completion_sha256"]]))
            final = sum(passed)
            counts = [passed[0], sum(passed[:2]), final]
            if counts != [int(record[k]) for k in ("accepted_r0", "accepted_by_r1", "accepted_by_r2")]:
                raise ValueError(f"Round counts differ for {bank}/{code}")
            if revision:
                comparator = "RAH" if alias and hint else "R"
            else:
                comparator = "R" if doc == "Generated README" and (alias or hint) else "O"
            label, differences = "", ["", "", ""]
            if code != comparator:
                label = ("Generated README with aliases and hints" if comparator == "RAH"
                         else CONDITIONS[comparator][0] + " alone")
                initial_only = bank.startswith("RDPro") and code in {"A", "RA"}
                if initial_only:
                    label += " (different repair policy)"
                if (bank, comparator) in records:
                    for n, field in enumerate(("accepted_r0", "accepted_by_r1", "accepted_by_r2")):
                        if initial_only and n > 0:
                            break
                        baseline = int(records[bank, comparator][field])
                        differences[n] = round((counts[n] - baseline) * 100 / size, 2)
            recovery = [round(100 * passed[n] / tried[n], 2) if tried[n] else "" for n in (1, 2)]
            cost = (incoming * Decimal(".25") + outgoing * Decimal("1.50")) / 1000000
            summary.append((library, info + ["Complete", size, passed[0], tried[1], passed[1],
                counts[1], tried[2], passed[2], final, size-final, round(100*passed[0]/size, 2),
                round(100*counts[1]/size, 2), round(100*final/size, 2), *recovery, label,
                *differences, calls, incoming, outgoing, seconds,
                format(cost, "f"), record["completion_sha256"]]))
    return summary, attempts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, required=True, help="Cluster root containing the completions")
    parser.add_argument("--manifest", type=Path, default=Path(__file__).with_name("CURRENT_RESULT_SOURCES.csv"))
    parser.add_argument("--output", type=Path, required=True, help="Destination for comparisons/ and attempts/")
    args = parser.parse_args()
    with args.manifest.open(newline="") as f:
        source = list(csv.DictReader(f))
    records = {(r["bank"], r["condition"]): r for r in source}
    if (len(records) != len(source)
            or any(bank not in BANKS or code not in CONDITIONS for bank, code in records)):
        raise ValueError("Duplicate or unrecognized manifest row")
    summary, attempts = collect(args.study, records)
    for library in dict.fromkeys(BANKS.values()):
        write_csv(args.output / "by-round" / (library + ".csv"), ROUND_FIELDS,
                  round_view(summary, library))
        for folder, fields, rows in (("comparisons", SUMMARY_FIELDS, summary),
                                     ("attempts", ATTEMPT_FIELDS, attempts)):
            write_csv(args.output / folder / (library + ".csv"), fields,
                      (r for owner, r in rows if owner == library))
    export_shared_repairs(args.output)
    export_failure_recovery(args.output)
    print(f"Exported {len(source)} completed conditions and {len(attempts)} recorded program attempts.")


if __name__ == "__main__":
    main()
