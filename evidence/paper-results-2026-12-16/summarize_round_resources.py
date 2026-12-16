"""Summarize time, model usage and failures attributed to completed native trials.

Run on the lab cluster with the study root as the argument. Supply --api with
an exact target ID to see that target across conditions and repair rounds.
The source manifest identifies each immutable completion file. This report
includes imported attempts when they belong to the selected trial. It does
not add charges for superseded jobs or treatment construction.
"""
import argparse
from collections import Counter, defaultdict
import csv
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import sys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--api", help="Print only this qualified API target")
    args = parser.parse_args()
    manifest = Path(__file__).with_name("CURRENT_RESULT_SOURCES.csv")
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(("bank", "condition", "round", "attempted_targets", "new_passes",
                     "model_calls", "input_tokens", "output_tokens", "recorded_seconds",
                     "median_seconds_per_target_this_round", "study_rate_usd",
                     "nonpass_categories"))
    matched = False
    with manifest.open(newline="") as src:
        for row in csv.DictReader(src):
            path = args.study / row["completion_under_study_root"]
            raw = path.read_bytes()
            data = json.loads(raw)
            if (sha256(raw).hexdigest() != row["completion_sha256"] or not data["complete"]
                    or len(data["rows"]) != int(row["targets"])):
                raise ValueError(f"Completion differs from the recorded result: {path}")
            rounds = defaultdict(list)
            for target, chain in data["rows"].items():
                if args.api and target != args.api:
                    continue
                matched = True
                for index, attempt in enumerate(chain):
                    metric = attempt["metrics"]
                    usage = metric["by_model"]
                    model = "google:gemini-3.1-flash-lite"
                    if (attempt["logical_round"] != index or set(usage) != {model}
                            or not usage[model]["usage_complete"]
                            or usage[model]["missing_usage_calls"] != 0
                            or any(usage[model][name] != metric[key] for name, key in
                                   (("calls", "llm_calls"), ("input_tokens", "input_tokens"),
                                    ("output_tokens", "output_tokens")))):
                        raise ValueError(f"Unreconciled round usage for {target} in {path}")
                    rounds[index].append((attempt["outcome"], metric))
            for index, records in sorted(rounds.items()):
                metrics = [m for _, m in records]
                times = [Decimal(str(m["wall_s"])) for m in metrics]
                incoming = sum(m["input_tokens"] for m in metrics)
                outgoing = sum(m["output_tokens"] for m in metrics)
                cost = (incoming * Decimal(".25") + outgoing * Decimal("1.50")) / 1000000
                categories = Counter((m.get("error_category") or outcome)
                                     for outcome, m in records if outcome != "pass")
                writer.writerow((row["bank"], row["condition"], f"R{index}", len(records),
                                 len(records) - sum(categories.values()),
                                 sum(m["llm_calls"] for m in metrics), incoming, outgoing,
                                 sum(times), median(times), cost, json.dumps(categories, sort_keys=True)))
    if not matched:
        parser.error("No selected trial contains that API identifier.")


if __name__ == "__main__":
    main()
