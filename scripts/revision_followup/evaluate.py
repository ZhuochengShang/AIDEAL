"""Release and run fresh D1 and revised README microbenchmarks at R0 only.

The two calls see the same target, task, fixture roles and execution policy.
The agent supplies the example and checks. Keep native acceptance separate
from the independently scored problems in independent.py.
"""

import argparse
import fcntl
import os
from contextlib import ExitStack

import meter
import native as n
from native import ROOT, immutable, key, public, read, require
from revise import (
    check,
    checked_result,
    clean_response,
    fingerprint,
    render,
    revised_entry,
)

STAGES = ("eval_d1", "eval_d2")
SHARDS = 3


def verify_witness(result, api):
    """After the receipt hashes pass, check the target witness against stdout."""
    if result["passed"]:
        loc = ROOT / result["path"]
        marker = "__CHECK__ " + api + " "
        require(
            result["status"] == "pass"
            and result["rc"] == 0
            and read(loc / "execution.json")["exit_code"] == 0
            and result["witness"]
            and not n.SKIP.search(result["witness"])
            and any(
                line.startswith(marker) and line[len(marker) :].strip() == result["witness"]
                for line in (loc / "stdout.txt").read_text(errors="replace").splitlines()
            ),
            "Invalid example witness",
        )


def validate_bank(bank):
    """Reconstruct every replacement and verify execution evidence for all edits."""
    root = ROOT / bank
    verified = read(root / "verified.json")
    ids = read(root / "eligible.json")
    doc = root / "D2.md"
    require(
        verified["complete"]
        and verified["bank"] == bank
        and verified["document"] == fingerprint(doc),
        "Incomplete or changed document",
    )
    old, entries = n.sections((root / "D1.md").read_text())
    header, new = n.sections(doc.read_text())
    require(header == old and list(entries) == list(new), "Changed inventory")
    changes = {a for a in entries if entries[a] != new[a]}
    require(changes == set(verified["changes"]) and changes <= set(ids), "Unverified changes")
    require(
        ids and len({key(a) for a in ids}) == len(ids) and set(ids) <= entries.keys(),
        "Missing or duplicate evaluation targets",
    )
    release = fingerprint(ROOT / "release.json")
    for api in ids:
        base = root / "development" / key(api)
        record = read(base / "summary.json")
        require(
            record.get("release") == release
            and record["api"] == api
            and (api in changes) == (record["decision"] == "accepted"),
            "Case mismatch",
        )
        if api not in changes:
            continue
        require(
            len(record["history"]) == 3
            and "pass" not in record["history"]
            and record["edit"] == new[api],
            "Ineligible revision",
        )
        for index in range(3):
            attempt = base / f"R{index}"
            raw = meter.answer(read(attempt / "response.json"))
            result = checked_result(attempt, raw, ROOT)
            require(
                raw and not result["passed"] and record["history"][index] == result["category"],
                "Development did not fail at all three rounds",
            )
        author = base / "author"
        prop = clean_response(meter.answer(read(author / "response.json")), bank, api)
        require(
            prop and revised_entry(bank, api, entries[api], prop) == new[api],
            "Published entry does not match proposal",
        )
        witnesses = set()
        for i, code in enumerate(prop["examples"], 1):
            result = checked_result(author / f"example-{i}", code, ROOT)
            require(result["passed"], "Example verification failed")
            verify_witness(result, api)
            witnesses.add(result["witness"])
        require(len(witnesses) >= 2, "No variation in example witnesses")
    return ["native-" + key(a) for a in ids]


def freeze(bank=None):
    """Bank-local releases never change when another library finishes."""
    dev, dev_id = meter.release("release.json")
    require(bank is None or bank in meter.BANKS, "Unknown bank")
    tasks, files = {}, {}
    for name in sorted(meter.BANKS if bank is None else [bank]):
        ids = validate_bank(name)
        require(len(ids) == dev["counts"][name], "Incomplete bank")
        inputs = ["evaluate.py"] + [
            name + "/" + p
            for p in ("verified.json", "D1.md", "D2.md", "eligible.json", "inventory.json")
        ]
        hashes = {p: fingerprint(ROOT / p) for p in inputs}
        immutable(
            ROOT / name / "evaluation-release.json",
            dict(
                model=meter.MODEL,
                cap_usd=meter.CAP_USD,
                problems={name: ids},
                development=dev_id,
                repairs=0,
                files=hashes,
            ),
        )
        files.update(hashes)
        tasks[name] = ids
    if bank is None:
        require(sum(map(len, tasks.values())) == 2711, "Incomplete evaluation list")
        immutable(
            ROOT / "evaluation-release.json",
            dict(
                model=meter.MODEL,
                cap_usd=meter.CAP_USD,
                problems=tasks,
                development=dev_id,
                repairs=0,
                files=files,
            ),
        )


def order(api):
    return STAGES if int(key(api)[-1], 16) % 2 else STAGES[::-1]


def variant(template, original, revised):
    # Only the selected entry may differ in a prompt. Both use fresh requests
    # and contain no development instructions, program or diagnostic.
    prefix = "Documentation:\n" + public(original)
    require(template["user"].startswith(prefix), "Unexpected document retrieval")
    return {
        "system": template["system"],
        "user": "Documentation:\n" + public(revised) + template["user"][len(prefix) :],
    }


