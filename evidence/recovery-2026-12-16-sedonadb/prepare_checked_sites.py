"""Rebuild authoring requests from the same 137 Original failures after fixing Rust attribution."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

root = Path(__file__).resolve().parent
study = root.parents[2]
inputs = root / "checked-diagnostics"
release_id = "bae4aea286275f2a4e52681be31b5e1d19b2aea7"
release = Path("/home/zshan011/apps/aideal/releases/2026-12-16-sedonadb-treatments-" + release_id[:7])
sys.path.insert(0, str(release))
from scripts.sedonadb import run_treatment_authoring_controller as author


def load(path):
    return json.loads(path.read_bytes())


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, sort_keys=True)
        f.write("\n")


def run(module, *args):
    subprocess.run([sys.executable, "-B", "-m", module, *map(str, args)], cwd=release,
                   env={**os.environ, "PYTHONPATH": str(release), "PYTHONDONTWRITEBYTECODE": "1"},
                   check=True)


def main():
    if author.sha256(release / "workflow/source_hint_authoring.py") != "45b254eac3b2f923777fe3b0183e011e15316b71f9bc8a652888ee9ab148a7e3":
        raise ValueError("Incorrect source attribution code in the release")
    if load(root / "AUTHORING_SUPERSEDED.json")["provider_calls"] != 0:
        raise ValueError("The superseded authoring request was already sent")
    old_ready = load(root / "READY.json")
    old_plan = root / "authoring-plan.json"
    if author.sha256(old_plan) != old_ready["authoring_plan"]["sha256"]:
        raise ValueError("The previous plan changed")
    plan = load(old_plan)
    original_hints = load(Path(plan["hints"][0]["readiness"]["path"]))
    inputs.mkdir(exist_ok=False)
    data = root / "development"
    hints = inputs / "hint-readiness"
    run("scripts.prepare_source_hint_authoring", "--manifest", data / "hint-manifest.json", "--output", hints)
    checked = load(hints / "READINESS.json")
    ids = {v["case_id"] for v in checked["candidates"]}
    excluded = [v for v in original_hints["candidates"] if v["case_id"] not in ids]
    expected = {"sql:rs_ensureloaded", "sql:ST_Y", "sql:RS_Tile"}
    retained = {v["requested_target"]["api_id"] for v in checked["candidates"]}
    if retained != expected or len(checked["candidates"]) != 3 or len(excluded) != 3:
        raise ValueError("The source-bound cases differ from the pre-launch review")
    if any(v["exception_site"]["message_expression"] != '"{e}"' for v in excluded):
        raise ValueError("The discarded case had a literal diagnostic")
    matched = study / "ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2"
    ledger = inputs / "validation-ledger"
    run("scripts.sedonadb.build_development_ledger",
        "--result", "original=" + str(matched / "original/completion.json"),
        "--result", "generated_readme=" + str(matched / "generated_d1/completion.json"),
        "--split-manifest", root / "development-split.json",
        "--hint-readiness", hints / "READINESS.json", "--output", ledger)
    old_ledger = load(Path(old_ready["development_ledger"]["path"]))
    if len(load(ledger / "LEDGER.json")["records"]) != len(old_ledger["records"]):
        raise ValueError("The new ledger omitted a development case")
    plan.update(release_root=str(release), release_id=release_id,
                controller_root=str(inputs / "authoring-controller"))
    plan["release_files"] = {
        name: {k: v for k, v in author.bound_file(release / name).items() if k != "path"}
        for name in author.REQUIRED_RELEASE_FILES}
    plan["alias"]["output"] = str(inputs / "alias-authoring-result")
    hpath = hints / "READINESS.json"
    plan["hints"] = [
        {"readiness": author.bound_file(hpath), "request": request,
         "output": str(inputs / "hint-authoring-result" / Path(request["path"]).stem)}
        for request in checked["request_previews"]]
    apath = inputs / "authoring-plan.json"
    save(apath, plan)
    aref = author.bound_file(apath)
    run("scripts.sedonadb.run_treatment_authoring_controller", "--plan", apath,
        "--expected-plan-sha256", aref["sha256"], "--check-only")
    save(inputs / "SOURCE_SITE_AUDIT.json", {
        "time_utc": datetime.now(timezone.utc).isoformat(), "provider_calls": 0,
        "source_commit": "751453f04cd6e09842adf3073b2b3dac7d1777bc",
        "software_commit": release_id, "attribution_sha256": author.sha256(release / "workflow/source_hint_authoring.py"),
        "before_readiness": author.bound_file(Path(load(old_plan)["hints"][0]["readiness"]["path"])),
        "after_readiness": author.bound_file(hpath), "original_r0_failures": 137,
        "alias_development_groups": old_ready["alias_groups"], "alias_request_sha256": plan["alias"]["request"]["sha256"],
        "hint_batches": len(plan["hints"]),
        "included": sorted(retained),
        "excluded": [{"target": v["requested_target"]["api_id"], "diagnostic": v["diagnostic_excerpt"].splitlines()[0],
                      "path": v["failing_function"]["path"], "site": v["exception_site"]["message_expression"],
                      "reason": "forwarded diagnostic has no fixed identifying text"} for v in excluded],
    })
    save(inputs / "READY.json", {
        **old_ready, "authoring_plan": aref, "verified_release": str(release),
        "development_ledger": author.bound_file(ledger / "LEDGER.json"),
        "source_site_audit": author.bound_file(inputs / "SOURCE_SITE_AUDIT.json"),
        "hint_candidates": len(ids), "hint_batches": len(plan["hints"]),
    })


if __name__ == "__main__":
    main()
