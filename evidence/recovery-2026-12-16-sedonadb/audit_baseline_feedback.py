"""Replay the proposed repair policy against the prompts saved under O and D1. No model calls."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
import runpy
import sys
from tempfile import TemporaryDirectory


def bound_bytes(record):
    data = Path(record["path"]).read_bytes()
    if sha256(data).hexdigest() != record["sha256"]:
        raise ValueError("Changed evidence: " + record["path"])
    return data


def check_chain(entry, *, root, old, new, strip_code, model):
    api, chain = entry
    counts = Counter()
    differences = []
    previous = None
    for number, row in enumerate(chain):
        folder = Path(row["result"]).parent
        if folder != root/"apis"/sha256(api.encode()).hexdigest()[:20]/f"round_{number:02d}":
            raise ValueError(f"Wrong evidence directory for {api} round {number}")
        stable = json.loads((folder/"STABLE.json").read_bytes())
        refs = {Path(b["path"]): b for b in stable["bindings"]}
        recorded = json.loads(bound_bytes(refs[folder/"ROUND.json"]))
        result = json.loads(bound_bytes(refs[folder/"result.json"]))
        metric = result["metrics"][api]
        if recorded["api"] != api or recorded["logical_round"] != number or row["logical_round"] != number:
            raise ValueError("Round identity mismatch")
        if old["terminal"](metric) != stable["outcome"] or stable["outcome"] != row["outcome"]:
            raise ValueError("Stored verdict mismatch")
        if new["terminal"](metric) != stable["outcome"]:
            differences.append([api, number, "terminal_classification"])
        counts[f"R{number}_rounds"] += 1
        if previous is None:
            if recorded["context"] != "":
                raise ValueError("Unexpected feedback in the initial attempt")
            expected = "(none; fresh initial attempt)"
        else:
            rebuilt, receipt = new["feedback"](previous, api, number, strip_code)
            expected = recorded["context"]
            # feedback() fingerprints each file it read. Match those bindings to
            # the ones captured when the original request was constructed.
            if receipt["bindings"] != recorded["context_receipt"]["bindings"]:
                raise ValueError("Different inputs to the repair selector")
            if rebuilt == expected:
                counts[f"R{number}_replayed_identically"] += 1
            else:
                differences.append([api, number, "feedback_bytes"])
        attempts = metric["attempt_evidence"]
        if not attempts:
            raise ValueError("Missing request evidence")
        for attempt in attempts:
            request = json.loads(bound_bytes(refs[Path(attempt)/"request.json"]))
            if (request["api"] != api or request["round"] != 0
                    or (request["provider"], request["model"], request["max_output_tokens"]) != model):
                raise ValueError("Target, model or output allowance changed")
            if expected not in request["user"] or not request["user"].endswith(new["INSTRUCTION"]):
                differences.append([api, number, "delivered_feedback_or_study_instruction"])
            else:
                counts[f"R{number}_verified_requests"] += 1
        previous = result
    return counts, differences


def audit(study, plan_path, adapter, temp):
    plan = json.loads(plan_path.read_bytes())
    current = plan["repair_context"]
    bound_bytes(current)
    new = runpy.run_path(current["path"])
    # Construct the same runner package layout as the experiment freezer. Only
    # configure it; this audit must never call its model or execute a trial.
    (temp/"matched_alias_repairs_v3.py").write_bytes(bound_bytes(plan["shared_runner"]))
    (temp/"repair_context.py").write_bytes(bound_bytes(current))
    local_adapter = temp/"matched_treatment_repairs.py"
    local_adapter.write_bytes(adapter.read_bytes())
    runner = runpy.run_path(str(local_adapter))["_load_shared_runner"]()
    report = {"adapter_sha256": sha256(adapter.read_bytes()).hexdigest(), "treatment_policy": current["sha256"], "treatment_version": new["POLICY"]["version"],
              "scope": "Saved original-documentation and generated-README trajectories. A matching replay says nothing about different failures that future treatments may produce.",
              "conditions": {}, "provider_calls_by_audit": 0}
    source = study/"ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2"
    engine = None
    pinned = None
    for arm, spec_key in (("original", "original_spec"), ("generated_d1", "generated_spec")):
        root = source/arm
        raw = (root/"completion.json").read_bytes()
        completion = json.loads(raw)
        launch = json.loads(bound_bytes(completion["launch"]))
        if (not completion["complete"] or completion["selected"] != len(completion["rows"])
                or completion["selected"] != len(set(launch["api_ids"]))
                or set(launch["api_ids"]) != set(completion["rows"])):
            raise ValueError("Incomplete cohort")
        spec = json.loads(bound_bytes(plan[spec_key]))
        if plan[spec_key] not in launch["bindings"]:
            raise ValueError("Different baseline specifications")
        refs = [r for r in launch["bindings"] if Path(r["path"]).name == "repair_context.py"]
        if len(refs) != 1:
            raise ValueError("Expected one original repair context binding")
        bound_bytes(refs[0])
        old = runpy.run_path(refs[0]["path"])
        # The frozen November launcher installed its own v2 policy into the
        # underlying module. The baseline launch records that effective policy.
        wrapper_ref, = [r for r in launch["bindings"] if Path(r["path"]).name == "matched_native_repair_v2.py"]
        bound_bytes(wrapper_ref)
        wrapper = runpy.run_path(wrapper_ref["path"])
        if wrapper["POLICY_V2"] != launch["policy"] or old["INSTRUCTION"] != new["INSTRUCTION"]:
            raise ValueError("Study instructions or recorded baseline policy differ")
        binding = (spec["release"], spec["release_binding_sha256"], spec["engine_helper"])
        if engine is None:
            engine = runner.load_engine(spec)
            pinned = binding
        elif binding != pinned:
            raise ValueError("The two conditions require different evaluator releases")
        cfg = runner.configured(spec, engine)
        baseline_text = launch["native_inputs"]["execute_config"]["exec_hints"]
        if cfg.comprehension["execute"]["exec_hints"] != baseline_text:
            raise ValueError("Treatment runner does not reproduce the baseline execution instructions")
        sys.path.insert(0, str(Path(spec["release"])/"vendor/aideal_engine/src"))
        from aideal.doc_check_inputs import _strip_fences
        strip_code = partial(_strip_fences, strip_imports=bool(launch["native_inputs"]["execute_config"].get("strip_snippet_imports", False)))
        model = tuple(spec["model_contract"][key] for key in ("provider","model","max_output_tokens"))
        counts = Counter()
        differences = []
        check = partial(check_chain, root=root, old=old, new=new, strip_code=strip_code, model=model)
        with ThreadPoolExecutor(max_workers=6) as pool:
            for partial_counts, issues in pool.map(check, completion["rows"].items()):
                counts.update(partial_counts)
                differences.extend(issues)
        report["conditions"][arm] = {"targets": completion["selected"], "model_and_output_cap": model,
            "execution_instructions_sha256": sha256(baseline_text.encode()).hexdigest(),
            "baseline_policy_sha256": refs[0]["sha256"], "completion_sha256": sha256(raw).hexdigest(),
            "baseline_version": launch["policy"]["version"], "prompt_contract": launch["native_inputs"]["prompt_contract"],
            "counts": dict(counts), "differences": differences}
    return report


if __name__ == "__main__":
    with TemporaryDirectory(prefix="sedona-prompt-audit-") as temp:
        result = audit(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[4]), Path(temp))
    with Path(sys.argv[3]).open("x") as output:
        json.dump(result, output, indent=2)
        output.write("\n")
    print({arm: v["counts"] for arm,v in result["conditions"].items()})
