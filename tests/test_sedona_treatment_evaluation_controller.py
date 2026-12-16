import hashlib
import fcntl
import json
from pathlib import Path
import tempfile
import unittest
import os
import sys
import time
from unittest.mock import patch

from scripts.sedonadb.derive_treatment_base_specs import (
    derive,
    json_digest,
)
from scripts.sedonadb.freeze_treatment_conditions import verify_base_derivation
from scripts.sedonadb.run_treatment_evaluation_controller import (
    active_markers,
    active_slot_count,
    bind_executable,
    execute_condition,
    expected_conditions,
    OWNERSHIP_SCHEMA,
    provider_slot,
    provider_resume_count,
    record_provider_resume,
    load_plan,
    release_environment,
    run_live_condition,
    seal,
    valid_completion,
    valid_provider_pending,
    verify_ownership,
    verify_package,
    verify_plan_inputs,
    verify_executable,
    verify_current_binding,
    wait_for_stable_json,
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def binding(path):
    path = Path(path).resolve()
    return {"path": str(path), "sha256": digest(path)}


def write_json(path, value):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(value))


class SedonaTreatmentBaseDerivationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ids = [f"sql:ST_Test_{number:03d}" for number in range(217)]
        self.selected = self.root / "selected.json"
        write_json(self.selected, self.ids)
        self.original_completion = self.root / "original-completion.json"
        self.generated_completion = self.root / "generated-completion.json"
        write_json(self.original_completion, {"condition": "original"})
        write_json(self.generated_completion, {"condition": "generated_readme"})
        self.readme = self.root / "README.md"
        self.readme.write_text("# generated\n")
        self.original_docs = self.root / "original-docs.json"
        write_json(self.original_docs, {"documents": ["original"]})
        common = {
            "schema": 1, "library": "sedonadb", "trials": 1, "mode": "live",
            "api_ids": self.ids, "api_manifest": binding(self.selected),
            "model_contract": {"model": "gemini-3.1-flash-lite"},
            "prepared_config": {"path": "same", "sha256": "c" * 64},
            "runtime": {"command": "same"}, "namespace_root": "/old",
        }
        self.original = self.root / "original.json"
        self.generated = self.root / "generated.json"
        write_json(self.original, {
            **common, "condition": "original", "generated_readme": None,
            "document_bindings": [binding(self.original_docs)], "output": "/old/original",
            "reference_bindings": [binding(self.original_completion)],
        })
        write_json(self.generated, {
            **common, "condition": "generated_readme",
            "generated_readme": binding(self.readme),
            "document_bindings": [binding(self.original_docs), binding(self.readme)],
            "output": "/old/generated",
            "reference_bindings": [binding(self.generated_completion)],
        })
        split_body = {
            "schema": "aideal.sedonadb_development_split.v1", "status": "reviewed",
            "evidence_relation": "adaptive_same_api_bank_prior_r0",
            "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
            "held_out_evidence_included": False,
            "selected_manifest": binding(self.selected),
            "results": [binding(self.original_completion), binding(self.generated_completion)],
        }
        self.split = self.root / "split.json"
        write_json(self.split, {**split_body, "sha256": json_digest(split_body)})

    def test_derives_one_verified_reference_union_without_execution_changes(self):
        receipt = derive(self.original, self.generated, self.split,
                         self.root / "derived")
        self.assertEqual("matched", receipt["status"])
        self.assertEqual(2, receipt["verified_reference_count"])
        left = json.loads((self.root / "derived/original.json").read_text())
        right = json.loads((self.root / "derived/generated_d1.json").read_text())
        self.assertEqual(left["reference_bindings"], right["reference_bindings"])
        self.assertEqual(left["model_contract"], right["model_contract"])
        self.assertIsNone(left["generated_readme"])
        self.assertEqual(binding(self.readme), right["generated_readme"])
        self.assertFalse(left["base_spec_derivation"]["execution_fields_changed"])
        verified = verify_base_derivation(
            self.root / "derived/DERIVATION.json",
            self.root / "derived/original.json",
            self.root / "derived/generated_d1.json", digest(self.selected))
        self.assertEqual("matched", verified["status"])

    def test_rejects_an_unexpected_model_difference(self):
        value = json.loads(self.generated.read_text())
        value["model_contract"] = {"model": "another-model"}
        write_json(self.generated, value)
        with self.assertRaisesRegex(ValueError, "Unexpected Original/D1 differences"):
            derive(self.original, self.generated, self.split, self.root / "derived")

    def test_accepts_verified_sizes_in_workflow_split_and_rejects_wrong_size(self):
        split = json.loads(self.split.read_text())
        del split["sha256"]
        for ref in [split["selected_manifest"], *split["results"]]:
            ref["bytes"] = Path(ref["path"]).stat().st_size
        write_json(self.split, {**split, "sha256": json_digest(split)})
        derive(self.original, self.generated, self.split, self.root / "derived")
        split["results"][0]["bytes"] += 1
        write_json(self.split, {**split, "sha256": json_digest(split)})
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            derive(self.original, self.generated, self.split, self.root / "invalid")

    def test_rejects_a_changed_reference(self):
        self.original_completion.write_text("changed")
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            derive(self.original, self.generated, self.split, self.root / "derived")


class SedonaTreatmentEvaluationControllerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_factor_sets_map_only_to_available_conditions(self):
        self.assertEqual({"aliases": "A", "readme_alias": "D1+A"},
                         expected_conditions({"alias"}))
        self.assertEqual({"error_hints": "H", "readme_error_hints": "D1+H"},
                         expected_conditions({"hint"}))
        self.assertEqual(6, len(expected_conditions({"alias", "hint"})))

    def test_plan_binds_controller_and_every_future_namespace(self):
        repository = Path(__file__).resolve().parents[1]
        key = self.root / "key.txt"
        key.write_text("not-a-real-key")
        os.chmod(key, 0o600)
        inputs = {}
        for name in ("original", "generated", "split", "selected", "runner", "repair"):
            path = self.root / f"{name}.json"
            write_json(path, {"name": name})
            inputs[name] = binding(path)
        controller = repository / "scripts/sedonadb/run_treatment_evaluation_controller.py"
        deriver = repository / "scripts/sedonadb/derive_treatment_base_specs.py"
        freezer = repository / "scripts/sedonadb/freeze_treatment_conditions.py"
        python_entrypoint = repository / "scripts/sedonadb/python_entrypoint.py"
        adapter = repository / "scripts/sedonadb/matched_treatment_repairs.py"
        validate_alias = repository / "scripts/sedonadb/validate_alias_runtimes.py"
        build_runtimes = repository / "scripts/sedonadb/build_treatment_runtimes.py"
        workflow_ablation = repository / "workflow/ablation.py"
        plan = self.root / "plan.json"
        write_json(plan, {
            "schema": "aideal.sedonadb_treatment_evaluation_controller.v1",
            "release_root": str(repository),
            "release_files": {"controller": binding(controller),
                              "deriver": binding(deriver), "freezer": binding(freezer),
                              "python_entrypoint": binding(python_entrypoint),
                              "adapter": binding(adapter),
                              "validate_alias_runtimes": binding(validate_alias),
                              "build_treatment_runtimes": binding(build_runtimes),
                              "workflow_ablation": binding(workflow_ablation)},
            "controller_python": bind_executable(Path(sys.executable)),
            "key_file": str(key),
            "controller_root": str(self.root / "controller"),
            "admission_complete": str(self.root / "future-admission.json"),
            "original_spec": inputs["original"], "generated_spec": inputs["generated"],
            "development_split": inputs["split"], "selected_manifest": inputs["selected"],
            "shared_runner": inputs["runner"], "repair_context": inputs["repair"],
            "base_specs_root": str(self.root / "bases"),
            "package": str(self.root / "package"),
            "output_root": str(self.root / "output"),
            "provider_slots_root": str(self.root / "provider-slots"),
            "provider_capacity": 3, "poll_seconds": 15, "stable_samples": 2,
            "wait_seconds": 172800, "provider_resume_limit": 2,
            "provider_resume_delay_seconds": 60,
            "worker_markers": [{"id": "existing_lane",
                                "patterns": ["/specs/existing.json"],
                                "release_receipt": str(self.root / "future-completion.json"),
                                "release_schema": "test.completion.v1",
                                "release_status": "complete",
                                "release_owner": inputs["split"], "slots": 1}],
            "condition_order": list(expected_conditions({"alias", "hint"})),
        })
        value = load_plan(plan)
        self.assertEqual(3, value["provider_capacity"])
        self.assertEqual(str(self.root / "output"), value["output_root"])
        for name in ("deriver", "freezer"):
            bad = json.loads(plan.read_text())
            # Use another file that is guaranteed to be part of the minimal
            # cluster release; the test must not depend on a top-level README.
            bad["release_files"][name] = binding(controller)
            bad_plan = self.root / f"bad-{name}.json"
            write_json(bad_plan, bad)
            with self.subTest(script=name), self.assertRaisesRegex(
                    ValueError, "another release dependency"):
                load_plan(bad_plan)
        plan_ref = binding(plan)
        verify_plan_inputs(plan_ref, value)
        plan.write_text(plan.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "changed"):
            verify_plan_inputs(plan_ref, value)

    def test_active_markers_count_logical_lanes_not_shell_children(self):
        owner = self.root / "owner.json"
        write_json(owner, {"owner": 1})
        owner_ref = binding(owner)
        markers = [
            {"id": "lane_a", "patterns": ["/specs/a.json"],
             "release_receipt": str(self.root / "a-complete.json"),
             "release_schema": "test.complete.v1", "release_status": "complete",
             "release_owner": owner_ref, "slots": 2},
            {"id": "lane_b", "patterns": ["/specs/b.json"],
             "release_receipt": str(self.root / "b-complete.json"),
             "release_schema": "test.complete.v1", "release_status": "complete",
             "release_owner": owner_ref, "slots": 1},
        ]
        active = active_markers(markers, [
            (100, "sh -c python runner --spec /specs/a.json"),
            (101, "python runner --spec /specs/a.json"),
            (102, "python runner --spec /specs/b.json"),
        ])
        self.assertEqual([100, 101], active["lane_a"])
        self.assertEqual([102], active["lane_b"])
        self.assertEqual(3, active_slot_count(markers, active))

        # A process gap remains reserved until the owning controller writes its
        # reviewed terminal receipt; this prevents two waiters taking one slot.
        reserved = active_markers(markers, [])
        self.assertEqual([-1], reserved["lane_a"])
        write_json(self.root / "a-complete.json", {
            "schema": "test.complete.v1", "status": "complete",
            "admission": owner_ref,
        })
        # A valid terminal receipt never hides a still-running matching worker.
        still_live = active_markers(markers, [(103, "python --spec /specs/a.json")])
        self.assertEqual([103], still_live["lane_a"])
        released = active_markers(markers, [])
        self.assertEqual([], released["lane_a"])
        self.assertEqual([-1], released["lane_b"])

    def test_completion_and_provider_pending_are_bound_to_the_current_launch(self):
        root = self.root / "condition"
        root.mkdir()
        launch = root / "LAUNCH.json"
        write_json(launch, {"condition": "aliases", "policy": "current"})
        completion = root / "completion.json"
        rows = {f"sql:ST_{number:03d}": [] for number in range(217)}
        write_json(completion, {
            "condition": "aliases", "complete": True, "selected": 217,
            "rows": rows, "imported_rounds": 0,
            "terminal_counts": {"pass": 217, "fail": 0,
                                                "infra": 0, "provider_pending": 0},
            "launch": binding(launch),
        })
        self.assertTrue(valid_completion(completion, "aliases", launch))
        imported = json.loads(completion.read_text())
        imported["imported_rounds"] = 1
        write_json(completion, imported)
        self.assertFalse(valid_completion(completion, "aliases", launch))
        imported["imported_rounds"] = 0
        write_json(completion, imported)
        write_json(launch, {"condition": "aliases", "policy": "changed"})
        self.assertFalse(valid_completion(completion, "aliases", launch))

        pending = root / "result.json"
        partial_rows = {"sql:ST_Test": []}
        write_json(pending, {
            "condition": "aliases", "complete": False, "selected": 217,
            "rows": partial_rows, "launch": binding(launch), "imported_rounds": 0,
            "terminal_counts": {"pass": 0, "fail": 0, "infra": 0,
                                "provider_pending": 1},
        })
        self.assertTrue(valid_provider_pending(pending, "aliases", launch))
        value = json.loads(pending.read_text())
        value["imported_rounds"] = 1
        write_json(pending, value)
        self.assertFalse(valid_provider_pending(pending, "aliases", launch))
        value["imported_rounds"] = 0
        write_json(pending, value)
        write_json(launch, {"condition": "aliases", "policy": "new"})
        self.assertFalse(valid_provider_pending(pending, "aliases", launch))

    def test_executable_binding_preserves_a_venv_symlink(self):
        target = self.root / "python3"
        target.write_text("#!/bin/sh\n")
        target.chmod(0o755)
        link = self.root / "python"
        link.symlink_to(target)
        ref = bind_executable(link)
        self.assertEqual(str(link), ref["path"])
        self.assertEqual(str(target.resolve()), ref["resolved"]["path"])
        self.assertEqual(ref, verify_executable(ref))

    def test_captured_admission_and_resume_counter_are_immutable(self):
        admission = self.root / "admission.json"
        write_json(admission, {"status": "ready"})
        admission_ref = binding(admission)
        verify_current_binding(admission_ref)
        admission.write_text('{"status":"changed"}')
        with self.assertRaisesRegex(ValueError, "changed"):
            verify_current_binding(admission_ref)

        launch = self.root / "LAUNCH.json"
        write_json(launch, {"condition": "aliases"})
        counter = self.root / "resumes.json"
        record_provider_resume(counter, "aliases", launch, 2)
        self.assertEqual(2, provider_resume_count(counter, "aliases", launch))
        write_json(launch, {"condition": "changed"})
        with self.assertRaisesRegex(ValueError, "another launch"):
            provider_resume_count(counter, "aliases", launch)

    def test_admission_stop_receipt_ends_wait_promptly(self):
        complete = self.root / "admission/COMPLETE.json"
        stopped = complete.with_name("STOPPED.json")
        write_json(stopped, seal({
            "schema": "aideal.sedonadb_treatment_admission_stop.v1",
            "status": "stopped_without_evaluation",
            "reason": "all treatment proposals failed validation",
            "provider_calls_by_this_driver": 0,
            "evaluation_trials": 0,
            "artifacts": [],
        }))
        with patch(
                "scripts.sedonadb.run_treatment_evaluation_controller.STOP.wait",
                return_value=False):
            with self.assertRaisesRegex(
                    RuntimeError, "all treatment proposals failed validation"):
                wait_for_stable_json(
                    complete, time.monotonic() + 1, 0.01, stop_path=stopped)

    def test_malformed_admission_stop_receipt_fails_closed(self):
        complete = self.root / "admission/COMPLETE.json"
        stopped = complete.with_name("STOPPED.json")
        write_json(stopped, {
            "schema": "aideal.sedonadb_treatment_admission_stop.v1",
            "status": "stopped_without_evaluation",
            "reason": "unsealed",
            "provider_calls_by_this_driver": 0,
            "evaluation_trials": 0,
            "artifacts": [],
        })
        with patch(
                "scripts.sedonadb.run_treatment_evaluation_controller.STOP.wait",
                return_value=False):
            with self.assertRaisesRegex(ValueError, "Malformed"):
                wait_for_stable_json(
                    complete, time.monotonic() + 1, 0.01, stop_path=stopped)

    def test_live_worker_starts_a_killable_process_group(self):
        fake = type("FakeProcess", (), {"wait": lambda self: 0})()
        with patch("scripts.sedonadb.run_treatment_evaluation_controller.subprocess.Popen",
                   return_value=fake) as opened:
            code = run_live_condition(["python", "runner.py"], cwd=self.root,
                                      log=self.root / "worker.log", env={})
        self.assertEqual(0, code)
        self.assertTrue(opened.call_args.kwargs["start_new_session"])

    def test_provider_slot_holds_an_atomic_host_wide_lease(self):
        plan_file = self.root / "plan.json"
        write_json(plan_file, {"plan": 1})
        plan = {
            "worker_markers": [], "provider_capacity": 1,
            "stable_samples": 1, "poll_seconds": 1,
            "provider_slots_root": str(self.root / "global-slots"),
        }
        state = {}
        with patch("scripts.sedonadb.run_treatment_evaluation_controller.active_markers",
                   return_value={}), \
             patch("scripts.sedonadb.run_treatment_evaluation_controller.verify_plan_inputs"), \
             patch("scripts.sedonadb.run_treatment_evaluation_controller.write_state"):
            with provider_slot(plan, binding(plan_file), self.root, state) as slot:
                with open(slot, "a+") as competing:
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(competing.fileno(),
                                    fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_no_provider_preparation_scrubs_credentials(self):
        with patch.dict(os.environ, {"GOOGLE_API_KEY": "secret-a",
                                     "GEMINI_API_KEY": "secret-b"}):
            environment = release_environment({"release_root": str(
                Path(__file__).resolve().parents[1])})
        self.assertNotIn("GOOGLE_API_KEY", environment)
        self.assertNotIn("GEMINI_API_KEY", environment)

    def test_exit_two_resumes_only_a_bound_provider_pending_round(self):
        package = self.root / "package"
        output = self.root / "output"
        condition_root = output / "aliases"
        package.mkdir(); condition_root.mkdir(parents=True)
        launch = condition_root / "LAUNCH.json"
        write_json(launch, {"condition": "aliases", "policy": "current"})
        key = self.root / "key.txt"; key.write_text("test-key"); os.chmod(key, 0o600)
        spec = package / "spec.json"; write_json(spec, {"condition": "aliases"})
        adapter = package / "runner.py"; adapter.write_text("# runner\n")
        plan_file = self.root / "plan-ref.json"; write_json(plan_file, {"plan": 1})
        plan = {
            "output_root": str(output), "package": str(package),
            "key_file": str(key), "controller_python": bind_executable(Path(sys.executable)),
            "provider_resume_limit": 1, "provider_resume_delay_seconds": 1,
        }
        admission = self.root / "admission.json"; write_json(admission, {"value": 1})
        admission_ref = binding(admission)
        state = {"jobs": {"aliases": {"status": "pending"}}}
        calls = 0

        def worker(*_args, **_kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                write_json(condition_root / "result.json", {
                    "condition": "aliases", "complete": False, "selected": 217,
                    "rows": {"sql:ST_Test": []}, "launch": binding(launch),
                    "imported_rounds": 0,
                    "terminal_counts": {"provider_pending": 1, "infra": 0},
                })
                return 2
            rows = {f"sql:ST_{number:03d}": [] for number in range(217)}
            write_json(condition_root / "completion.json", {
                "condition": "aliases", "complete": True, "selected": 217,
                "rows": rows, "imported_rounds": 0,
                "terminal_counts": {"pass": 217, "fail": 0,
                                                    "infra": 0, "provider_pending": 0},
                "launch": binding(launch),
            })
            return 0

        with patch("scripts.sedonadb.run_treatment_evaluation_controller.provider_slot") \
                as slot, \
             patch("scripts.sedonadb.run_treatment_evaluation_controller.verify_plan_inputs"), \
             patch("scripts.sedonadb.run_treatment_evaluation_controller.run_live_condition",
                   side_effect=worker), \
             patch("scripts.sedonadb.run_treatment_evaluation_controller.STOP.wait",
                   return_value=False):
            slot.return_value.__enter__.return_value = "slot-0"
            resumes = execute_condition(
                plan, binding(plan_file), admission_ref,
                self.root / "controller", state, "aliases", spec, adapter)
        self.assertEqual(1, resumes)
        self.assertEqual(2, calls)

    def test_freeze_ownership_cannot_be_reused_by_another_plan(self):
        artifact = self.root / "artifact.json"
        write_json(artifact, {"value": 1})
        expected = {
            "schema": OWNERSHIP_SCHEMA, "plan": binding(artifact),
            "admission": binding(artifact), "runtime_manifest": binding(artifact),
            "derivation": binding(artifact), "freezer": binding(artifact),
            "selected_manifest": binding(artifact), "shared_runner": binding(artifact),
            "repair_context": binding(artifact),
            "controller_python": bind_executable(Path(sys.executable)),
            "package": str(self.root / "package"),
            "output_root": str(self.root / "output"),
            "provider_calls": 0, "evaluation_trials": 0,
        }
        receipt = self.root / "ownership.json"
        write_json(receipt, seal({**expected, "status": "authorized"}))
        self.assertEqual("authorized",
                         verify_ownership(receipt, expected, "authorized")["status"])
        changed = {**expected, "package": str(self.root / "another-package")}
        with self.assertRaisesRegex(ValueError, "another plan"):
            verify_ownership(receipt, changed, "authorized")

    def test_package_verification_requires_fresh_exact_condition_specs(self):
        package = self.root / "package"
        output = self.root / "evaluation"
        (package / "specs").mkdir(parents=True)
        files = {}
        for condition in ("aliases", "readme_alias"):
            root = output / condition
            root.mkdir(parents=True)
            write_json(root / "LAUNCH.json", {"condition": condition})
            spec = package / "specs" / f"sedonadb.{condition}.json"
            write_json(spec, {
                "condition": condition, "output": str(root),
                "initial_round_plan": {"decision": "fresh_r0_required",
                                       "imported_outcomes": 0},
            })
            files[str(spec.relative_to(package))] = digest(spec)
        write_json(package / "PACKAGE_MANIFEST.json", {
            "schema": "aideal.sedonadb_treatment_conditions_package.v1",
            "status": "prepared_not_launched", "namespace": output.name,
            "conditions": {"aliases": "A", "readme_alias": "D1+A"},
            "targets_per_condition": 217, "files": files,
            "provider_calls": 0, "evaluation_launched": False,
        })
        manifest, specs = verify_package(package, output, {"alias"})
        self.assertEqual("prepared_not_launched", manifest["status"])
        self.assertEqual({"aliases", "readme_alias"}, set(specs))
        value = json.loads(specs["aliases"].read_text())
        value["initial_round_plan"]["imported_outcomes"] = 1
        write_json(specs["aliases"], value)
        with self.assertRaisesRegex(ValueError, "file changed"):
            verify_package(package, output, {"alias"})


if __name__ == "__main__":
    unittest.main()
