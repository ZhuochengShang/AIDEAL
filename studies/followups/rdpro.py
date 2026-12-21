"""Offline replay for the RDPro Scala regeneration comparison.

Select every checked Original R0 failure, retaining its complete repair chain.
Only the original provider request can be reused for a fresh generation.
Verify the saved study with its own release in a clean Python process, then
recheck saved programs on the unchanged network-isolated Scala checker.
"""
from concurrent.futures import ThreadPoolExecutor
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


REPLICATION = "rdpro-replication-2026-12-19"
ARM = "Original README"
CLOSEOUT = "0530dee926ee919d1008972ed05e8d17a0ac53c3a77489ac28f4a196f05440fb"
RESULTS = "3fdc6f5924ddcdc9d71a5f5cb850a6d8c5863b56b25b69a2214e2f237f9d5a19"
WRAPPER = "c49053a923e21dde347757eed90e232c4bc6bc4376df57c04c6d451cf8c35e98"
BWRAP = "02326bd3e49cd7e6bd16cb387e97d40c76bb775c8602c26a2bbb2f2a6e82161c"
CHECKER = {
    "checker.py": "d448841cc58ecdc6ca23405d0c437d656863a6a1757dfbe7dd2ebfab50c1393b",
    "check_scala.py": "8fb5444fb51783c02026ec509260de3043e336ed593199f52377d89223d84607",
    "contracts.py": "d8998c210736f5863ceab6f9c7a3273ab3d50a56843fab24683adfb89a196cca",
    "support_build.py": "0235a13957e05c6833b8d9072671b26caa577525b1c8d6b0cc3b050bf8f8622b",
}
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "TZ": "UTC"}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def read(path):
    return json.loads(Path(path).read_bytes())


def verdict(payload):
    keys = ("execution_pass", "oracle_pass", "target_reached")
    require(payload["status"] == "checked" and all(type(payload[k]) is bool for k in keys),
            "Missing RDPro checker verdict")
    passed = all(payload[k] for k in keys)
    require(payload["stage"] in {"compile", "runtime", "api", "output", "pass"}
            and passed == (payload["stage"] == "pass"), "Conflicting checker status")
    return dict(passed=passed, status=payload["stage"], public_feedback=payload["public_feedback"],
                **{k: payload[k] for k in keys})


def saved_round(item):
    provider, = item["providers"]
    execution, = item["executions"]
    pf, ef = provider["files"], execution["files"]
    raw = read(pf["process.json"]["path"])["payload"]
    proc = read(ef["process.json"]["path"])
    require(raw["model_version"] == "gemini-3.1-flash-lite" and
            raw["solution_state"]["executable"], "Unexpected historical model or completion")
    code = read(ef["request.json"]["path"])["code"]
    return dict(verdict(proc["payload"]), code=code, checked=True, usage=raw["usage"],
                model_seconds=raw["provider_wall_seconds"], check_seconds=proc["seconds"],
                request_sha256=pf["request.json"]["sha256"],
                response_sha256=pf["process.json"]["sha256"],
                checker_sha256=ef["process.json"]["sha256"])


def eligible(attempts):
    """Select exclusively on R0. Later successes must stay in the cohort."""
    require(attempts and attempts[0]["checked"], "Missing checked initial attempt")
    if attempts[0]["passed"]:
        return False
    require(2 <= len(attempts) <= 3 and all(r["checked"] for r in attempts)
            and not any(r["passed"] for r in attempts[:-1])
            and (len(attempts) == 3 or attempts[-1]["passed"]), "Incomplete repair chain")
    return True


