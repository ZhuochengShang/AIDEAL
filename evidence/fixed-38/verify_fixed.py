"""Recalculate cumulative Study 3 passes from paired task outcomes."""
from collections import Counter
import csv
import hashlib
from pathlib import Path

CSV = Path(__file__).with_name("fixed-tasks.csv")
SHA = "4db3edb69ce0044b7b7f7d2b2ec5afee300b930dca3ec9041724e677d3544fb1"
DOCS = ("original", "generated", "pilot")
RD = "RDPro Scala"
GROUPS = {
    ("SedonaDB","Micro"): (8, (8,8,8), (8,8,8), None),
    ("SedonaDB","Guided"): (8, (8,8,8), (8,8,8), None),
    ("Thumbnailator","Micro"): (1, (1,1,1), (1,1,1), None),
    ("Thumbnailator","Discovery"): (1, (1,1,1), (1,1,1), None),
    (RD,"Micro"): (10, (3,4,5), (2,3,3), (4,6,6)),
    (RD,"Guided"): (10, (4,4,4), (1,5,6), (5,6,7)),
}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def rounds(rows, key):
    counts = Counter(r[key] for r in rows)
    if counts[""]:
        check(counts[""] == len(rows), "Incomplete assignment")
        return None
    check(set(counts) <= {"R0","R1","R2","Failed"}, "Unknown outcome")
    return tuple(sum(counts["R"+str(j)] for j in range(i+1)) for i in range(3))


def main():
    raw = CSV.read_bytes().replace(b"\r\n",b"\n")
    check(hashlib.sha256(raw).hexdigest() == SHA, "File changed")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    check(reader.fieldnames == ["library","task_type",*DOCS], "Wrong fields")
    rows = list(reader)
    check(len(rows) == 38, "Task count")
    print("Group | Tasks | Original | Generated | Pilot (cumulative R0, R1, R2)")
    for (bank, kind), expected in GROUPS.items():
        group = [r for r in rows if r["library"] == bank and r["task_type"] == kind]
        values = (len(group), *(rounds(group, k) for k in DOCS))
        check(values == expected, bank + " " + kind)
        print(bank, kind, *values, sep=" | ")
    rd = [r for r in rows if r["library"] == RD]
    total = [rounds(rows, d) for d in DOCS[:2]]
    check(total == [(25,26,27),(21,26,27)], "Study 3 totals")
    check([rounds(rd,d) for d in DOCS] == [(7,8,9),(3,8,9),(9,12,13)], "RDPro totals")
    pairs = Counter((r["original"] != "Failed", r["generated"] != "Failed") for r in rd)
    check(pairs == {(True,True):6, (True,False):3, (False,True):3, (False,False):8}, "RDPro pairs")
    check(all(r["pilot"] != "Failed" for r in rd if r["generated"] != "Failed"), "Pilot losses")
    check(Counter(r["pilot"] for r in rd if r["generated"] == "Failed") == {"R0":4, "Failed":7}, "Pilot gains")
    calls = [sum({"R0":1, "R1":2, "R2":3, "Failed":3}[r[k]] for r in rd) for k in DOCS]
    check(calls == [45,49,39], "RDPro program attempts")
    print("All 38 tasks, Original and Generated", *total)
    print("The 20 RDPro tasks, Original, Generated and Pilot", *(rounds(rd,d) for d in DOCS))
    print("Verified 96 task and document pairs. No model calls or program execution.")


if __name__ == "__main__":
    main()
