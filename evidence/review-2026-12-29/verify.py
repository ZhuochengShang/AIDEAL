"""Offline arithmetic checks. Install NumPy, then run python3 verify.py."""
import csv
import hashlib
import math
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parent
if not __debug__:
    raise SystemExit("Run without -O to keep all checks active.")


def rows(name):
    with (ROOT / name).open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def check_hashes():
    for line in (ROOT / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        expected, filename = line.split("  ")
        if Path(filename).name != filename:
            raise ValueError("Manifest entries must refer to files in this folder")
        assert hashlib.sha256((ROOT / filename).read_bytes()).hexdigest() == expected, filename


def paired(matrix):
    # Resample a whole API and all eight outcomes together, within each library.
    groups = defaultdict(list)
    for i, row in enumerate(matrix):
        groups[row["library"]].append(i)
    assert {k: len(v) for k, v in groups.items()} == {
        "RDPro Scala": 261, "Thumbnailator": 221, "SedonaDB": 217, "mir_eval": 178}
    assert [int(r["row"]) for r in matrix] == list(range(1, 878))
    assert all(r[a] in {"R0", "R1", "R2", "no pass"} for r in matrix for a in ARMS)
    passes = {a: np.array([int(r[a] != "no pass") for r in matrix]) for a in ARMS}
    assert [int(passes[a].sum()) for a in ARMS] == [502, 501, 495, 498, 502, 498, 497, 492]
    print("Table 4. Passes in order", *ARMS)
    for library, idx in groups.items():
        print(library, *[int(passes[a][idx].sum()) for a in ARMS])
    comparisons = {a: [("O", a)] for a in ARMS[1:]}
    comparisons.update({
        "Documentation": [("O", "R"), ("A", "RA"), ("H", "RH"), ("AH", "RAH")],
        "Aliases": [("O", "A"), ("R", "RA"), ("H", "AH"), ("RH", "RAH")],
        "Hints": [("O", "H"), ("R", "RH"), ("A", "AH"), ("RA", "RAH")]})
    deltas = {label: np.array([passes[b] - passes[a] for a, b in pairs]).T
              for label, pairs in comparisons.items()}
    rng = np.random.default_rng(20261221)
    boot = np.zeros((2000, len(comparisons)))
    for idx in groups.values():
        sampling = rng.integers(0, len(idx), size=(len(boot), len(idx)))
        for j, diff in enumerate(deltas.values()):
            boot[:, j] += diff[idx].mean(axis=1)[sampling].sum(axis=1)
    ci = np.percentile(boot * 100 / len(matrix), [2.5, 97.5], axis=0).T
    print("All", *[int(passes[a].sum()) for a in ARMS])
    print("Tables 4–5. Comparison, pairs, gains, losses, net, change (pp), 95% interval")
    for (name, d), (low, high) in zip(deltas.items(), ci):
        print(name, d.size, np.sum(d == 1), np.sum(d == -1), np.sum(d),
              f"{d.mean()*100:+.2f} [{low:+.2f}, {high:+.2f}]")
    assert [int(deltas[k].sum()) for k in ("Documentation", "Aliases", "Hints")] == [11,-11,-7]
    assert [int((d == 1).sum()) for d in deltas.values()] == [87,10,1,91,85,85,9,359,38,20]
    assert [int((d == -1).sum()) for d in deltas.values()] == [88,17,5,91,89,90,19,348,49,27]
    print("Figure 5. Original only and Generated only")
    for library, idx in groups.items():
        delta = deltas["R"][idx]
        print(library, (delta == -1).sum(), (delta == 1).sum())
    meta = {int(x["row"]): x for x in matrix}
    assert set(meta) == set(range(1, 878))
    raster = [i for i, x in enumerate(matrix) if x["library"] == "SedonaDB"
              and x["raster"] == "1"]
    assert len(raster) == 68 and [passes[k][raster].sum() for k in ("O","R","AH")] == [20,44,14]
    targets = [i-1 for i, x in meta.items() if x["alias_mapping"] == "1"]
    assert len(targets) == 13 and (deltas["A"][targets] == 1).sum() == 0
    rdd = [passes[a][i-1] for i, m in meta.items() for a in ("O","R") if m["rdd_metadata_"+a]=="1"]
    assert len(rdd) == 109 and sum(rdd) == 2


def costs(matrix):
    # A withdrawn pass is not a pass, even though execution stopped there.
    chains = defaultdict(list)
    for x in rows("requests.csv"):
        chains[int(x["row"]), x["arm"]].append(x)
    assert set(chains) == {(i, a) for i in range(1, 878) for a in ARMS}
    assert all(1 <= len(trial) <= 3 for trial in chains.values())
    calculated = defaultdict(Counter)
    for (i, arm), trial in chains.items():
        api = matrix[i-1]
        assert [int(x["round"]) for x in trial] == list(range(len(trial)))
        assert all((x["outcome"] == "pass") == (x["stage"] == "pass") for x in trial)
        assert all(x["outcome"] == "failure" for x in trial[:-1])
        first = "R"+trial[-1]["round"] if trial[-1]["outcome"] == "pass" else "no pass"
        assert first == api[arm]
        for lib in [api["library"].lower().replace(" ","_"), "ALL"]:
            total = calculated[lib,arm]
            total["tests"] += 1
            total["passed"] += first != "no pass"
            for item in trial:
                rd = "R" + item["round"]
                total[rd] += 1
                total["first_pass_"+rd] += rd == first
                total["input"] += int(item["input"])
                total["output"] += int(item["output"])
                total["call"] += 1
                total["seconds"] += float(item["model_s"]) + float(item["execution_s"])
    print("First passes by round: condition R0 R1 R2, all APIs")
    for a in ARMS:
        print(a, *[calculated["ALL", a]["first_pass_R" + str(t)] for t in range(3)])
    print("Table 8. Calls, input/API, output/API, seconds/API, estimated USD")
    assert len(calculated) == len(rows("costs.csv")) == 40
    for x in rows("costs.csv"):
        v = calculated[x["bank"], x["arm"]]
        for k in v:
            assert math.isclose(v[k], float(x[k]), rel_tol=1e-9), (k,x["bank"],x["arm"])
        usd = (v["input"] + 6*v["output"]) / 4_000_000
        assert abs(usd-float(x["usd"])) < 1e-9
        if x["bank"] == "ALL":
            print(x["arm"], v["call"], round(v["input"]/877), round(v["output"]/877),
                  round(v["seconds"]/877,1), f"{usd:.2f}")
    assert sum(calculated["ALL",a]["call"] for a in ARMS) == 14999
    assert sum(calculated["ALL",a]["call"]-877 for a in ("H","RH","AH","RAH")) == 3995
    author = rows("authoring.csv")
    assert sum(int(x["entries"]) for x in author) == 881
    price = sum(int(x["input"]) + 6*int(x["output"]) for x in author) / 4_000_000
    totals = {x["arm"]:float(x["usd"]) for x in rows("costs.csv") if x["bank"]=="ALL"}
    assert math.ceil(price / (totals["O"]-totals["R"])) == 10
    print("Authoring cost",price)
    print("Input and model cost savings of R relative to O")
    input_savings = 1 - calculated["ALL","R"]["input"] / calculated["ALL","O"]["input"]
    model_savings = 1 - totals["R"] / totals["O"]
    print(f"{input_savings:.1%} of input tokens, {model_savings:.1%} of model cost")
    print("RQ4. Cost and additional successes by round")
    requests = rows("requests.csv")
    cumulative = successes = 0
    for rnd, expected in enumerate([(7016,2497),(4515,1042),(3468,446)]):
        current = [x for x in requests if int(x["round"]) == rnd]
        first = [x for x in current if x["outcome"] == "pass"]
        assert (len(current), len(first)) == expected
        usd_round = sum(int(x["input"]) + 6*int(x["output"]) for x in current) / 4_000_000
        cumulative += usd_round
        successes += len(first)
        print(f"R{rnd} {len(first)}/{len(current)} for USD {usd_round:.2f}, "
              f"cumulative {successes}/7016 ({100*successes/7016:.1f}%) for USD {cumulative:.2f}")
        if rnd == 2:
            unique = {x["row"] for x in first}
            prior = {x["row"] for x in requests if x["outcome"] == "pass" and int(x["round"]) < 2}
            assert len(unique) == 126 and len(unique-prior) == 68
            print(f"R2 adds passes on {len(unique)} APIs, including {len(unique-prior)} with no previous pass in any configuration.")
            print(f"Model cost increase vs stopping after R1 {100*usd_round/(cumulative-usd_round):.1f}%")
    print("Table 9. Library, R1 and R2 successes per attempt, unresolved and share")
    for b in ["rdpro_scala","thumbnailator","sedonadb","mir_eval","ALL"]:
        v = sum((calculated[b,a] for a in ARMS), Counter())
        remaining = v["R1"] - v["first_pass_R1"] - v["first_pass_R2"]
        print(b, f"{v['first_pass_R1']}/{v['R1']}", f"{v['first_pass_R2']}/{v['R2']}",
              remaining, f"{100*remaining/v['R1']:.1f}%")


def other_workloads():
    fixed = rows("fixed-tasks.csv")
    assert len(fixed) == 38
    assert Counter((x["original"]!="Failed", x["generated"]!="Failed") for x in fixed) == {
        (True,True):24,(True,False):3,(False,True):3,(False,False):8}
    print("Table 6. Cumulative puzzle passes R0 to R2")
    puzzles = rows("puzzles.csv")
    assert len({(x["puzzle"],x["aliases"],x["prompt"]) for x in puzzles}) == len(puzzles) == 124
    assert len({x["puzzle"] for x in puzzles}) == 31
    for mode,alias,expected in [("guided","0",25),("guided","1",22),
                                ("discovery","0",6),("discovery","1",20)]:
        sample = [x for x in puzzles if (x["prompt"],x["aliases"]) == (mode,alias)]
        result = [sum(x["accepted"] in ("R0","R1","R2")[:k] for x in sample) for k in [1,2,3]]
        assert len(sample) == 31 and result[-1] == expected
        print(mode,alias,*result)
    print("Table 6. Final puzzle passes, guided without/with and discovery without/with")
    for field, keys in [("library",["rdpro","thumbnailator","mir_eval","sedonadb","mdanalysis","tslearn"]),
                        ("level",["easy","medium","hard"])]:
        for key in keys:
            group = [x for x in puzzles if x[field] == key]
            print(key,len(group)//4,*[sum(x["accepted"]!="Failed" for x in group
                if x["prompt"]==mode and x["aliases"]==alias)
                for mode in ["guided","discovery"] for alias in ["0","1"]])
    all_apis = rows("revision.csv")
    edited = [x for x in all_apis if x["edited"] == "1"]
    print("Table 7. First attempts, Generated and Revised")
    for sample, suffix, expected in [(all_apis,"_pass",[2711,1117,1156]),
                                     (edited,"_pass",[85,10,53]),
                                     (rows("transfer.csv"),"",[62,26,44])]:
        values = [len(sample)] + [sum(int(x[a+suffix]) for x in sample) for a in ["generated","revised"]]
        assert values == expected
        print(*values)
    same = [r for r in all_apis if r["edited"] == "0"]
    assert len(same) == 2626
    assert all(x["same_prompt"] == "1" for x in same)
    def contrasts(group, suffix):
        changes = [int(x["revised"+suffix]) - int(x["generated"+suffix]) for x in group]
        return changes.count(1), changes.count(-1)

    assert contrasts(same, "_pass") == (1, 5)
    assert contrasts(edited, "_pass") == (50, 7)
    tr = rows("transfer.csv")
    assert contrasts(tr, "") == (20, 2)
    gained = [x for x in tr if x["prior_change"] == "1"]
    assert len(gained) == 40 and contrasts(gained, "") == (17, 1)
    print("Library • all (n, G, revised) • edited • transfer")
    proposals = rows("proposals.csv")
    for col in list(proposals[0])[1:]:
        assert sum(int(x[col]) for x in proposals[:-1]) == int(proposals[-1][col])
    for rec in proposals[:-1]:
        bank = rec["Library"]
        q = {k:int(v) for k,v in rec.items() if k != "Library"}
        assert q["Author_requests"] == q["Rejected_before_execution"] + q["Tested_proposals"]
        assert q["Tested_proposals"] == q["Example_failed"] + q["Insufficient_value_variation"] + q["Accepted_edits"]
        tests = [r for r in all_apis if r["library"] == bank]
        edits = [r for r in edited if r["library"] == bank]
        key = bank.removesuffix(" SQL").lower().replace(" ", "_")
        fresh = [r for r in tr if r["library"] == key]
        assert len(edits) == q["Accepted_edits"] and len(tests) == q["Eligible_APIs"]
        assert len(fresh) <= len(edits)
        def scores(sample, suffix):
            return [len(sample)] + [sum(int(x[a+suffix]) for x in sample) for a in ["generated","revised"]]
        print(bank, *scores(tests, "_pass"), *scores(edits, "_pass"), *scores(fresh, ""))
    print("Separate five-task comparison • Generated, Revised, ReadMe.LLM adaptation")
    for model in ["gemini-3.1-flash-lite", "gemini-3.8-flash"]:
        totals = []
        for doc in ["Generated", "Revised", "ReadMe.LLM adaptation"]:
            subset = [x for x in rows("replications.csv") if x["model"]==model and x["document"]==doc]
            assert len(subset) == 5 and all(x["n"] == "3" for x in subset)
            totals.append(sum(int(x["passes"]) for x in subset))
        assert totals == ([6,9,9] if model == "gemini-3.1-flash-lite" else [11,11,15])
        print(model, *totals)


