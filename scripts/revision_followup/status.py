"""Read-only progress. Settled and reserved usage count against the same ceiling."""

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def worker_state(pid, bank, active):
    if (ROOT / bank / "verified.json").exists():
        return "frozen"
    if not active:
        return "review needed"
    try:
        parent = Path(f"/proc/{pid}")
        children = (parent / "task" / str(pid) / "children").read_text().split()
        for worker in [pid, *children]:
            try:
                for path in Path(f"/proc/{worker}/fd").iterdir():
                    try:
                        if path.readlink().match("provider-slot-*.lock"):
                            return "running"
                    except FileNotFoundError:
                        continue
            except FileNotFoundError:
                continue
        return "queued"
    except OSError:
        return "worker present"


def progress():
    release = read(ROOT / "release.json")
    data = {}
    queue = read(ROOT / "queue.json") if (ROOT / "queue.json").is_file() else {}
    # Older supervisors write the independent outcome separately while the
    # API jobs are still running. Preserve this signal in both report formats.
    outcome = ROOT / "independent-status.json"
    flagged = queue.get("independent_needs_review")
    if flagged is None:
        flagged = read(outcome)["needs_review"] if outcome.is_file() else []
    plan = ROOT / "independent-release.json"
    tasks = read(plan)["problems"] if plan.is_file() else {}
    for bank, n in release["counts"].items():
        root = ROOT / bank
        done = [read(p) for p in (root / "development").glob("*/summary.json")]
        stages = Counter()
        pid = None
        try:
            pid = int((root / "worker.pid").read_text())
            args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            active = bank.encode() in args and any(x.endswith(b"revise.py") for x in args)
        except (FileNotFoundError, ValueError):
            active = False
        for row in done:
            if row["decision"] == "passed":
                stages["R" + str(len(row["history"]) - 1)] += 1
            elif row["decision"] != "unusable_output":
                stages["persistent"] += 1
            stages[row["decision"]] += 1
        pairs = len(list((root / "native").glob("*/pair.json")))
        released = (root / "evaluation-release.json").is_file()
        marker = root / "evaluated.json"
        scored = read(marker) if marker.is_file() else {}
        # A lone D1 or D2 result is a partial task. Only count pairs on
        # the released list, even if other output folders exist.
        planned = set(tasks.get(bank, []))
        arms = list((root / "independent").glob("*/eval_d[12]/result.json"))
        observed = Counter(path.parents[1].name for path in arms)
        task_pairs = sum(observed[t] == 2 for t in planned)
        state = (
            "complete"
            if scored.get("complete") is True and scored.get("targets") == n and pairs == n
            else "review"
            if marker.is_file() or pairs > n
            else "partial"
            if pairs
            else "released"
            if released
            else "waiting"
        )
        data[bank] = dict(
            eligible=n,
            completed=len(done),
            first_pass=stages["R0"],
            after_one=stages["R1"],
            after_two=stages["R2"],
            persistent=stages["persistent"],
            unusable=stages["unusable_output"],
            edits=stages["accepted"],
            state=worker_state(pid, bank, active),
            native_pairs=pairs,
            native_state=state,
            independent_arms=len(arms),
            independent_pairs=task_pairs,
            independent_planned=len(planned),
            check_receipts=len(list((root / "independent").glob("*/controls/*/receipt.json"))),
        )
    ledger = ROOT / "meter/total.json"
    total = read(ledger) if ledger.exists() else None
    return dict(
        as_of=datetime.now(timezone.utc).isoformat(),
        stage=queue,
        independent_needs_review=flagged,
        paused=(ROOT / "STOP").exists(),
        banks=data,
        cap=release["cap_usd"],
        settled=total and total["settled"],
        requests=total and total["requests"],
        dollars_spent_or_held=total["charged_or_held"] / 4e6 if total else None,
    )


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="Print a machine-readable status report."
    )
    args = parser.parse_args()
    if not (ROOT / "release.json").is_file():
        parser.error(
            "No private study release here. See scripts/revision_followup/README.md for offline checks."
        )
    info = progress()
    if args.json:
        print(json.dumps(info))
    else:
        print(
            info["as_of"], "PAUSED" if info["paused"] else info["stage"].get("stage", "Development")
        )
        print(
            "Library        Development       Done    R0   +R1   +R2  Unresolved  Edits   API pairs   Pair state   Task pairs"
        )
        for bank, d in info["banks"].items():
            done = str(d["completed"]) + "/" + str(d["eligible"])
            pairs = f"{d['native_pairs']}/{d['eligible']}"
            tasks = f"{d['independent_pairs']}/{d['independent_planned']}" if d["independent_planned"] else "pending"
            print(
                f"{bank:<15}{d['state']:<14}{done:>9}{d['first_pass']:>6}{d['after_one']:>6}{d['after_two']:>6}{d['persistent']:>10}{d['edits']:>8}{pairs:>12}   {d['native_state']:<12}{tasks:>9}"
            )
        print(
            "R0–R2 are development passes. API and task pairs count saved results for both documents."
        )
        if info["independent_needs_review"]:
            print("Independent worker alerts (check saved pairs on resume):", ", ".join(info["independent_needs_review"]))
        if info["requests"] is None:
            print("No ledger found. Spending and call counts are unknown.")
        else:
            print(
                f"Gemini {info['settled']}/{info['requests']} settled. Estimated charges plus holds USD {info['dollars_spent_or_held']:.4f} / {info['cap']}."
            )
