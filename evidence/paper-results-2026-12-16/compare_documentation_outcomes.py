"""Pair native Original and D1 outcomes by exact API and repair round.

Run with the lab study root as the argument. The CSV on stdout is derived
from the completion files named and hashed in CURRENT_RESULT_SOURCES.csv.
Use --treatments to compare pairs differing by one alias or hint factor.
"""
import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path
import sys


def first_success(study, source):
    path = study / source["completion_under_study_root"]
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != source["completion_sha256"]:
        raise ValueError(f"Completion changed: {path}")
    data = json.loads(raw)
    rows = data["rows"]
    if not data["complete"] or len(rows) != data["selected"] or len(rows) != int(source["targets"]):
        raise ValueError(f"Incomplete denominator: {path}")
    result = {}
    for target, attempts in rows.items():
        rounds = [r["logical_round"] for r in attempts]
        if rounds != list(range(len(attempts))) or not 1 <= len(rounds) <= 3:
            raise ValueError(f"Invalid repair sequence for {target}")
        passes = [r["logical_round"] for r in attempts if r["outcome"] == "pass"]
        if passes and passes != [rounds[-1]]:
            raise ValueError(f"Attempt continued after success for {target}")
        result[target] = passes[0] if passes else 3
    for r, col in enumerate(("accepted_r0", "accepted_by_r1", "accepted_by_r2")):
        if sum(x <= r for x in result.values()) != int(source[col]):
            raise ValueError(f"Reconstructed round {r} differs from the verified totals: {path}")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--treatments", action="store_true",
                        help="Compare adding an alias or a hint to the same document")
    args = parser.parse_args()
    banks = defaultdict(dict)
    manifest = Path(__file__).with_name("CURRENT_RESULT_SOURCES.csv")
    with manifest.open(newline="") as src:
        for row in csv.DictReader(src):
            arm = row["condition"]
            if args.treatments or arm in {"O", "R"}:
                bank = banks[row["bank"]]
                if arm in bank:
                    raise ValueError(f"Duplicate condition for {row['bank']}")
                bank[arm] = first_success(args.study, row)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    if args.treatments:
        pairs = [("O", "A"), ("R", "RA"), ("H", "AH"), ("RH", "RAH"),
                 ("O", "H"), ("R", "RH"), ("A", "AH"), ("RA", "RAH")]
        writer.writerow(("bank", "without_factor", "with_factor", "added_factor",
                         "repair_policy", "cumulative_round", "targets", "both_pass",
                         "only_with_factor_pass", "only_without_factor_pass",
                         "neither_pass", "net_additional_passes"))
    else:
        pairs = [("O", "R")]
        writer.writerow(("bank", "cumulative_round", "targets", "both_pass", "only_d1_pass",
                         "only_original_pass", "neither_pass", "net_d1_passes"))
    for name, arms in banks.items():
        for before, after in pairs:
            if before not in arms or after not in arms:
                continue
            left, right = arms[before], arms[after]
            if left.keys() != right.keys():
                raise ValueError(f"Target sets differ for {name} {before}/{after}")
            prefix = [name]
            if args.treatments:
                # The two RDPro alias studies used a different repair policy
                # from their O/R baselines, as marked in the paper's table.
                policy = ("different" if name in {"RDPro Java", "RDPro Scala"}
                          and (before, after) in {("O", "A"), ("R", "RA")} else "matched")
                added, = set(after).difference(before)
                prefix += [before, after, added, policy]
            for r in range(3):
                paired = Counter((left[t] <= r, right[t] <= r) for t in left)
                gained, lost = paired[False, True], paired[True, False]
                writer.writerow((*prefix, f"R{r}", len(left), paired[True, True],
                                 gained, lost, paired[False, False], gained - lost))


if __name__ == "__main__":
    main()
