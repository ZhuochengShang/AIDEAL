from copy import deepcopy
import hashlib
import importlib.util
import json
from pathlib import Path
import shlex
import shutil
import tempfile
import unittest
from unittest.mock import patch

from scripts.sedonadb.freeze_treatment_conditions import (
    CONDITIONS, build_specs, freeze_alias_interfaces, frozen_runtime_command, json_digest, selected_ids,
    validated_runtimes,
    verify_spec_runtime_files,
)
from scripts.sedonadb.python_entrypoint import (
    describe_python_entrypoint,
    python_entrypoint_artifacts,
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def binding(path):
    path = Path(path).resolve()
    return {"path": str(path), "sha256": digest(path)}


def write_json(path, value, *, seal=False):
    if seal:
        value = {**value, "sha256": json_digest(value)}
    Path(path).write_text(json.dumps(value))
    return value


class SedonaTreatmentFreezeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ids = [f"sql:ST_Test_{number:03d}" for number in range(217)]
        self.selected = self.root / "selected.json"
        self.selected.write_text(json.dumps(self.ids))
        self.interface = self.root / "aliases.json"
        self.interface.write_text(json.dumps({self.ids[0]:
            "Installed SQL alias: ST_ClearTest(...) delegates to ST_Test_000(...). A clearer name."}))
        self.alias_map = self.root / "alias-map.json"
        self.alias_map.write_text(json.dumps({"schema_version": 1,
            "aliases_by_target": {"ST_Test_000": ["ST_ClearTest"]}}))
        self.alias_sha = "a" * 64; self.hint_sha = "b" * 64
        self.alias_treatment = self.root / "alias-candidate.json"
        write_json(self.alias_treatment, {"sha256": self.alias_sha, "aliases": [
            {"name": "ST_ClearTest", "target_function": self.ids[0], "rationale": "A clearer name."}]})
        self.hint_proposal = self.root / "hint-proposal.json"
        write_json(self.hint_proposal, {"sha256": self.hint_sha})
        self.receipts = {}
        self.runtime_file = self.root / "runtime.py"; self.runtime_file.write_text("# runtime\n")
        self.repair_context = self.root / "repair_context.py"
        self.repair_context.write_text(
            "POLICY = {'version': 'matched-native-repair-3', 'max_repairs': 2}\n")
        self.derivation = self.root / "DERIVATION.json"
        self.derivation.write_text("{}")
        self.build = self.root / "build.json"; self.build.write_text("{}")
        self.plan = self.root / "plan.json"; self.plan.write_text("{}")
        self.process = self.root / "process.json"; self.process.write_text("{}")
        self.request = self.root / "request.json"; self.request.write_text("{}")
        self.stdout = self.root / "stdout.txt"; self.stdout.write_text("__DONE__\n")
        self.stderr = self.root / "stderr.txt"; self.stderr.write_text("")
        self.python = self.root / "python"; self.python.write_text("#!/bin/sh\n")
        self.python.chmod(0o755)
        self.python_identity = describe_python_entrypoint(self.python)
        self.python_artifacts = python_entrypoint_artifacts(self.python_identity)
        self.python_helper = self.root / "python_entrypoint.py"
        self.python_helper.write_text("# entrypoint verifier\n")
        self.launcher = self.root / "launcher.py"; self.launcher.write_text("# launcher\n")
        self.helper = self.root / "helper.py"; self.helper.write_text("# helper\n")

        execution = {key: binding(path) for key, path in {
            "request": self.request, "process": self.process,
            "stdout": self.stdout, "stderr": self.stderr,
        }.items()}
        self.alias_native = self.root / "alias-native.json"
        write_json(self.alias_native, {
            "schema": "aideal.sedonadb_alias_runtime_validation.v1",
            "status": "validated", "build": binding(self.build),
            "candidate": binding(self.alias_treatment),
            "checks": [{"valid": True}, {"valid": True}],
            "executions": {name: execution for name in ("baseline", "alias", "combined")},
            "provider_calls": 0, "evaluation_trials": 0,
        }, seal=True)
        self.alias_validation = self.root / "alias-admission.json"
        write_json(self.alias_validation, {
            "schema": "aideal.sedonadb_alias_admission.v1", "status": "validated",
            "build": binding(self.build), "candidate": binding(self.alias_treatment),
            "validation": binding(self.alias_native), "checks": 2,
            "provider_calls": 0, "evaluation_trials": 0,
        }, seal=True)

        hint_controls = []
        for name in ("hint-only", "combined"):
            path = self.root / f"{name}-controls.json"
            write_json(path, {
                "schema": "aideal.source_hint_control_validation.v1",
                "status": "validated", "protocol": "test",
                "proposal": binding(self.hint_proposal), "plan": binding(self.plan),
                "checks": [{"valid": True}],
                "records": [{"request": binding(self.request),
                              "process": binding(self.process),
                              "stdout": binding(self.stdout),
                              "stderr": binding(self.stderr)}],
                "provider_calls": 0, "installation_performed": False,
                "artifacts": [binding(self.hint_proposal), binding(self.plan)],
            }, seal=True)
            hint_controls.append(path)
        self.hint_validation = self.root / "hint-admission.json"
        write_json(self.hint_validation, {
            "schema": "aideal.sedonadb_hint_admission.v1", "status": "validated",
            "build": binding(self.build), "proposal": binding(self.hint_proposal),
            "hint_only_validation": binding(hint_controls[0]),
            "combined_validation": binding(hint_controls[1]), "checks": 2,
            "provider_calls": 0, "evaluation_trials": 0,
        }, seal=True)

        self.ledger = self.root / "ledger.json"; self.ledger.write_text("{}")
        self.program = self.root / "ApiTest.py"; self.program.write_text("print('__DONE__')\n")
        self.target = self.root / "target.json"; self.target.write_text("{}")
        self.command_smoke = self.root / "command-smoke.json"
        write_json(self.command_smoke, {
            "schema": "aideal.sedonadb_final_command_smoke.v1", "status": "validated",
            "development_ledger": binding(self.ledger), "program": binding(self.program),
            "requested_target": binding(self.target),
            "runtimes": [{"runtime": name, "command": "python ApiTest.py",
                          "returncode": 0, "stdout": binding(self.stdout),
                          "stderr": binding(self.stderr)}
                         for name in ("alias", "hint", "combined")],
            "provider_calls": 0, "evaluation_trials": 0,
        }, seal=True)
        runtimes = {}
        for name, aliases, hints in (("alias", True, False), ("hint", False, True),
                                     ("combined", True, True)):
            site = self.root / f"site-{name}"; site.mkdir()
            installed = site / "sedonadb.py"; installed.write_text(f"# {name}\n")
            tree_sha = json_digest([["sedonadb.py", digest(installed)]])
            tree = self.root / f"tree-{name}.json"
            write_json(tree, {"schema": "aideal.runtime_tree.v1", "root": str(site),
                              "tree_sha256": tree_sha,
                              "files": [{"path": "sedonadb.py",
                                         "sha256": digest(installed)}]})
            wheel = self.root / f"{name}.whl"; wheel.write_text("wheel")
            extension = self.root / f"{name}.so"; extension.write_text("extension")
            preflight = self.root / f"{name}-preflight.json"; preflight.write_text("{}")
            receipt = self.root / f"{name}.json"
            receipt_value = {
                "schema": "aideal.sedonadb_treatment_runtime.v1", "status": "verified",
                "kind": name, "source_revision": "c" * 40,
                "wheel": binding(wheel), "extension": binding(extension),
                "preflight": binding(preflight),
                "site_packages_tree_manifest": binding(tree),
                "site_packages": str(site), "site_packages_tree_sha256": tree_sha,
                "python": self.python_identity,
                "python_entrypoint_helper": binding(self.python_helper),
                "runtime_launcher": binding(self.launcher),
                "runtime_helper": binding(self.helper),
                "alias_map": binding(self.alias_map) if aliases else None,
                "alias_validation": binding(self.alias_validation) if aliases else None,
                "hint_validation": binding(self.hint_validation) if hints else None,
                "provider_calls": 0, "evaluation_trials": 0,
                "final_command_smoke": binding(self.command_smoke),
            }
            write_json(receipt, receipt_value, seal=True)
            self.receipts[name] = receipt
            files = [binding(self.runtime_file), binding(receipt), binding(wheel),
                     binding(extension), binding(preflight), binding(tree),
                     binding(self.command_smoke), *self.python_artifacts,
                     binding(self.python_helper),
                     binding(self.launcher), binding(self.helper)]
            if aliases:
                files.extend([binding(self.interface), binding(self.alias_map),
                              binding(self.alias_treatment), binding(self.alias_validation)])
            if hints:
                files.append(binding(self.hint_validation))
            command = frozen_runtime_command(receipt_value)
            runtime = {
                "status": "verified", "command": command,
                "files": files, "receipt": binding(receipt),
                "aliases_installed": aliases, "native_hints_installed": hints,
                "alias_treatment_sha256": self.alias_sha if aliases else None,
                "hint_treatment_sha256": self.hint_sha if hints else None,
            }
            if hints:
                runtime.update(native_hint_format="single-line-exception",
                               native_hint_messages=["bad input [AIDEAL fix:test] use a valid value"])
            runtimes[name] = runtime
        smoke = json.loads(self.command_smoke.read_text()); smoke.pop("sha256")
        for row in smoke["runtimes"]:
            row["command"] = runtimes[row["runtime"]]["command"].replace(
                '"{test_file}"', shlex.quote(str(self.program.resolve())))
        write_json(self.command_smoke, smoke, seal=True)
        for name, runtime in runtimes.items():
            receipt_path = self.receipts[name]
            receipt = json.loads(receipt_path.read_text()); receipt.pop("sha256")
            receipt["final_command_smoke"] = binding(self.command_smoke)
            write_json(receipt_path, receipt, seal=True)
            runtime["files"] = [
                binding(self.command_smoke)
                if ref["path"] == str(self.command_smoke.resolve())
                else binding(receipt_path)
                if ref["path"] == str(receipt_path.resolve()) else ref
                for ref in runtime["files"]
            ]
            runtime["receipt"] = binding(receipt_path)
        self.manifest = self.root / "runtimes.json"
        self.manifest.write_text(json.dumps({
            "schema": "aideal.sedonadb_validated_runtimes.v1",
            "status": "validated", "source_revision": "c" * 40,
            "available_factors": ["alias", "hint"],
            "selected_manifest_sha256": digest(self.selected),
            "alias_interfaces": binding(self.interface),
            "alias_map": binding(self.alias_map),
            "alias_treatment": binding(self.alias_treatment),
            "hint_validation": binding(self.hint_validation),
            "alias_treatment_sha256": self.alias_sha,
            "hint_treatment_sha256": self.hint_sha,
            "runtimes": runtimes,
        }))
        replay_patch = patch(
            "scripts.sedonadb.freeze_treatment_conditions.verify_alias_validation",
            side_effect=lambda path, build, candidate: json.loads(Path(path).read_text()),
        )
        self.alias_replay = replay_patch.start()
        self.addCleanup(replay_patch.stop)

    def test_six_specs_keep_documents_and_treatments_orthogonal(self):
        ids = selected_ids(self.selected)
        runtimes = validated_runtimes(self.manifest, ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}],
                  "reference_bindings": [{"path": "prior-result", "sha256": "a" * 64}],
                  "base_spec_derivation": {"prior_results_exposed_to_audience": False}}
        original = dict(common)
        generated = {**common, "generated_readme": {"path": "D1", "sha256": "d" * 64},
                     "document_bindings": [{"path": "original"}, {"path": "D1"}]}
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.alias_treatment),
                binding(self.repair_context), binding(self.derivation)]
        specs = build_specs(original, generated, ids, refs[0], runtimes, refs[1],
                            self.root / "outputs", refs[2], refs[3], refs[4], refs[5])
        self.assertEqual(set(CONDITIONS), set(specs))
        self.assertNotIn("alias_interfaces", specs["error_hints"])
        self.assertNotIn("alias_interfaces", specs["readme_error_hints"])
        self.assertIn("alias_interfaces", specs["aliases"])
        self.assertIn("alias_interfaces", specs["combined"])
        self.assertIsNone(specs["alias_error_hints"]["generated_readme"])
        self.assertEqual({"path": "D1", "sha256": "d" * 64},
                         specs["combined"]["generated_readme"])
        self.assertTrue(all("reference_bindings" not in spec
                            and "base_spec_derivation" not in spec
                            for spec in specs.values()))
        self.assertTrue(specs["aliases"]["runtime"]["aliases_installed"])
        self.assertFalse(specs["aliases"]["runtime"]["native_hints_installed"])
        self.assertFalse(specs["error_hints"]["runtime"]["aliases_installed"])
        self.assertTrue(specs["error_hints"]["runtime"]["native_hints_installed"])
        self.assertTrue(specs["combined"]["runtime"]["aliases_installed"])
        self.assertTrue(specs["combined"]["runtime"]["native_hints_installed"])
        self.assertTrue(all(refs[4] in spec["runtime"]["files"]
                            for spec in specs.values()))
        self.assertTrue(all(refs[5] in spec["runtime"]["files"]
                            for spec in specs.values()))
        self.repair_context.write_text("# changed after freeze\n")
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            verify_spec_runtime_files(specs["combined"])

    def test_fresh_specs_reject_predecessor_or_import_fields(self):
        ids = selected_ids(self.selected)
        runtimes = validated_runtimes(self.manifest, ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}],
                  "reference_bindings": [{"path": "prior", "sha256": "a" * 64}],
                  "base_spec_derivation": {"execution_fields_changed": False}}
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.alias_treatment),
                binding(self.repair_context), binding(self.derivation)]
        for forbidden in ("predecessor_output", "imported_rounds"):
            original = {**common, forbidden: "prior" if forbidden.startswith("pre") else 1}
            generated = {**original,
                         "generated_readme": {"path": "D1", "sha256": "d" * 64},
                         "document_bindings": [{"path": "original"}, {"path": "D1"}]}
            with self.subTest(field=forbidden), self.assertRaisesRegex(
                    ValueError, "prior-outcome"):
                build_specs(original, generated, ids, refs[0], runtimes, refs[1],
                            self.root / "outputs", refs[2], refs[3], refs[4], refs[5])

    def test_freeze_rejects_a_repair_budget_other_than_r0_r1_r2(self):
        ids = selected_ids(self.selected)
        runtimes = validated_runtimes(self.manifest, ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}]}
        generated = {**common,
                     "generated_readme": {"path": "D1", "sha256": "d" * 64},
                     "document_bindings": [{"path": "original"}, {"path": "D1"}]}
        self.repair_context.write_text(
            "POLICY = {'version': 'matched-native-repair-3', 'max_repairs': 3}\n")
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.alias_treatment),
                binding(self.repair_context), binding(self.derivation)]
        with self.assertRaisesRegex(ValueError, "exactly R0, R1, and R2"):
            build_specs(common, generated, ids, refs[0], runtimes, refs[1],
                        self.root / "outputs", refs[2], refs[3], refs[4], refs[5])

    def test_changed_binding_and_mixed_treatment_identity_fail_closed(self):
        self.runtime_file.write_text("changed\n")
        with self.assertRaisesRegex(ValueError, "missing or changed"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))
        self.runtime_file.write_text("# runtime\n")
        value = json.loads(self.manifest.read_text())
        value["runtimes"]["combined"]["hint_treatment_sha256"] = "d" * 64
        self.manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "runtime contract"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

    def test_two_names_for_one_target_reach_only_alias_conditions(self):
        # Reproduce a legacy receipt with both native aliases installed but
        # only the last name in its audience text.
        manifest = json.loads(self.manifest.read_text())
        old_text = self.interface.read_bytes()
        candidate = json.loads(self.alias_treatment.read_text())
        candidate["aliases"].insert(0, {
            "name": "ST_First", "target_function": self.ids[0], "rationale": "First name."})
        write_json(self.alias_treatment, candidate)
        manifest["alias_treatment"] = binding(self.alias_treatment)
        alias_map = {"schema_version": 1, "aliases_by_target": {
            "ST_Test_000": ["ST_ClearTest", "ST_First"]}}
        write_json(self.alias_map, alias_map)
        manifest["alias_map"] = binding(self.alias_map)
        original = {"schema": 1, "library": "sedonadb", "trials": 1, "api_ids": self.ids,
                    "generated_readme": None}
        generated = {**original, "generated_readme": {"path": "D1"}}
        specs = build_specs(original, generated, self.ids, binding(self.selected),
                            manifest, binding(self.manifest), self.root / "outputs",
                            binding(self.runtime_file), binding(self.runtime_file),
                            binding(self.repair_context), binding(self.derivation))
        audience = binding(self.root / "audience_alias_interfaces.json")
        self.assertEqual(old_text, self.interface.read_bytes())
        lines = json.loads(Path(audience["path"]).read_text())[self.ids[0]].splitlines()
        self.assertEqual([
            "Installed SQL alias: ST_First(...) delegates to ST_Test_000(...). First name.",
            "Installed SQL alias: ST_ClearTest(...) delegates to ST_Test_000(...). A clearer name."
        ], lines)
        for name, spec in specs.items():
            enabled = name in {"aliases", "readme_alias", "alias_error_hints", "combined"}
            self.assertEqual(audience if enabled else None, spec.get("alias_interfaces"))
            self.assertEqual(enabled, audience in spec["runtime"]["files"])
        alias_map["aliases_by_target"]["ST_Test_000"].pop()
        write_json(self.alias_map, alias_map)
        manifest["alias_map"] = binding(self.alias_map)
        with self.assertRaisesRegex(ValueError, "installed SQL map"):
            freeze_alias_interfaces(manifest, self.root / "invalid.json")

    def test_alias_interfaces_must_target_selected_bank(self):
        self.interface.write_text(json.dumps({"sql:ST_Outside": "Installed alias: outside"}))
        value = json.loads(self.manifest.read_text())
        value["alias_interfaces"] = binding(self.interface)
        for name in ("alias", "combined"):
            value["runtimes"][name]["files"] = [
                binding(self.interface) if row["path"] == str(self.interface.resolve()) else row
                for row in value["runtimes"][name]["files"]
            ]
        self.manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "outside the selected bank"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

    def test_hash_checking_launcher_binds_alias_map_without_environment(self):
        value = json.loads(self.manifest.read_text())
        self.assertIn("--alias-map", value["runtimes"]["alias"]["command"])
        self.assertIn(digest(self.alias_map), value["runtimes"]["alias"]["command"])
        validated = validated_runtimes(self.manifest, self.ids, digest(self.selected))
        self.assertEqual("validated", validated["status"])
        self.assertGreater(self.alias_replay.call_count, 0)

    def test_alias_replay_failure_blocks_freeze(self):
        self.alias_replay.side_effect = ValueError("alias plan changed")
        with self.assertRaisesRegex(ValueError, "alias plan changed"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

    def test_runtime_tree_is_replayed_at_freeze(self):
        (self.root / "site-alias/sedonadb.py").write_text("# changed after admission\n")
        with self.assertRaisesRegex(ValueError, "tree file is missing or changed"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

    def test_runtime_command_must_equal_its_bound_interpreter_and_inputs(self):
        value = json.loads(self.manifest.read_text())
        original_command = value["runtimes"]["alias"]["command"]
        value["runtimes"]["alias"]["command"] += " --unexpected"
        self.manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "exact bound inputs"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

        # A different executable cannot be smuggled into the command while the
        # runtime receipt still binds the reviewed interpreter.
        value = json.loads(self.manifest.read_text())
        value["runtimes"]["alias"]["command"] = original_command.replace(
            self.python_identity["path"], "/tmp/other-python", 1)
        self.manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "exact bound inputs"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

    def test_final_command_smoke_must_replay_the_exact_runtime_command(self):
        smoke = json.loads(self.command_smoke.read_text()); smoke.pop("sha256")
        smoke["runtimes"][0]["command"] += " --not-the-frozen-command"
        write_json(self.command_smoke, smoke, seal=True)
        value = json.loads(self.manifest.read_text())
        for name, runtime in value["runtimes"].items():
            receipt_path = self.receipts[name]
            receipt = json.loads(receipt_path.read_text()); receipt.pop("sha256")
            receipt["final_command_smoke"] = binding(self.command_smoke)
            write_json(receipt_path, receipt, seal=True)
            runtime["files"] = [
                binding(self.command_smoke)
                if ref["path"] == str(self.command_smoke.resolve())
                else binding(receipt_path)
                if ref["path"] == str(receipt_path.resolve()) else ref
                for ref in runtime["files"]
            ]
            runtime["receipt"] = binding(receipt_path)
        self.manifest.write_text(json.dumps(value))
        with self.assertRaisesRegex(ValueError, "did not pass its smoke test"):
            validated_runtimes(self.manifest, self.ids, digest(self.selected))

    def test_original_and_d1_must_share_execution_settings(self):
        runtimes = validated_runtimes(self.manifest, self.ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": self.ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}],
                  "model": "gemini-3.1-flash-lite", "max_round": 2}
        generated = {**common, "generated_readme": {"path": "D1"},
                     "document_bindings": [{"path": "D1"}],
                     "max_round": 1}
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.alias_treatment),
                binding(self.repair_context), binding(self.derivation)]
        with self.assertRaisesRegex(ValueError, "execution settings differ: max_round"):
            build_specs(common, generated, self.ids, refs[0], runtimes, refs[1],
                        self.root / "outputs", refs[2], refs[3], refs[4], refs[5])

    def test_alias_only_admission_freezes_only_alias_conditions(self):
        native = json.loads(self.alias_native.read_text()); native.pop("sha256")
        native["executions"].pop("combined")
        native["checks"] = native["checks"][:1]
        write_json(self.alias_native, native, seal=True)
        admission = json.loads(self.alias_validation.read_text()); admission.pop("sha256")
        admission["validation"] = binding(self.alias_native)
        admission["checks"] = 1
        write_json(self.alias_validation, admission, seal=True)
        smoke = json.loads(self.command_smoke.read_text())
        smoke.pop("sha256")
        smoke["runtimes"] = [row for row in smoke["runtimes"]
                             if row["runtime"] == "alias"]
        write_json(self.command_smoke, smoke, seal=True)
        receipt_path = self.receipts["alias"]
        receipt = json.loads(receipt_path.read_text()); receipt.pop("sha256")
        receipt["final_command_smoke"] = binding(self.command_smoke)
        receipt["alias_validation"] = binding(self.alias_validation)
        write_json(receipt_path, receipt, seal=True)
        value = json.loads(self.manifest.read_text())
        runtime = value["runtimes"]["alias"]
        runtime["files"] = [
            binding(self.command_smoke) if row["path"] == str(self.command_smoke.resolve())
            else binding(self.alias_validation) if row["path"] == str(self.alias_validation.resolve())
            else binding(receipt_path) if row["path"] == str(receipt_path.resolve())
            else row for row in runtime["files"]
        ]
        runtime["receipt"] = binding(receipt_path)
        value.update(available_factors=["alias"], hint_validation=None,
                     hint_treatment_sha256=None, runtimes={"alias": runtime})
        self.manifest.write_text(json.dumps(value))
        runtimes = validated_runtimes(self.manifest, self.ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": self.ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}]}
        generated = {**common, "generated_readme": {"path": "D1"},
                     "document_bindings": [{"path": "D1"}]}
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.alias_treatment),
                binding(self.repair_context), binding(self.derivation)]
        specs = build_specs(common, generated, self.ids, refs[0], runtimes, refs[1],
                            self.root / "outputs", refs[2], refs[3], refs[4], refs[5])
        self.assertEqual({"aliases", "readme_alias"}, set(specs))

    def test_hint_only_admission_freezes_only_hint_conditions(self):
        admission = json.loads(self.hint_validation.read_text()); admission.pop("sha256")
        admission["combined_validation"] = None
        admission["checks"] = 1
        write_json(self.hint_validation, admission, seal=True)
        smoke = json.loads(self.command_smoke.read_text()); smoke.pop("sha256")
        smoke["runtimes"] = [row for row in smoke["runtimes"]
                             if row["runtime"] == "hint"]
        write_json(self.command_smoke, smoke, seal=True)
        receipt_path = self.receipts["hint"]
        receipt = json.loads(receipt_path.read_text()); receipt.pop("sha256")
        receipt["final_command_smoke"] = binding(self.command_smoke)
        receipt["hint_validation"] = binding(self.hint_validation)
        write_json(receipt_path, receipt, seal=True)
        value = json.loads(self.manifest.read_text())
        runtime = value["runtimes"]["hint"]
        runtime["files"] = [
            binding(self.command_smoke) if row["path"] == str(self.command_smoke.resolve())
            else binding(self.hint_validation) if row["path"] == str(self.hint_validation.resolve())
            else binding(receipt_path) if row["path"] == str(receipt_path.resolve())
            else row for row in runtime["files"]
        ]
        runtime["receipt"] = binding(receipt_path)
        value.update(available_factors=["hint"], alias_interfaces=None, alias_map=None,
                     alias_treatment=None, alias_treatment_sha256=None,
                     hint_validation=binding(self.hint_validation),
                     runtimes={"hint": runtime})
        self.manifest.write_text(json.dumps(value))
        runtimes = validated_runtimes(self.manifest, self.ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": self.ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}]}
        generated = {**common, "generated_readme": {"path": "D1"},
                     "document_bindings": [{"path": "D1"}]}
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.hint_proposal),
                binding(self.repair_context), binding(self.derivation)]
        specs = build_specs(common, generated, self.ids, refs[0], runtimes, refs[1],
                            self.root / "outputs", refs[2], refs[3], refs[4], refs[5])
        self.assertEqual({"error_hints", "readme_error_hints"}, set(specs))

    def test_thin_runner_adds_only_the_two_hint_only_conditions(self):
        source = Path(__file__).resolve().parents[1] / "scripts/sedonadb/matched_treatment_repairs.py"
        wrapper = self.root / "matched_treatment_repairs.py"
        shutil.copy2(source, wrapper)
        (self.root / "matched_alias_repairs_v3.py").write_text(
            "CONDITIONS = {\n"
            " 'aliases': ('original', True, False),\n"
            " 'readme_alias': ('aideal', True, False),\n"
            " 'alias_error_hints': ('original', True, True),\n"
            " 'combined': ('aideal', True, True),\n"
            "}\n"
            "def configured(spec, engine): return engine\n"
            "def main(): return 0\n")
        spec = importlib.util.spec_from_file_location("sedona_wrapper_test", wrapper)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        shared = module._load_shared_runner()
        self.assertEqual(("original", False, True), shared.CONDITIONS["error_hints"])
        self.assertEqual(("aideal", False, True), shared.CONDITIONS["readme_error_hints"])
        self.assertEqual(6, len(shared.CONDITIONS))
        from types import SimpleNamespace
        original = {"execute": {"exec_hints": "Use SQL. " + module.R0_ONLY}}
        cfg = SimpleNamespace(comprehension=deepcopy(original), raw={"comprehension": deepcopy(original)})
        shared.configured({}, cfg)
        self.assertEqual("Use SQL. " + module.REPAIR_INSTRUCTIONS, cfg.comprehension["execute"]["exec_hints"])
        self.assertEqual(cfg.comprehension, cfg.raw["comprehension"])
        self.assertIs(cfg, shared.configured({}, cfg))
        for unexpected in ("Use SQL.", module.R0_ONLY + module.R0_ONLY,
                           module.R0_ONLY + module.REPAIR_INSTRUCTIONS):
            cfg.comprehension["execute"]["exec_hints"] = unexpected
            with self.assertRaisesRegex(ValueError, "measured repair baseline"):
                shared.configured({}, cfg)



if __name__ == "__main__":
    unittest.main()
