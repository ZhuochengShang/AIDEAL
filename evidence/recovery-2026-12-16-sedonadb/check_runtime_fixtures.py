"""Replay the two study rasters and compare the selected SQL registry on one build."""
import argparse
import os
from pathlib import Path
import subprocess

import yaml

from replay_saved_programs import checked, read
from scripts.sedonadb.build_treatment_runtimes import atomic_json, bind
from scripts.sedonadb.python_entrypoint import verify_python_entrypoint


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("screen", type=Path)
    parser.add_argument("variant", choices=("measured-original", "baseline", "alias", "hint", "combined"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    screen = args.screen.resolve(strict=True)
    build = screen / "isolated-wheel-builds/admission/build"
    plan = read(screen / "validated-isolated-wheels/evaluation-plan.json")
    original, generated = (read(checked(plan[name])) for name in ("original_spec", "generated_spec"))
    bank = read(checked(plan["selected_manifest"]))
    if original["prepared_config"] != generated["prepared_config"] or original["api_ids"] != generated["api_ids"]:
        raise ValueError("Documentation conditions use different configuration or API order")
    selected = {api.removeprefix("sql:").lower() for api in original["api_ids"]}
    if set(bank) != set(original["api_ids"]) or len(selected) != 217:
        raise ValueError("Unexpected SedonaDB bank")
    cfg = yaml.safe_load(checked(original["prepared_config"]).read_bytes())
    data = cfg["comprehension"]["execute"]["sample_data"]
    expected = {Path(data[key]).resolve(strict=True): hash_ for key, hash_ in (
        ("raster_cea_tif", "26acb9b05d42c6ffc9b1b62a4bb9be7f3c208d9c5b5ec05e3b2a06e97230ead6"),
        ("raster_test4_tif", "18b098729e8fa5616cceba25c22bbddfa2df986df507d9e4ff2e284f57112793"))}
    fixture_dir, = {p.parent for p in expected}
    for path, hash_ in expected.items():
        checked({"path": str(path), "sha256": hash_})

    inputs = read(build / "INPUTS.json")
    preflight = checked(inputs["preflight"])
    interpreter = Path(verify_python_entrypoint(inputs["python"])["path"])
    measured = read(checked(read(screen / "vendored-s2-matched-repair-policy/toolchain.json")["original_runtime"]))
    expected_scalars = set(measured["scalar_names"])
    if args.variant in ("alias", "combined"):
        candidate = read(checked(inputs["alias_candidate"]))
        expected_scalars.update(row["name"].casefold() for row in candidate["aliases"])
    env = {k: v for k, v in os.environ.items() if k not in (
        "PYTHONHOME", "PYTHONPATH", "GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS")}
    env.update(PYTHONDONTWRITEBYTECODE="1", OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1")
    identity = measured
    if args.variant != "measured-original":
        site = (build / "site-packages" / args.variant).resolve(strict=True)
        env["PYTHONPATH"] = str(site)
        identity = read(build / "preflight" / (args.variant + ".json"))
        if not checked(identity["extension"]).is_relative_to(site):
            raise ValueError("Preflight identified a different native installation")
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    raw = output / "preflight.json"
    subprocess.run([interpreter, "-B", preflight, "--fixtures", fixture_dir, "--output", raw],
                   cwd=output, env=env, check=True, timeout=120)
    result = read(raw)
    if (result["ready"] is not True or result["extension"] != identity["extension"]
            or result["features"] != measured["features"] or result["operator_smokes"] != measured["operator_smokes"]
            or set(result["scalar_names"]) != expected_scalars
            or result["aggregate_names"] != measured["aggregate_names"]):
        raise ValueError("Runtime, operator outputs or SQL registry differ from the study")
    missing = selected - expected_scalars - set(result["aggregate_names"])
    observed = {Path(f["path"]): f["sha256"] for f in result["fixtures"]}
    if (missing or observed != expected or len(result["fixtures"]) != 2
            or any(f["expected_width"] != f["observed_width"] for f in result["fixtures"])):
        raise ValueError(f"Frozen target or raster check failed. Missing SQL names: {sorted(missing)}")
    atomic_json(output / "CHECKS.json", {
        "variant": args.variant, "selected_names_found": len(selected), "scalars": len(expected_scalars),
        "added_scalar_names": sorted(expected_scalars - set(measured["scalar_names"])),
        "aggregates": len(result["aggregate_names"]), "fixtures": result["fixtures"],
        "operator_checks": len(result["operator_smokes"]), "preflight": bind(raw),
        "config": original["prepared_config"], "api_bank": plan["selected_manifest"],
        "provider_calls": 0, "audience_trials": 0})


if __name__ == "__main__":
    main()