def trial(env, bank, api, folder, stage, prompt):
    # A completed verdict may never cause a new paid call after file loss.
    if (folder.parent / "pair.json").exists() or (folder / "verdict.json").exists():
        require(
            (folder / "request.json").is_file() and (folder / "response.json").is_file(),
            "Missing paired request or response",
        )
    raw = meter.ask(
        bank, "native-" + key(api), stage, folder, prompt["system"], prompt["user"], 8192
    )
    if not raw:
        return {"passed": False, "category": "generation_invalid"}
    result = check(env, bank, api, raw, folder)
    verify_witness(result, api)
    return {"passed": result["passed"], "category": result["category"]}


def document_config(env, document):
    """One pinned engine per process. Separate configuration per document."""
    from copy import deepcopy

    from aideal.readme_format import parse_readme

    engine, ctl, cfg, launch, baseline, _, routes = env
    revised = deepcopy(cfg)
    revised.llm_readme = document
    revised.raw["files"]["llm_readme"] = str(document)
    entries = {entry.name: entry.body for entry in parse_readme(document)}
    require(entries.keys() == baseline.keys(), "Document changed API coverage")
    return (
        engine,
        ctl,
        revised,
        dict(launch, document=ctl.bind(document)),
        baseline,
        entries,
        routes,
    )


def finish_if_complete(root, ids, identity):
    """The last partition publishes the bank marker after checking every pair."""
    with (root / "finish.lock").open("a") as marker:
        fcntl.flock(marker, fcntl.LOCK_EX)
        expected = {key(api): api for api in ids}
        present = {p.parent.name for p in (root / "native").glob("*/pair.json")}
        require(present <= expected.keys(), "Unexpected native pair")
        if len(present) != len(expected):
            require(not (root / "evaluated.json").exists(), "Missing completed pair")
            return
        for token, api in expected.items():
            path = root / "native" / token / "pair.json"
            pair = read(path)
            require(
                path.resolve() == path
                and pair["api"] == api
                and pair["release"] == identity
                and set(pair["results"]) == set(STAGES)
                and all(
                    type(r["passed"]) is bool and r["category"] for r in pair["results"].values()
                ),
                "Unverified native pair",
            )
        immutable(root / "evaluated.json", dict(complete=True, targets=len(ids), release=identity))


def run(bank, shard=None):
    """Keep both arms of each API in the same isolated worker process."""
    require(
        bank in meter.BANKS and (shard is None or shard in range(SHARDS)), "Invalid bank or shard"
    )
    root = ROOT / bank
    with ExitStack() as stack:
        # Legacy one-process runs exclude every partition. Distinct partitions
        # share the bank lock and own disjoint manifest positions exclusively.
        lock = stack.enter_context((root / "evaluation.lock").open("a"))
        fcntl.flock(lock, (fcntl.LOCK_EX if shard is None else fcntl.LOCK_SH) | fcntl.LOCK_NB)
        if shard is not None:
            part = stack.enter_context((root / f"evaluation-{shard}.lock").open("a"))
            fcntl.flock(part, fcntl.LOCK_EX | fcntl.LOCK_NB)
        stack.enter_context(meter.worker_lease())
        _, dev_id = meter.release("release.json")
        manifest, identity = meter.release(bank + "/evaluation-release.json")
        require(
            manifest["development"] == dev_id
            and manifest["repairs"] == 0
            and manifest["problems"] == {bank: validate_bank(bank)},
            "Evaluation drift",
        )
        env1, ids, *_ = n.setup(bank)
        require(
            ["native-" + key(api) for api in ids] == manifest["problems"][bank],
            "Changed native inventory",
        )
        env2 = document_config(env1, root / "D2.md")
        require(env1[4] == env2[4], "D1 source changed")
        envs = dict(zip(STAGES, (env1, env2)))
        for index, api in enumerate(ids, 1):
            if shard is not None and (index - 1) % SHARDS != shard:
                continue
            folder = root / "native" / key(api)
            require(
                folder.resolve() == folder and not (ROOT / "STOP").exists(),
                "Invalid pair path or stopped",
            )
            base = render(env1, bank, api, folder)
            result = {}
            for stage in order(api):
                require(not (ROOT / "STOP").exists(), "Paused")
                msg = variant(base, env1[4][api], envs[stage][5][api])
                result[stage] = trial(envs[stage], bank, api, folder / stage, stage, msg)
            changed = env1[4][api] != env2[5][api]
            immutable(
                folder / "pair.json",
                dict(api=api, changed=changed, results=result, release=identity),
            )
            print(bank, index, api, "changed" if changed else "repeat", result, flush=True)
        finish_if_complete(root, ids, identity)


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["freeze", "run"])
    p.add_argument("--bank", choices=sorted(meter.BANKS))
    p.add_argument("--shard", type=int, choices=range(SHARDS))
    a = p.parse_args()
    if a.command == "freeze":
        require(a.shard is None, "Freeze a bank before partitioning")
        freeze(a.bank)
    else:
        require(a.bank, "Choose a bank")
        run(a.bank, a.shard)