def diagnostics(matrix):
    api = {x["row"]: x for x in matrix}
    sql = {k for k, x in api.items() if x["library"] == "SedonaDB"}
    assert sum((api[k]["O"]=="R0") != (api[k]["R"]=="R0") for k in sql) == 54
    rasters = {k for k,x in api.items() if x["raster"] == "1"}
    calls = {(x["row"],x["arm"]):x for x in rows("raster-calls.csv")}
    assert len(calls) == 544 and rasters <= sql

    def passes(keys, arm, initial):
        return sum(api[k][arm] == "R0" if initial else api[k][arm] != "no pass" for k in keys)

    print("SedonaDB • RS_FromPath mentioned in O/R, APIs, GeoTiff calls, passes at R0, passes by R2")
    groups = defaultdict(set)
    for k in rasters:
        pair = "".join(calls[k, a]["doc_path"] for a in ["O", "R"])
        groups[pair].add(k)
    assert {k:len(v) for k,v in groups.items()} == {"01":38, "00":26, "11":4}
    for pair in ["01", "00", "11", "all"]:
        keys = groups[pair] if pair != "all" else rasters
        geo = [sum(int(calls[k, a]["fromgeotiff"]) for k in keys) for a in ["O", "R"]]
        counts = [passes(keys, a, initial) for initial in (True, False) for a in ["O", "R"]]
        print(pair, len(keys), *geo, *counts)
    wins = []
    for a, b in [("O","R"),("A","RA"),("H","RH"),("AH","RAH")]:
        assert all(calls[k,a]["doc_path"] == calls[k,"O"]["doc_path"] and
                   calls[k,b]["doc_path"] == calls[k,"R"]["doc_path"] for k in rasters)
        assert [passes(groups["01"], arm, True) for arm in [a,b]] == [1,19]
        assert [passes(groups["00"], arm, True) for arm in [a,b]] == [4,1]
        assert all(api[k][a]=="no pass" or api[k][b]!="no pass" for k in groups["01"])
        wins.append(passes(groups["01"], b, False)-passes(groups["01"], a, False))
    assert wins == [26, 28, 25, 30]
    print("Gains in the same 38 targets across four settings", *wins)

    records = rows("requests.csv")
    hints = [r for r in records if r["hint"] == "1"]
    assert all("H" in r["arm"] and int(r["round"]) > 0 for r in hints)
    exposed = {(r["row"], r["arm"]) for r in hints}
    assert (len(hints), len(exposed), len({i for i, _ in exposed})) == (14, 12, 4)
    changed = {(i, a) for i, x in api.items() for a in ["H", "AH", "RH", "RAH"]
               if (x[a]=="no pass") != (x[a[:-1] or "O"]=="no pass")}
    assert len(changed) == 47 and len(changed-exposed) == 45
    print("Hint deliveries, exposed trials, changes without delivery", len(hints),len(exposed),len(changed-exposed))

    # Compare terminal compiler failures, then eventual passes after shared initial errors.
    jvm = {k for k, x in api.items() if x["library"] in ("RDPro Scala", "Thumbnailator")}
    stages = defaultdict(dict)
    for x in records:
        stages[x["row"],x["arm"]][int(x["round"])] = x["stage"]
    start, end = {}, {}
    for arm in ["O", "R"]:
        start[arm] = {k for k in jvm if stages[k,arm][0] == "compile"}
        end[arm] = {k for k in jvm if stages[k,arm][max(stages[k,arm])] == "compile"}
        print("Java and Scala", arm, "compile failures at R0 and end",len(start[arm]),len(end[arm]))
    shared = start["O"] & start["R"]
    assert len(shared) == 304
    passed = {a:{k for k in shared if api[k][a] != "no pass"} for a in ["O","R"]}
    for label, sets, expected in [("Terminal compiler error",end,(37,64)),
                                  ("Pass among 304 initial compile failures",passed,(36,25))]:
        x, y = len(sets["O"]-sets["R"]), len(sets["R"]-sets["O"])
        assert (x,y) == expected
        p = min(1, 2*sum(math.comb(x+y,k) for k in range(min(x,y)+1))/2**(x+y))
        print(label, "O only, R only, exact McNemar p", x,y,round(p,5))


ARMS = "O R A H RAH RA RH AH".split()
if __name__ == "__main__":
    check_hashes()
    matrix = rows("api-pairs.csv")
    paired(matrix)
    diagnostics(matrix)
    other_workloads()
    costs(matrix)
