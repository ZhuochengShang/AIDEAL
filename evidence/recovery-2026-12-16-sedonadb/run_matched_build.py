"""Finish validation and evaluation using the measured S2 feature after authoring."""
import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--baseline-only", action="store_true",
                    help="Compile the pinned Original and check it before any treatment or model call")
parser.add_argument("--resources", type=Path, help="Checked study inputs and output namespace for this run")
parser.add_argument("--vendored-s2", action="store_true",
                    help="Retry the failed admission in a fresh namespace after the S2 comparison")
args = parser.parse_args()
root = Path(__file__).resolve().parent
resources = args.resources.resolve(strict=True) if args.resources else root
baseline_probe = root/"original-wheel-single-builder"
out = baseline_probe if args.baseline_only else resources/"s2-geos-matched-repair-policy"
if args.vendored_s2:
    if args.baseline_only or args.resources is None:
        parser.error("--vendored-s2 requires selected resources and a treatment build")
    original_run = out
    out = resources / "vendored-s2-matched-repair-policy"
out.mkdir(exist_ok=True)
lock = (out/"pipeline.lock").open("a+")
fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
ready = json.loads((resources/"READY.json").read_bytes())
release = Path(ready.get("verified_release", "/home/zshan011/apps/aideal/releases/2026-12-16-sedonadb-treatments-fc8d660"))
sys.path.insert(0, str(release))
from scripts.sedonadb.run_treatment_evaluation_controller import bind, verify_binding, load_plan

def record(path, data):
    with path.open("x") as f:
        json.dump(data,f,indent=2)
        f.write("\n")

def read(p):
    return json.loads(p.read_bytes())

def checked(ref):
    p = Path(ref["path"])
    verify_binding({"path":str(p),"sha256":ref["sha256"]})
    if p.stat().st_size!=ref["bytes"]:
        raise ValueError("Incorrect recorded size for "+str(p))
    return p

auth = read(checked(ready["authoring_plan"]))
ev_path = checked(ready["evaluation_plan"])
ledger = checked(ready["development_ledger"])
ev = read(ev_path)
orig_release = Path(ev["release_root"])
audit_path = root/"BASELINE_FEEDBACK_AUDIT.json"
if bind(audit_path)["sha256"] != "bb35b92565e473809c178873195983cd197f2c56297619613dff4e42a9c3cbe3":
    raise ValueError("The offline baseline feedback audit changed")
audit = read(audit_path)
if any(row["differences"] for row in audit["conditions"].values()):
    raise ValueError("The treatment and baseline prompts differ")

for name, ref in ev["release_files"].items():
    verify_binding(ref)
    target = release/Path(ref["path"]).relative_to(orig_release)
    new = bind(target)
    if name == "adapter" and new["sha256"] != audit["adapter_sha256"]:
        raise ValueError("Planned adapter differs from the one checked on the saved requests")
    if name not in {"build_treatment_runtimes", "adapter"} and new["sha256"] != ref["sha256"]:
        raise ValueError("Unexpected change to "+name)
    ev["release_files"][name] = new
ev.update(release_root=str(release), controller_root=str(out/"evaluation-controller"),
          admission_complete=str(out/"admission/COMPLETE.json"),base_specs_root=str(out/"base-specs"),
          package=str(out/"evaluation-package"),output_root=str(out/"evaluation-results"))
evaluation_plan = out/"evaluation-plan.json"
if not args.baseline_only:
    record(evaluation_plan, ev)
    load_plan(evaluation_plan)
env = {**os.environ,"PYTHONDONTWRITEBYTECODE":"1",
       "PYTHONPATH":str(release)+":"+str(release/"vendor/aideal_engine/src")}
for key in ("GEMINI_API_KEY","GOOGLE_API_KEY"):
    env.pop(key,None)
runtime="/home/zshan011/apps/aideal/envs/2026-11-16-sedonadb/bin/python"
tools=Path("/home/zshan011/apps/aideal/envs/2026-12-15-sedonadb-build/bin")
s2root=root/"native-s2-build"
env.update(PATH=str(tools)+":"+env["PATH"],CMAKE_PREFIX_PATH=str(s2root/"prefix"),
           OPENSSL_ROOT_DIR="/home/zshan011/anaconda3", CMAKE_TOOLCHAIN_FILE=str(root/"source-build-openssl3-zlib/openssl.cmake"),
           CMAKE_BUILD_PARALLEL_LEVEL="3",CARGO_BUILD_JOBS="3")
geos_path = root/"wheel-geos/READY.json"
if bind(geos_path)["sha256"] != "0069827212f9f2c578b65696d70f79a92d2b7776afd287da25931d5750d3541d":
    raise ValueError("The measured GEOS link receipt changed")
