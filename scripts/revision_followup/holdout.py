"""Prepare candidate R0 tasks without running code or contacting a model.

Use --review <review/vldb-2027-january> --out <new-directory>. Both README
versions must share this task list. Keep the oracle on the worker.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
from collections import Counter, defaultdict
from importlib.util import find_spec
from pathlib import Path

if not __package__:  # Also support running this file directly in an editor.
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

HAS_WORKERS = find_spec("studies.discovery") is not None
if HAS_WORKERS:
    from studies.discovery.__main__ import load_review, save
    from studies.discovery.bank import (
        LIBRARIES,
        access_path,
        expand,
        fingerprint,
        module,
    )
    from studies.discovery.controls import coverage
    from studies.discovery.pilot_plan import BANK, public_contract
else:
    from studies.discovery_protocol.bank import access_path, fingerprint

# These relative filenames are part of the historical selection fingerprint.
# Reading a bank always requires an explicit private review directory.
DISCOVERY = "discovery-bank-2026-12-20"
STUDY = "study2-six-r0-20261221"
PILOT = "discovery-pilot-31/pilot-review.csv"
PRIOR = "bank-audit-2026-12-20/measured-tasks.csv"

# Fingerprints cover only the identifiers used for exclusion, never outcomes.
# Changes require a new overlap review before the candidate list can be rebuilt.
PINS = {
    "eligible": "4f5a5fbd64933e39dd7c491cfe1f861846169d4c6a32215baea23deef34d8f88",
    "pilot": "5f57b0cda0e0171ebe23d633de8bc24821d087c3bef0346c9d25f9a6939961c8",
    "prior": "07f37ca6a312ea39d12651971cb47fccaca77767572463c7ccd020b950df8a5e",
    "development": "426257a2d7e5ce7ecacbb3d75cbbb5aba4c5f63fc7d78b6d2b823b4ef0054d29",
    "controls": "63c1d52d6fb5671a8f4c517dbf60027c012c7c39bec0563570350de90f2b161a",
}

# Different identifiers can still ask for essentially the same calculation.
# Decisions refer to public task descriptions in this particular pinned bank.
RELATED = {
    "mdanalysis_250d3669978456a6": "Signed cell volume duplicates md_orientation.",
    "mdanalysis_7205326084930137": "Distance shell selection overlaps md_contacts.",
    "mir_eval_0e618880985bc2dd": "Pitch to semitone conversion appears in mir_keys.",
    "sedonadb_e999104456858a76": "Axis substitution for development ST_XMax.",
    "sedonadb_b4bcc71da1f0674f": "Axis substitution for development ST_XMin.",
    "sedonadb_cdb03f4dd8cdc08a": "Polygon ring count overlaps development ST_NumInteriorRings.",
    "sedonadb_13d01b204a03e292": "Combines sql_simple_track with development ST_IsClosed.",
    "thumbnailator_fb3ef0bee475c227": "Aspect preserving resize overlaps puzzle_fit_red_image.",
    "thumbnailator_0751b87eb2c834e6": "Aspect preserving resize overlaps puzzle_fit_red_image.",
    "thumbnailator_475c7c4a94eb09b2": "Repeated bounding box fit overlaps micro_builder_size.",
}


def bank_name(library):
    return "rdpro_scala" if library == "rdpro" else library


def read(path):
    return json.loads(path.read_bytes())


def _rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        yield from csv.DictReader(stream)


def _check(name, data):
    if fingerprint(data) != PINS[name]:
        raise ValueError(f"Changed {name} inputs. Repeat the overlap and control review.")


def _history(review, private):
    """Project only task identities and targets. Never select on an outcome."""
    pilots = sorted(r["problem_id"] for r in _rows(review / PILOT))
    prior = sorted((r["bank"], r["task"], r["required_APIs"]) for r in _rows(review / PRIOR))
    source = read(review / STUDY / "development-records.json")
    dev = sorted(
        (bank, t["id"], t["target"])
        for bank, data in source.items()
        for t in data["development"].get("trials", [])
    )
    _check("pilot", pilots)
    _check("prior", prior)
    _check("development", dev)
    blocked = defaultdict(list)
    inputs = defaultdict(set)
    for pair in pilots:
        case = private[pair]
        if case["kind"] != "puzzle":
            raise ValueError("Unrecognized prior puzzle")
        for target in case["targets"]:
            blocked[target].append("Prior discovery puzzle " + pair)
        for fixture in case["fixtures"]:
            inputs[fingerprint(fixture["input"])].add(pair)
    for bank, task, targets in prior:
        for raw in targets.split(" | "):
            # The historical RDPro contract takes a RasterMetadata receiver.
            if bank == "RDPro Scala":
                raw = ("scala:class:" if raw.endswith(".rescale") else "scala:") + raw
            elif bank == "SedonaDB":
                raw = "sql:" + raw
            blocked[raw].append("Prior independent task " + task)
    for _, case, target in dev:
        blocked[target].append("Prior development exercise " + case)
    return blocked, inputs


def _prompt(public, row, target, contract):
    """Render exclusively from the public contract and fixed execution signature."""
    required = {"library", "goal", "input_contract", "output_contract", "named_apis"}
    if set(public) != required or public["named_apis"] != [access_path(target)]:
        raise ValueError("Unexpected public fields or target")
    task = contract(public, row["pair"], row["library"])
    return "\n".join(
        (
            task["library"],
            task["goal"],
            "Required API: " + task["named_apis"][0],
            "Input: " + task["input_contract"],
            "Output: " + task["output_contract"],
        )
    )


def prepare(review: Path):
    """Verify the chain from the pinned bank to each saved reference receipt."""
    if not HAS_WORKERS:
        raise RuntimeError(
            "This audit requires the private discovery release and signed review inputs."
        )
    bank = review / DISCOVERY
    public, private, index, digest = load_review(bank)
    if digest != BANK or len(public) != 360 or len(private) != 240:
        raise ValueError("Unreviewed discovery bank")
    ids = {
        bank_name(lib): read(review / STUDY / bank_name(lib) / "eligible.json") for lib in LIBRARIES
    }
    _check("eligible", ids)
    inventory = {(name, api) for lib, name in LIBRARIES.items() for api in ids[bank_name(lib)]}
    receipts = {p.stem: read(p) for p in (bank / "checks").glob("*.json")}
    _check("controls", receipts)
    controls = list(coverage(bank / "checks"))
    for lib in LIBRARIES:
        # coverage() checks receipts against source. Rebuild the prompts as
        # well, so a changed checker cannot borrow those receipts.
        prompts, cases, rows = expand(lib, module(lib).cases(), inventory)
        if (
            rows != [r for r in index if r["library"] == lib]
            or any(public[k] != v for k, v in prompts.items())
            or any(fingerprint(private[k]) != fingerprint(v) for k, v in cases.items())
        ):
            raise ValueError(f"Public or private task drift in {lib}")
        ref = receipts[lib]["reference"]
        if lib in ("rdpro", "thumbnailator"):
            if ref["static_target_checks"] != len(cases):
                raise ValueError(f"Missing JVM call sites in {lib}")
        elif not (
            ref["wrong_output_rejections"] == ref["bypass_rejections"] == ref["reference_passes"]
        ):
            raise ValueError(f"Incomplete negative controls in {lib}")

    blocked, seen_inputs = _history(review, private)
    tasks, decisions, selected = [], [], {}
    for row in index:
        if row["mode"] != "micro":
            continue
        lib, pair = row["library"], row["pair"]
        case = private[pair]
        (target,) = case["targets"]
        prompt = _prompt(public[row["task"]], row, target, public_contract)
        reasons = list(blocked[target])
        if pair in RELATED:
            reasons.append(RELATED[pair])
        # Stable manifest order breaks ties before any model calls.
        if target in selected:
            reasons.append("Same target as " + selected[target])
        if not reasons:
            selected[target] = pair
            tasks.append(dict(bank=bank_name(lib), task=pair, targets=[target], prompt=prompt))
        shared = sum(fingerprint(f["input"]) in seen_inputs for f in case["fixtures"])
        decisions.append(
            dict(
                bank=bank_name(lib),
                task=pair,
                target=target,
                difficulty=row["difficulty"],
                included=not reasons,
                reasons=reasons or ["First distinct named microbenchmark for target"],
                status="excluded" if reasons else "candidate_on_hold",
                prior_pilot_inputs_reused=shared,
                fixture_count=row["fixture_count"],
                task_sha256=row["task_sha256"],
                oracle_sha256=row["oracle_sha256"],
                prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),
                control_receipt=f"{DISCOVERY}/checks/{lib}.json",
                control_sha256=fingerprint(receipts[lib]),
                reference=receipts[lib]["reference"],
            )
        )
    if len(decisions) != 120 or not RELATED.keys() <= {r["task"] for r in decisions}:
        raise ValueError("Incomplete overlap review")
    return tasks, dict(
        status="candidate_on_hold",
        approved=False,
        provider_calls=0,
        protocol="named-micro-r0",
        bank_sha256=digest,
        pins=PINS,
        sources=[PILOT, PRIOR, STUDY + "/development-records.json", DISCOVERY],
        policy="One named micro per target. Exclude prior targets and overlapping operations.",
        before_launch=[
            "Review new development prompts and inputs for overlap. Keep answers private.",
            "Check historical RDPro development tasks separately. The local manifest lacks them.",
            "The JVM tasks reuse earlier hidden inputs. Do not claim fresh fixtures.",
            "Run isolated reference, wrong-output and no-target controls before approval.",
        ],
        selected=len(tasks),
        by_bank=dict(Counter(r["bank"] for r in tasks)),
        controls=controls,
        decisions=decisions,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if not HAS_WORKERS:
        parser.error(
            "The study-owner review package is required. See scripts/revision_followup/README.md."
        )
    tasks, audit = prepare(args.review)
    args.out.mkdir(parents=True, exist_ok=False)
    path = args.out / "public-tasks.json"
    save(path, tasks)
    audit["public_tasks_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
    save(args.out / "holdout-audit.json", audit)
    print(json.dumps({key: audit[key] for key in ("status", "selected", "by_bank")}))


if __name__ == "__main__":
    main()
