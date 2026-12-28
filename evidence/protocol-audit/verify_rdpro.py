"""Recount RDPro Scala initial diagnostics and recovery against paired-apis.csv."""
import csv
from collections import Counter
from pathlib import Path
import sys


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        return list(csv.DictReader(source))


def check(condition, message):
    if not condition:
        raise ValueError(message)


def main(paired):
    # The index counts all data rows across all libraries, starting at 1.
    source = {i: r for i, r in enumerate(rows(paired), 1) if r["library"] == "RDPro Scala"}
    flags = rows(Path(__file__).with_name("rdpro-r0.csv"))
    check(len(source) == 261 and [int(r["paired_row"]) for r in flags] == list(source),
          "Expected one row for each RDPro Scala API in the original order.")
    recovered = Counter()
    metadata_apis = set()
    total = Counter()
    failures = {
        "pass": {""},
        "withheld": {""},
        "compile": {"Missing Scala member", "Type mismatch", "Unresolved symbol",
                    "Syntax or declaration", "Constructor mismatch", "Other compiler"},
        "rdd_metadata": {"Missing Scala member"},
        "runtime": {"File or I/O", "Assertion failed", "Other runtime"},
    }
    for arm in ("O", "R"):
        counts = Counter()
        for row in flags:
            index = int(row["paired_row"])
            api = source[index]
            status = row[arm + "_initial"]
            first_pass = row[arm + "_first_pass"]
            diagnostic = api[arm + "_failure"]
            check(first_pass in ("R0", "R1", "R2", "-") and api[arm] == first_pass,
                  f"First pass mismatch at {arm} row {index}")
            check((first_pass == "R0") == (status == "pass") and
                  diagnostic in failures[status] and (status != "withheld" or first_pass == "-"),
                  f"Initial status mismatch at {arm} row {index}")
            if status == "rdd_metadata":
                metadata_apis.add(index)
                recovered[(arm, first_pass)] += 1
            counts[status] += 1
        total.update(counts)
        print(f"{arm}: {counts['pass']} R0 passes, {counts['withheld']} withheld, "
              f"{counts['compile'] + counts['rdd_metadata']} compilation failures "
              f"({counts['rdd_metadata']} metadata), {counts['runtime']} runtime failures")
    check(total == {"pass": 35, "withheld": 1, "compile": 351,
                    "runtime": 26, "rdd_metadata": 109},
          "Unexpected initial totals")
    check(len(metadata_apis) == 71 and
          recovered == {("O", "R1"): 1, ("O", "R2"): 1, ("O", "-"): 60, ("R", "-"): 47},
          "Unexpected recovery counts")
    compiler = total["compile"] + total["rdd_metadata"]
    print(f"{compiler} of {compiler + total['runtime']} recorded initial failures were compiler errors.")
    print(f"{total['rdd_metadata']} metadata failures across {len(metadata_apis)} APIs. "
          "One passed at R1 and one at R2, both under Original.")
    check_hint_conditions(paired, source, flags, failures)


def check_hint_conditions(paired, source, flags, failures):
    """Use the four conditions that actually enabled hints to measure delivery."""
    total = Counter()
    reached = set()
    receipts = [r for r in rows(paired.with_name("hint-counts.csv")) if r["bank"] == "RDPro Scala"]
    check(len(receipts) == 1, "Expected one set of RDPro delivery counts")
    for arm in ("H", "RH", "AH", "RAH"):
        counts = Counter()
        for row in flags:
            index = int(row["paired_row"])
            api = source[index]
            status = row[arm + "_initial"]
            first_pass = row[arm + "_first_pass"]
            repairs = int(row[arm + "_repairs"])
            seen = int(api[arm + "_seen"])
            check(status in failures and first_pass == api[arm], f"Mismatch at {arm} row {index}")
            check(0 <= seen <= repairs <= 2, f"Invalid repair count at {arm} row {index}")
            check((status in {"pass", "withheld"}) == (repairs == 0) and
                  (first_pass == "R0") == (status == "pass"), f"Invalid R0 at {arm} row {index}")
            if first_pass != "-":
                check(first_pass == f"R{repairs}", f"Invalid stopping round at {arm} row {index}")
            counts[status] += 1
            if seen:
                reached.add(index)
            counts["repairs"] += repairs
            counts["delivered"] += seen
            counts["histories"] += int(seen > 0)
            counts["nonruntime_exposure"] += int(seen and status != "runtime")
        total.update(counts)
        print(f"{arm}: {counts['compile'] + counts['rdd_metadata']} compilation failures, "
              f"{counts['runtime']} runtime failures, {counts['delivered']}/{counts['repairs']} hints")
    for field in ("repairs", "delivered", "histories"):
        check(total[field] == int(receipts[0][field]), f"Mismatch in {field}")
    compiler = total["compile"] + total["rdd_metadata"]
    check((compiler, total["runtime"], total["pass"], total["withheld"]) == (921, 53, 68, 2),
          "Unexpected hint condition totals")
    check(len(reached) == 1, "Unexpected number of APIs reached by hints")
    check(total["nonruntime_exposure"] == 0, "Unexpected hint in a trial without an initial runtime error")
    print(f"With hints enabled: {compiler} of {compiler + total['runtime']} recorded failures at R0 "
          f"were compiler errors. {total['delivered']} of {total['repairs']} repairs received a hint "
          f"across {total['histories']} trials on one API.")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "review-2026-12-27" / "paired-apis.csv")
