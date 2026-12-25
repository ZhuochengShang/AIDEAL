"""Start native pairs when each bank verifies. Keep the holdout gate global.

A restart resumes saved work. An ambiguous provider receipt or an unverified
document blocks the next stage. A single owner supervises up to three workers.
"""

import concurrent.futures as futures
import fcntl
import os
import subprocess
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

import meter
from evaluate import SHARDS
from meter import HERE, read, require, save
from runtime_layout import directory

BANKS = ("mdanalysis", "rdpro_scala", "tslearn", "thumbnailator", "mir_eval", "sedonadb")


def flag(state, **info):
    row = dict(stage=state, updated=datetime.now(timezone.utc).isoformat(), **info)
    save(HERE / "queue.json", row)
    print(row, flush=True)


def command(script, *args, label):
    require(not (HERE / "STOP").exists(), "Meter paused")
    env = dict(os.environ)
    if script == "independent.py":
        env["PYTHONPATH"] = str(directory("checker_source"))
    with (HERE / (label + ".log")).open("a") as log:
        return subprocess.run(
            [sys.executable, "-B", script, *args],
            env=env,
            cwd=HERE,
            stdout=log,
            stderr=subprocess.STDOUT,
        ).returncode


def alive(bank):
    try:
        pid = int((HERE / bank / "worker.pid").read_text())
        cmd = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        return (
            any(Path(os.fsdecode(arg)).name == "revise.py" for arg in cmd) and bank.encode() in cmd
        )
    except (FileNotFoundError, ProcessLookupError):
        return False


def audit_independent():
    """No evaluation case, fixture or feedback may enter development."""
    tasks = read(HERE / "public-tasks.json")
    require(len(tasks) == len({x["task"] for x in tasks}) == 78, "Unexpected task list")
    for task in tasks:
        (api,) = task["targets"]
        base = HERE / task["bank"] / "development" / meter.digest(api.encode())[:20]
        goal = task["prompt"].splitlines()[1].strip()
        require(goal and len(goal) > 8, "Missing public goal")
        for request in base.glob("*/request.json"):
            text = request.read_text()
            require(task["task"] not in text and goal not in text, "Review possible overlap")
    require(
        command("independent.py", "--freeze", label="independent-validation") == 0,
        "Review independent controls or document exposure",
    )
    file = HERE / "independent-proposal.json"
    p = read(file)
    require(
        p["requests"] == 156
        and p["cap_usd"] == 30
        and p["model"] == meter.MODEL
        and set(p["problems"]) == set(BANKS)
        and all(p["problems"].values())
        and sum(map(len, p["problems"].values())) == 78
        and p["max_tokens"] == 4096,
        "Unexpected independent scope",
    )
    return meter.digest(file.read_bytes())


def check_plan(hashes):
    require(not (HERE / "STOP").exists(), "Meter paused")
    require(
        all(meter.digest((HERE / name).read_bytes()) == digest for name, digest in hashes.items()),
        "Follow-up files changed while waiting",
    )


def schedule(hashes):
    """Only subprocesses modify engine state. Each uses a shared lab lease."""
    waiting = set(BANKS)
    pending = deque()
    active = {}
    failed = set()
    independent = []
    audited = False
    with futures.ThreadPoolExecutor(max_workers=SHARDS) as pool:
        while waiting or pending or active:
            check_plan(hashes)
            for task in list(active):
                if task.done():
                    bank, shard = active.pop(task)
                    if task.result() != 0:
                        if shard is None:
                            independent.append(bank)
                        else:
                            failed.add(bank)
            ready = [b for b in BANKS if b in waiting and (HERE / b / "verified.json").is_file()]
            for bank in ready:
                waiting.remove(bank)
                if command(
                    "evaluate.py", "freeze", "--bank", bank, label=bank + "/native-validation"
                ):
                    failed.add(bank)
            # Round-robin across banks released together. The same three
            # workers can divide a large library once the others drain.
            pending.extend((b, k) for k in range(SHARDS) for b in ready if b not in failed)
            if not waiting and not audited:
                check_plan(hashes)
                try:
                    require(
                        command("evaluate.py", "freeze", label="native-validation") == 0,
                        "Failed global validation. Independent tasks withheld.",
                    )
                    token = audit_independent()
                except Exception as exc:
                    independent.append("review required: " + str(exc))
                else:
                    pending.extendleft((b, None) for b in reversed(BANKS))
                audited = True
            while pending and len(active) < SHARDS:
                check_plan(hashes)
                bank, shard = pending.popleft()
                if shard is None:
                    job = pool.submit(
                        command,
                        "independent.py",
                        "--run",
                        token,
                        "--bank",
                        bank,
                        label=bank + "/paired-independent",
                    )
                elif bank in failed:
                    continue
                else:
                    job = pool.submit(
                        command,
                        "evaluate.py",
                        "run",
                        "--bank",
                        bank,
                        "--shard",
                        str(shard),
                        label=f"{bank}/paired-native-{shard}",
                    )
                active[job] = (bank, shard)
            stopped = [b for b in sorted(waiting) if not alive(b)]
            stage = "development" if waiting else "paired-R0"
            flag(
                "development-needs-review" if stopped else stage,
                waiting=sorted(waiting),
                stopped=stopped,
                submitted=list(active.values()),
                independent_needs_review=list(independent),
                native_needs_review=sorted(failed),
            )
            if active:
                futures.wait(active, timeout=30, return_when=futures.FIRST_COMPLETED)
            elif waiting:
                time.sleep(30)
    check_plan(hashes)
    for bank in BANKS:
        if not (HERE / bank / "evaluated.json").is_file():
            failed.add(bank)
    save(HERE / "independent-status.json", {"needs_review": independent})
    flag(
        "review" if independent or failed else "complete",
        independent_needs_review=independent,
        native_needs_review=sorted(failed),
    )


def main():
    os.umask(0o077)
    with (HERE / "queue.lock").open("a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        meter.release("release.json")
        dry = (HERE / "pair-verified.log").read_text().splitlines()
        require(
            sorted(dry) == sorted(b + " R0 pair preflight OK, zero calls" for b in BANKS),
            "Missing native paired preflight",
        )
        future = (
            "continue_study.py",
            "evaluate.py",
            "independent.py",
            "paired_preflight.py",
            "replay_discovery_jvm.py",
            "public-tasks.json",
            "holdout-audit.json",
        )
        hashes = {f: meter.digest((HERE / f).read_bytes()) for f in future}
        policy = HERE / "queue-inputs.json"
        if not policy.exists():
            save(policy, hashes)
        require(read(policy) == hashes, "Follow-up plan changed")
        schedule(hashes)


if __name__ == "__main__":
    if not (HERE / "release.json").is_file():
        raise SystemExit(
            "Study release required. See scripts/revision_followup/README.md for offline checks."
        )
    try:
        main()
    except BlockingIOError:
        raise SystemExit("Another supervisor owns this queue.")
    except Exception as exc:
        flag("paused", reason=str(exc))
        raise