geos = read(geos_path)
for binary in geos["libraries"].values():
    verify_binding(binary)
if (root/"wheel-geos/libgeos_c.so").resolve(strict=True) != Path(geos["libraries"]["geos_c"]["path"]):
    raise ValueError("The GEOS link name no longer resolves to Original")
env.update(geos["build_environment"], CARGO_BUILD_BUILD_DIR=str(root/"cargo-intermediates"))
if args.vendored_s2:
    proof_path = root / "s2-vendor-resolution/READY.json"
    proof = read(proof_path)
    failed = original_run / "admission/steps/01-build.json"
    previous = read(original_run / "admission-status.json")
    if (previous["returncode"] == 0
            or bind(failed) != proof["failed_receipt"]
            or any((original_run / name).exists() for name in
                   ("admission/COMPLETE.json", "evaluation-controller", "evaluation.log",
                    "evaluation-package", "evaluation-results"))
            or not all(proof.get(k) is True for k in
                       ("original_configure_failed", "corrected_configure_passed",
                        "vendored_s2_target_present"))):
        raise ValueError("Recovery must follow the recorded dependency failure before audience evaluation")
    verify_binding(proof["toolchain"])
    verify_binding(proof["previous_toolchain"])
    if (Path(proof["previous_toolchain"]["path"]) != Path(env["CMAKE_TOOLCHAIN_FILE"])
            or Path(proof["toolchain"]["path"]) != proof_path.parent / "vendored-s2.cmake"):
        raise ValueError("Unexpected S2 toolchain or previous OpenSSL configuration")
    env.update(CMAKE_TOOLCHAIN_FILE=proof["toolchain"]["path"],
               CARGO_BUILD_BUILD_DIR=str(out / "cargo-intermediates"))
    record(out / "HANDOFF.json", {"previous_admission": bind(failed),
           "configuration_test": bind(proof_path), "previous_handoff": bind(original_run / "HANDOFF.json"),
           "model_calls_for_recovery": 0, "imported_audience_trials": 0})
alias=Path(auth["alias"]["output"])/"AUTHORING.json"
hints=[Path(r["output"])/"AUTHORING.json" for r in auth["hints"]]
charged = [alias, *hints]
if "authoring_cost_receipts" in ready:
    charged = [checked(ref) for ref in ready["authoring_cost_receipts"]]
    if len(set(charged)) != len(charged) or not {alias, *hints}.issubset(charged):
        raise ValueError("Each development call must be counted once, including rejected proposals")

def step(label, cmd):
    start=time.monotonic()
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    print(label,stamp,flush=True)
    with (out/(label+".log")).open("x") as f:
        proc=subprocess.run(list(map(str,cmd)),env=env,cwd=release,stdout=f,stderr=subprocess.STDOUT)
    record(out/(label+"-status.json"),{"start_utc":stamp,"seconds":time.monotonic()-start,
                                     "returncode":proc.returncode})
    proc.check_returncode()

measured = root/"s2-matched/original-runtime.json"
if bind(measured)["sha256"] != "325d3c5342d8952234aa6cc179c7b62bc573e8534355ee6103655f7f9e6f2133":
    raise ValueError("Original runtime evidence changed")
def compare_original(path):
    original, rebuilt = read(measured), read(path)
    for field in ("scalar_names", "aggregate_names", "features", "operator_smokes"):
        if original[field] != rebuilt[field]:
            raise ValueError("Built baseline differs from the Original wheel on " + field)
    return {"installed_original": bind(measured), "source_build": bind(path),
            "same_sql_registry_features_and_smoke_results": True}