def historical(study):
    root = study / REPLICATION
    folder = root / "results"
    require(sha(folder / "CLOSEOUT.json") == CLOSEOUT, "Changed replication closeout")
    closed = read(folder / "CLOSEOUT.json")
    require(closed["checked_all"] and closed["trials"] == 60, "Incomplete replication")
    for key in ("freeze", "report", "times"):
        require(sha(closed[key]["path"]) == closed[key]["sha256"], "Changed " + key)
    paths = sorted((folder / ARM).glob("*/result.json"))
    require(len(paths) == 20 and digest([dict(id=p.parent.name, sha=sha(p)) for p in paths])
            == RESULTS, "Changed Original task population")

    # Do not mix the follow-up driver modules with the historical controller.
    release = study.parents[1] / "releases/2026-12-16-sedonadb-treatments-859737e"
    frozen = Path(closed["freeze"]["path"])
    for name, expected in read(frozen)["controller_sha256"].items():
        require(sha(release / "workflow" / name) == expected, "Changed controller: " + name)
    sys.path.insert(0, str(release))
    from workflow.evaluation_readme import _ReadmePolicy, open_frozen
    from workflow.evaluation_runner import verify_row

    source = open_frozen(frozen)
    policy = _ReadmePolicy(source)
    bank = {case["id"]: case["kind"] for case in source["bank"]["cases"]}
    rows = []
    for path in paths:
        row = read(path)
        task = row["case_id"]
        require(row["arm"] == ARM and row["trial_id"] == "trial_01"
                and path.parent.name == task + "--trial_01"
                and row["study_sha256"] == source["study_sha256"], "Wrong replication trial")
        # Rebuild every request from the frozen public task, document and prior
        # feedback, verify its response, execution, usage and stop position.
        verify_row(policy, row, path.parent)
        attempts = [saved_round(item) for item in row["round_evidence"]]
        if not eligible(attempts):
            continue
        request = read(path.parent / "round_00/provider_001/request.json")
        require(set(request) == {"system", "prompt", "temperature", "model", "max_output_tokens"}
                and request["model"] == "gemini-3.1-flash-lite" and request["temperature"] == 0
                and request["max_output_tokens"] == 4096, "Wrong initial request")
        rows.append(dict(task=task, kind=bank[task], request=request, initial=attempts[0],
                         repairs=attempts[1:], provenance=dict(closeout=CLOSEOUT, results=RESULTS,
                         result_sha256=sha(path), study_sha256=source["study_sha256"])))
    require(len(rows) == 13 and len({x["task"] for x in rows}) == 13,
            "Unexpected number of checked failures")
    return rows


def cohort(study_root):
    """Replay saved evidence in an isolated interpreter without starting a model."""
    proc = subprocess.run([sys.executable, "-IB", str(Path(__file__).resolve()), "--history",
                           str(Path(study_root).resolve())], env=ENV, stdout=subprocess.PIPE,
                          check=True, timeout=300)
    return json.loads(proc.stdout)


def check(study_root, task_id, code, folder):
    """Apply the December 19 Scala wrapper and December 18 independent checker."""
    base = Path(study_root).resolve()
    checker = base / "review_snapshot/operator/rdpro-bank-preflight-2026-12-18"
    wrapper = base / REPLICATION / "scala_body.py"
    require(sha(wrapper) == WRAPPER and sha("/usr/bin/bwrap") == BWRAP and
            all(sha(checker / name) == pin for name, pin in CHECKER.items()),
            "Changed wrapper, checker or isolation executable")
    spec = importlib.util.spec_from_file_location("scala_body", wrapper)
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Never reuse a partial checker folder. An interrupted check may reuse its
    # saved model response without spending another generation.
    attempt = Path(tempfile.mkdtemp(prefix="replay-", dir=folder))
    (attempt / "adapter.json").write_text(json.dumps(adapter.evidence(code)))
    request = dict(case_id=task_id, code=adapter.body(code))
    result = subprocess.run([sys.executable, "-IB", str(checker/"checker.py"), "work"],
                            input=json.dumps(request), env=ENV, cwd=attempt, capture_output=True,
                            text=True, check=True, timeout=480)
    payload = json.loads(result.stdout)
    require(payload == read(attempt / "work/checked.json"), "Missing independent check receipt")
    return verdict(payload)


def revalidate(study_root, output):
    rows = cohort(study_root)
    output = Path(output)
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(not (output / "verified.json").exists(), "Replay already verified")
    jobs = [(row["task"], i, saved) for row in rows
            for i, saved in enumerate([row["initial"], *row["repairs"]])]

    def replay(job):
        task, number, saved = job
        result = check(study_root, task, saved["code"], output/task/f"round_{number:02d}")
        require(all(saved[k] == v for k, v in result.items()), "Verdict changed: " + task)
        print(task, number, result["status"], flush=True)
        return dict(task=task, round=number, stage=result["status"], program=digest(saved["code"]))

    with ThreadPoolExecutor(max_workers=3) as workers:
        controls = list(workers.map(replay, jobs))
    require(cohort(study_root) == rows and len(controls) == 38, "Replay inputs changed")
    receipt = dict(cohort=digest(rows), cases=len(rows), passed=True, controls=controls,
                   provider_calls=0, source_sha256=sha(__file__), checker=CHECKER, wrapper=WRAPPER,
                   bwrap=BWRAP, closeout=CLOSEOUT)
    with (output / "verified.json").open("x") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True)
    return receipt


if __name__ == "__main__":
    os.umask(0o077)
    if len(sys.argv) == 3 and sys.argv[1] == "--history":
        print(json.dumps(historical(Path(sys.argv[2]))))
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--study-root", type=Path, required=True)
        parser.add_argument("--output", type=Path, required=True)
        args = parser.parse_args()
        print("Verified cohort", revalidate(args.study_root, args.output)["cohort"])
