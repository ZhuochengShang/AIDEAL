"""Named microbenchmarks on D1 and D2, one independent first attempt per arm.

Deploy beside meter.py, replay_discovery_jvm.py and the two holdout JSON files.
Use the frozen pilot src directory on PYTHONPATH and the existing Linux workers.
--controls --bank NAME executes only trusted probes. --freeze verifies all six
completed development receipts and proposes a separate release. --run SHA256
--bank NAME requires approval of that proposal. The native run is independent.
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import time
from collections import Counter
from importlib.util import find_spec
from pathlib import Path

if __package__:
    from scripts import replay_discovery_jvm as wrappers

    from . import meter
    from .runtime_layout import SCIENTIFIC_LAYERS, directory, worker_digest
else:
    import meter
    from runtime_layout import SCIENTIFIC_LAYERS, directory, worker_digest

    if __name__ == "__main__" and not Path(__file__).with_name("replay_discovery_jvm.py").is_file():
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    if Path(__file__).with_name("replay_discovery_jvm.py").is_file():
        import replay_discovery_jvm as wrappers
    else:
        from scripts import replay_discovery_jvm as wrappers

from studies.followups.paired import order
from workflow.execution import ownership
from workflow.response_status import strip_code_fence

# The public distribution supplies scoring only. Execution and hidden checks
# always require the separately pinned research package.
HAS_WORKERS = find_spec("studies.discovery") is not None
if HAS_WORKERS:
    from studies.discovery.bank import SYSTEM, fingerprint
    from studies.discovery.pilot_plan import BANK
    from studies.discovery.scoring import grade
else:
    from studies.discovery_protocol.bank import SYSTEM, fingerprint
    from studies.discovery_protocol.scoring import grade

    BANK = "13ed793b36674762a27031e91f17e6a0d9c0a9e11c0ad16d8bfa9dcf45a4902a"

require = meter.require
DISCOVERY = "7222e4428abdf23d669cf70f5bb5e974a2c3c4982eb7dd98e0e6102b687b023d"
KIT = "ef7c625ab56be60a82ec78b1406152339c472337d72227a8b1b793f453464a58"
TASKS = "48cf6fb279812bb0598bed2232443b32d9754e552afa80349554082748b2fba5"
AUDIT = "43ebea7a7f39455a2c44536307e03bd811dd87a3bb6f3577fb2ae22f66b432af"
WRAPPER = "68da2a067d405eb3fc10bb85086e1cc54fc6d644a273e5458f6f50243e1746a6"
STAGES = ("eval_d1", "eval_d2")
HEADER = re.compile(r"^## API Test: `([^`\n]+)`[ \t]*$", re.M)


def sha(path):
    return meter.digest(path.read_bytes())


def verify_runtime(banks):
    """The source release and both optional runtimes must match the original controls."""
    require(HAS_WORKERS, "Independent execution requires the private discovery release")
    from studies.discovery import jvm_trial
    from studies.discovery.isolation import ENVS, SQL_SITES
    from studies.discovery.pilot_checks import BASE_WHEEL, tree_digest

    source = Path(jvm_trial.__file__).resolve().parents[2]
    require(source == directory("checker_source"), "Unexpected checker root")
    names = (
        "__main__ controls bank jvm_trial python_trial sql_trial isolation "
        "pilot_plan jvm_cases python_cases sedonadb thumbnailator scoring pilot_checks"
    )
    files = ["studies/discovery/" + n + ".py" for n in names.split()]
    files += [
        "studies/discovery/aliases.json",
        "studies/followups/sql_bank.py",
        "studies/followups/paired.py",
        "workflow/execution.py",
        "workflow/response_status.py",
        "scripts/sedonadb/treatment_runtime_launcher.py",
    ]
    require(
        fingerprint({k: sha(source / k) for k in files}) == DISCOVERY
        and sha(Path(wrappers.__file__)) == WRAPPER,
        "Unrecognized execution code",
    )
    # The independent checker has its own pinned commands. Cross-check
    # their package roots as well as the library versions used for D1/D2.
    if {"mdanalysis", "mir_eval", "tslearn"} & set(banks):
        names = ("2026-11-17-latest-stable", "2026-11-18-native-correctness-overlay",
                 "2026-11-18-native-correctness-overlay-v2")
        require(all(directory(k) == ENVS / n for k, n in zip(SCIENTIFIC_LAYERS, names)),
                "Scientific package layers differ from the independent checker")
    if "sedonadb" in banks:
        require(directory("sql_venv") == ENVS / "2026-11-16-sedonadb", "SQL runtime changed")
    for bank in banks:
        saved = meter.read(meter.local(bank + "/controls.json"))
        require(saved.get("runtime") == worker_digest(bank), "Native worker changed: " + bank)
    if {"rdpro_scala", "thumbnailator"} & set(banks):
        require(directory("jdk17") == ENVS.parent / "runtimes/jdk17", "JDK differs from task checker")
        os.environ.setdefault("AIDEAL_JVM_RUNTIME", str(directory("jvm_kit")))
        require(jvm_trial._runtime()[1] == KIT, "Wrong compiled library kit")
    if "sedonadb" in banks:
        require(
            tree_digest(meter.HERE.parent / SQL_SITES / "baseline") == BASE_WHEEL,
            "SedonaDB baseline differs from the verified installation",
        )


def inputs(folder):
    """Only the public task and its single API entry will reach the model."""
    require(HAS_WORKERS, "The task bank requires the private discovery release")
    from studies.discovery.__main__ import load_review

    path = meter.local("public-tasks.json")
    tasks, audit = meter.read(path), meter.read(meter.local("holdout-audit.json"))
    require(
        fingerprint(tasks) == TASKS
        and fingerprint(audit) == AUDIT
        and audit["public_tasks_sha256"] == sha(path),
        "Unreviewed selection",
    )
    _, cases, _, digest = load_review(folder)
    require(digest == BANK, "Unexpected discovery bank")
    for item in tasks:
        case = cases[item["task"]]
        require(
            case["kind"] == "micro"
            and item["targets"] == case["targets"]
            and len(case["targets"]) == 1,
            "Mismatched independent task",
        )
    return tasks, cases


def score(lib, case, checks):
    """Use the original numeric tolerances and demand the target on every input.

    The JVM supplies the candidate's compiled call sites. Those do not prove
    that an individual execution took a particular branch.
    """
    result = grade(lib, case, checks, False)
    site = lib in wrappers.SIGNATURE
    evidence = (
        "compiled_call_sites"
        if site
        else "executed_scalar_expression"
        if lib == "sedonadb"
        else "python_profile"
    )
    (target,) = case["targets"]
    used = sum(c["ran"] and c["evidence"] == evidence and target in c["calls"] for c in checks)
    return dict(
        passed=result["strict"] and used == len(checks),
        output=result["output"],
        target_in_checks=used,
        inputs=len(checks),
        evidence=evidence,
        runtime_target_verified=not site and used == len(checks),
    )


def execute(lib, case, code, folder):
    """Run in the original isolated worker, with no aliases and no repair feedback."""
    require(HAS_WORKERS, "Independent execution requires the private discovery release")
    from studies.discovery import jvm_trial, python_trial, sql_trial
    from studies.discovery.isolation import runner

    adapter = (
        jvm_trial if lib in wrappers.SIGNATURE else sql_trial if lib == "sedonadb" else python_trial
    )
    worker = runner(lib, False, meter.HERE.parent, folder)
    checks, _ = adapter.check(lib, case, code, False, worker, [])
    return checks


def probes(lib, case):
    """Execute the reference and two independent controls for the same input paths.

    One control pairs the reference with an intentionally wrong oracle. The
    other uses an unrelated constant and a matching control oracle in the
    parent process. No answers or expected values enter the worker.
    """
    yield "reference", case, case["reference"]

    def replace(expected):
        return dict(case, fixtures=[dict(f, expected=expected) for f in case["fixtures"]])

    # SQL checks validate type as well as value. For each fixture use a
    # different value of the right type, keeping genuine execution unchanged.
    fixtures = case["fixtures"]
    wrong = [
        dict(f, expected=next(g["expected"] for g in fixtures if g["expected"] != f["expected"]))
        for f in fixtures
    ]
    yield "wrong_output", dict(case, fixtures=wrong), case["reference"]
    if lib == "sedonadb":
        value = False if case["output_contract"].split()[2] == "boolean" else 0
        code = "SELECT " + json.dumps(value) + " AS value FROM inputs"
    elif lib in wrappers.SIGNATURE:
        value = [0]
        code = "Array(0)" if lib == "rdpro" else "return new int[]{0};"
    else:
        value, code = 0, "print(0)"
    yield "no_target", replace(value), code


def check_control(lib, task, kind, probe, checks):
    """A negative must run and fail for the intended reason, including on resume."""
    n = len(probe["fixtures"])
    verdict = score(lib, probe, checks)
    require(
        len(checks) == n and n > 0
        and verdict["passed"] == (kind == "reference")
        and verdict["target_in_checks"] == (0 if kind == "no_target" else n)
        and all(r["ran"] and r["matched"] == (kind != "wrong_output") for r in checks),
        "Failed control " + task + " " + kind,
    )


def controls(item, case, run):
    """Resume per probe. Regrade even saved receipts before a release."""
    bank, task = item["bank"], item["task"]
    lib = "rdpro" if bank == "rdpro_scala" else bank
    paths = []
    for kind, probe, code in probes(lib, case):
        name = f"{bank}/independent/{task}/controls/{kind}/receipt.json"
        path = meter.local(name)
        key = fingerprint([BANK, DISCOVERY, task, kind, probe, code])
        if run and not path.exists():
            checks = execute(lib, probe, code, path.parent)
            meter.save(path, dict(key=key, checks=checks))
        record = meter.read(path)
        require(record["key"] == key, "Changed control inputs")
        check_control(lib, task, kind, probe, record["checks"])
        paths.append(name)
    return paths


def live_references(selected, cases):
    """Recheck pending tasks in the current worker before spending any tokens."""
    for item in selected:
        bank, task = item["bank"], item["task"]
        root = meter.local(f"{bank}/independent/{task}")
        if all((root / stage / "result.json").is_file() for stage in STAGES):
            continue
        lib = "rdpro" if bank == "rdpro_scala" else bank
        case = cases[task]
        folder = root / "readiness" / str(time.time_ns())
        for kind, probe, code in probes(lib, case):
            checks = execute(lib, probe, code, folder / kind)
            meter.save(folder / kind / "receipt.json", {"checks": checks})
            check_control(lib, task, kind, probe, checks)


def entries(path):
    text = path.read_text(encoding="utf-8")
    headers = list(HEADER.finditer(text))
    result = {
        h[1]: text[h.start() : headers[i + 1].start() if i + 1 < len(headers) else None].strip()
        for i, h in enumerate(headers)
    }
    require(headers and len(result) == len(headers), "Missing or duplicate API entries")
    return result


def documents(bank, release):
    """Bind the full set of edits, including APIs absent from this small holdout."""
    first, second = (meter.local(f"{bank}/D{i}.md") for i in (1, 2))
    audit = meter.read(meter.local(f"{bank}/verified.json"))
    require(
        release["files"][bank + "/D1.md"] == sha(first)
        and audit["bank"] == bank
        and audit["complete"] is True
        and audit["document"] == sha(second),
        "Unverified README",
    )
    d1, d2 = entries(first), entries(second)
    eligible = set(meter.read(meter.local(bank + "/eligible.json")))
    require(d1.keys() == d2.keys() and eligible <= d1.keys(), "Changed README coverage")
    changed = sorted(key for key in d1 if d1[key] != d2[key])
    require(changed == sorted(audit["changes"]) and set(changed) <= eligible, "Unverified edits")
    return dict(zip(STAGES, (d1, d2)))


def prompt(item, section):
    """Keep task contracts identical across arms. No other attempt enters the prompt."""
    require(
        section.startswith("## API Test: `" + item["targets"][0] + "`\n"),
        "Wrong section for the API",
    )
    text = "Reference material\n" + section + "\n\nTask\n" + item["prompt"]
    require(
        not re.search(
            r"(?i)(?:/(?:home|Users|tmp|private|mnt|var)/|GEMINI_API_KEY|"
            r"GOOGLE_API_KEY|BEGIN PRIVATE KEY|oracle\.json|checker\.json)",
            text,
        ),
        "Private material in independent request",
    )
    return text


def manifest(tasks, cases):
    """Build a reproducible proposal. Creating it cannot authorize provider calls."""
    dev, dev_id = meter.release("release.json")
    verify_runtime(meter.BANKS)
    files = [
        "public-tasks.json",
        "holdout-audit.json",
        "meter.py",
        "independent.py",
        "replay_discovery_jvm.py",
    ]
    problems, prompts = {}, {}
    changed = Counter()
    for bank in sorted(meter.BANKS):
        docs = documents(bank, dev)
        files.extend(
            bank + "/" + name for name in ("D1.md", "D2.md", "verified.json", "eligible.json")
        )
        problems[bank] = []
        for item in tasks:
            if item["bank"] != bank:
                continue
            task = item["task"]
            (target,) = item["targets"]
            files.extend(controls(item, cases[task], run=False))
            problems[bank].append(task)
            prompts[task] = {}
            for stage in STAGES:
                message = prompt(item, docs[stage][target])
                require(
                    task not in message and cases[task]["reference"].strip() not in message,
                    "Potential private material in a public request",
                )
                prompts[task][stage] = fingerprint([SYSTEM, message])
            changed[bank] += docs["eval_d1"][target] != docs["eval_d2"][target]
        require(problems[bank], "Empty independent bank")
    from studies.discovery.pilot_checks import BASE_WHEEL

    return dict(
        protocol="independent-named-micro-r0",
        development_release=dev_id,
        model=meter.MODEL,
        cap_usd=meter.CAP_USD,
        max_tokens=4096,
        requests=2 * len(tasks),
        problems=problems,
        prompts=prompts,
        controls="reference, wrong output, no target",
        changed=dict(changed),
        files={name: sha(meter.local(name)) for name in files},
        bank=BANK,
        task_selection=TASKS,
        checker=DISCOVERY,
        jvm=KIT,
        sql=BASE_WHEEL,
        limitations=[
            "15 JVM tasks reuse earlier pilot inputs with new goals.",
            "JVM calls are compiled sites. Execution of each call is unproven.",
        ],
    )


def publish(proposal, approval):
    """Require the exact separately reviewed proposal hash even on resume."""
    path = meter.local("independent-proposal.json")
    release = meter.local("independent-release.json")
    # Every bank checks the same release at startup. Wait only for this
    # short metadata transaction. Per-bank outputs still reject a second writer.
    gate = meter.local("independent-gate/.lock")
    gate.parent.mkdir(parents=True, exist_ok=True)
    with gate.open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        require(not meter.local("STOP").exists(), "Study paused")
        if not path.exists():
            require(approval is None and not release.exists(), "First prepare a fresh proposal")
            meter.save(path, proposal)
        require(meter.read(path) == proposal, "Independent proposal changed")
        token = sha(path)
        if approval is not None:
            require(approval == token, "Incorrect independent approval hash")
            if not release.exists():
                meter.save(release, proposal)
            require(sha(release) == token, "Independent release changed")
        return token


def completion(item, stage, folder, message, token):
    """Only a brand-new task arm can request a model answer. Resume settled work locally."""
    bank, task = item["bank"], item["task"]
    body = dict(
        model=meter.MODEL, temperature=0, max_output_tokens=4096, system=SYSTEM, prompt=message
    )
    key = meter.digest(json.dumps([bank, task, stage]).encode())
    path = meter.local(f"meter/{bank}/{key}.json")
    request, response = folder / "request.json", folder / "response.json"
    require(not request.is_symlink() and not response.is_symlink(), "Unexpected evidence link")
    if not path.exists():
        require(
            not any(p.exists() for p in (request, response, folder / "result.json")),
            "Missing prior meter ticket",
        )
        meter.ask(bank, task, stage, folder, SYSTEM, message, max_tokens=4096)
    ticket = meter.read(path)
    require(
        ticket["state"] == "reported"
        and ticket["api"] == task
        and ticket["bank"] == bank
        and ticket["stage"] == stage
        and ticket["release"] == sha(meter.local("release.json"))
        and ticket["evaluation_release"] == token
        and ticket["folder"] == str(folder.relative_to(meter.HERE))
        and ticket["request"]
        == meter.digest(json.dumps(body, ensure_ascii=False, sort_keys=True).encode())
        and meter.read(request) == body
        and ticket["response"] == sha(response),
        "Unsettled or changed independent request",
    )
    answer = meter.read(response)
    require(answer.get("model_version", meter.MODEL) == meter.MODEL, "Unexpected model version")
    return answer, ticket


def attempt(item, case, stage, docs, proposal, token):
    """One model call at R0. An interrupted check may rerun on the same answer."""
    bank, task = item["bank"], item["task"]
    lib = "rdpro" if bank == "rdpro_scala" else bank
    (target,) = item["targets"]
    folder = meter.local(f"{bank}/independent/{task}/{stage}")
    message = prompt(item, docs[stage][target])
    require(
        fingerprint([SYSTEM, message]) == proposal["prompts"][task][stage]
        and sha(meter.local("independent-release.json")) == token,
        "Prompt drift",
    )
    answer, ticket = completion(item, stage, folder, message, token)
    body = strip_code_fence(meter.answer(answer))
    code = wrappers.method_body(lib, body) if lib in wrappers.SIGNATURE else body
    path = folder / "result.json"
    if path.exists():
        prior = meter.read(path)
        checks, seconds = prior["checks"], prior["check_seconds"]
    else:
        started = time.monotonic()
        checks = execute(lib, case, code, folder / "private") if code.strip() else []
        seconds = time.monotonic() - started
    if code.strip():
        outcome = score(lib, case, checks)
        status = "pass" if outcome["passed"] else "nonpass"
    else:
        require(not checks, "No execution expected for incomplete response")
        outcome, status = dict(passed=False, output=False), "unusable_generation"
    result = dict(
        task=task,
        bank=bank,
        target=target,
        stage=stage,
        round=0,
        status=status,
        changed=docs["eval_d1"][target] != docs["eval_d2"][target],
        release=token,
        request=ticket["request"],
        response=ticket["response"],
        usage=answer["usage"],
        provider_seconds=ticket["ended"] - ticket["started"],
        code=code,
        wrapper_removed=body != code,
        check_seconds=seconds,
        checks=checks,
        **outcome,
    )
    if path.exists():
        require(result == prior, "Saved independent result changed")
    else:
        meter.save(path, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank-dir", type=Path)
    parser.add_argument("--bank", choices=sorted(meter.BANKS))
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--controls", action="store_true")
    action.add_argument("--freeze", action="store_true")
    action.add_argument("--run", metavar="APPROVED_SHA256")
    args = parser.parse_args()
    os.umask(0o077)
    if args.freeze != (args.bank is None):
        parser.error("Use --bank only with --controls or --run")
    if not HAS_WORKERS:
        parser.error(
            "Study-owner checkers are required. See scripts/revision_followup/README.md for offline checks."
        )
    tasks, cases = inputs(args.bank_dir or directory("review"))
    selected = [r for r in tasks if r["bank"] == args.bank]
    if args.controls:
        verify_runtime({args.bank})
        with ownership(meter.local(args.bank + "/independent")):
            for i, item in enumerate(selected, 1):
                controls(item, cases[item["task"]], True)
                print(args.bank, i, "/", len(selected), "controls passed", flush=True)
        return
    proposal = manifest(tasks, cases)
    token = publish(proposal, args.run)
    print("Independent R0 proposal", token, "changed entries", proposal["changed"], flush=True)
    if args.freeze:
        return
    require(
        not (os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")),
        "Use only the isolated provider environment",
    )
    docs = documents(args.bank, meter.release("release.json")[0])
    with ownership(meter.local(args.bank + "/independent")), meter.worker_lease():
        live_references(selected, cases)
        for i, item in enumerate(selected, 1):
            for stage in order(item["task"], STAGES):
                require(not meter.local("STOP").exists(), "Study paused")
                attempt(item, cases[item["task"]], stage, docs, proposal, token)
            print(args.bank, i, "/", len(selected), "paired first attempts", flush=True)


if __name__ == "__main__":
    main()