native_proof = root/"source-build-openssl3-zlib/READY.json"
if args.baseline_only:
    from scripts.sedonadb.build_treatment_runtimes import (
        build_runtime, describe_python_entrypoint, verify_clean_baseline)
    revision = "751453f04cd6e09842adf3073b2b3dac7d1777bc"
    base = root.parent/"sedonadb-treatments-2026-12-15/source-baseline"
    probe_source = root/"original-wheel-check/source"
    started = time.monotonic()
    try:
        os.environ.clear()
        os.environ.update(env)
        subprocess.run(["sha256sum", "--check", str(native_proof.parent/"dependency-hashes.txt")], check=True)
        # The previous attempt had already staged this exact source and all
        # submodules. Verify that tree again, retaining the failed build outputs.
        cache_lock = (root/"source-build-check/fetch.lock").open("a+")
        fcntl.flock(cache_lock, fcntl.LOCK_EX)
        check = read(root/"REGISTRY_CHECK.json")
        if not check["all_files_matched"] or check["locked_sha256"] != "f09fae7be8bb3174e05c6afdb34199e6dc0c7c04ba9fa237b1967adfbde27483":
            raise ValueError("The cached dependency has not been verified against Cargo.lock")
        verify_clean_baseline(base, revision)
        verify_clean_baseline(probe_source, revision)
        print("Building and installing isolated Original wheel", flush=True)
        result = build_runtime(probe_source, "baseline", out, tools/"maturin",
            describe_python_entrypoint(Path(runtime)), release/"scripts/sedonadb/preflight.py",
            release/"studies/sedonadb/evidence/configured_registry.json", out/"cargo-target")
        verify_clean_baseline(probe_source, revision)
        match = compare_original(Path(result["preflight"]["path"]))
        record(out/"BUILD.json", result)
        record(out/"COMPLETE.json", {**match, "wheel":result["wheel"], "geos":bind(geos_path),
            "registry_check":bind(root/"REGISTRY_CHECK.json"),
            "native_build":bind(native_proof), "elapsed_seconds":time.monotonic()-started,
            "provider_calls":0, "evaluation_trials":0})
    except Exception as exc:
        record(out/"FAILED.json", {"reason": str(exc), "elapsed_seconds": time.monotonic()-started})
        raise
    sys.exit(0)

print("Waiting for authoring, verified Original wheel, and handoff", flush=True)
while True:
    state=read(Path(auth["controller_root"])/"STATE.json")
    if state["plan_sha256"]!=ready["authoring_plan"]["sha256"] or state["status"]=="failed":
        raise RuntimeError("Authoring stopped or changed plan")
    if state["status"]!="complete":
        os.kill(state["controller_pid"],0)
    native_proof=root/"source-build-openssl3-zlib/READY.json"
    if not native_proof.is_file():
        os.kill(int((root/"openssl3-zlib-check.pid").read_text()),0)
    if (baseline_probe/"FAILED.json").exists():
        raise RuntimeError("Original wheel preflight failed; see original-wheel-single-builder/FAILED.json")
    if state["status"]=="complete" and (baseline_probe/"COMPLETE.json").is_file() and (out/"HANDOFF.json").is_file():
        break
    time.sleep(15)
subprocess.run(["sha256sum","--check",str(native_proof.parent/"dependency-hashes.txt")],check=True)
if read(native_proof).get("s2_c_api_compiled") is not True or not read(native_proof).get("openssl3_static_extension_loaded"):
    raise ValueError("Unverified S2 and OpenSSL build")
record(out/"toolchain.json",{"compile":bind(native_proof),"dependency_manifest":bind(native_proof.parent/"dependency-hashes.txt"),
    "geos":bind(geos_path),"standalone_baseline":bind(baseline_probe/"COMPLETE.json"),
    "saved_feedback_audit":bind(audit_path),
    "cmake_toolchain":bind(Path(env["CMAKE_TOOLCHAIN_FILE"])),"original_runtime":bind(measured)})
record(out/"authoring-source.json",{"state":bind(Path(auth["controller_root"])/"STATE.json"),
    "receipts":[bind(p) for p in (alias,*hints)],"s2":bind(s2root/"READY.json")})
step("admission",[runtime,"-Bu","-m","scripts.sedonadb.run_treatment_admission",
    "--alias-readiness",auth["alias"]["readiness"]["path"],"--alias-authoring",alias,
    "--hint-readiness",auth["hints"][0]["readiness"]["path"],
    *[v for p in hints for v in ["--hint-authoring",p]],"--development-ledger",ledger,
    "--baseline-source",root.parent/"sedonadb-treatments-2026-12-15/source-baseline",
    "--source-revision","751453f04cd6e09842adf3073b2b3dac7d1777bc",
    "--selected-manifest",ev["selected_manifest"]["path"],"--maturin",tools/"maturin","--python",runtime,
    "--expected-registry",release/"studies/sedonadb/evidence/configured_registry.json","--output",out/"admission"])
baseline = out/"admission/build/preflight/baseline.json"
record(out/"baseline-comparison.json", compare_original(baseline))
step("evaluation",[sys.executable,"-Bu","-m","scripts.sedonadb.run_treatment_evaluation_controller",
                   "--plan",evaluation_plan])
step("report",[sys.executable,"-Bu","-m","scripts.sedonadb.summarize_treatment_results",
    "--controller-completion",out/"evaluation-controller/COMPLETION.json",
    *[v for p in charged for v in ["--authoring",p]],
    "--input-price","0.25","--output-price","1.50","--output",out/"final-report"])
