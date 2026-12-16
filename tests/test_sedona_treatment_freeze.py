import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from scripts.sedonadb.freeze_treatment_conditions import (
    CONDITIONS, build_specs, selected_ids, validated_runtimes,
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def binding(path):
    path = Path(path).resolve()
    return {"path": str(path), "sha256": digest(path)}


class SedonaTreatmentFreezeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ids = [f"sql:ST_Test_{number:03d}" for number in range(217)]
        self.selected = self.root / "selected.json"
        self.selected.write_text(json.dumps(self.ids))
        self.interface = self.root / "aliases.json"
        self.interface.write_text(json.dumps({self.ids[0]: "Installed alias: ST_ClearTest(...)"}))
        self.alias_map = self.root / "alias-map.json"
        self.alias_map.write_text(json.dumps({"schema_version": 1,
            "aliases_by_target": {"ST_Test_000": ["ST_ClearTest"]}}))
        self.alias_treatment = self.root / "alias.json"; self.alias_treatment.write_text("{}")
        self.hint_validation = self.root / "hint.json"; self.hint_validation.write_text("{}")
        self.receipts = {}
        self.runtime_file = self.root / "runtime.py"; self.runtime_file.write_text("# runtime\n")
        self.alias_sha = "a" * 64; self.hint_sha = "b" * 64
        runtimes = {}
        for name, aliases, hints in (("alias", True, False), ("hint", False, True),
                                     ("combined", True, True)):
            receipt = self.root / f"{name}.json"; receipt.write_text("{}")
            self.receipts[name] = receipt
            files = [binding(self.runtime_file), binding(receipt)]
            if aliases:
                files.extend([binding(self.interface), binding(self.alias_map),
                              binding(self.alias_treatment)])
            if hints:
                files.append(binding(self.hint_validation))
            command = "python runner.py {test_file}"
            if aliases:
                command = (f"AIDEAL_SQL_ALIAS_MAP={self.alias_map.resolve()} "
                           f"AIDEAL_SQL_ALIAS_MAP_SHA256={digest(self.alias_map)} " + command)
            runtime = {
                "status": "verified", "command": command,
                "files": files, "receipt": binding(receipt),
                "aliases_installed": aliases, "native_hints_installed": hints,
                "alias_treatment_sha256": self.alias_sha,
                "hint_treatment_sha256": self.hint_sha,
            }
            if hints:
                runtime.update(native_hint_format="single-line-exception",
                               native_hint_messages=["bad input [AIDEAL fix:test] use a valid value"])
            runtimes[name] = runtime
        self.manifest = self.root / "runtimes.json"
        self.manifest.write_text(json.dumps({
            "schema": "aideal.sedonadb_validated_runtimes.v1",
            "status": "validated", "source_revision": "c" * 40,
            "selected_manifest_sha256": digest(self.selected),
            "alias_interfaces": binding(self.interface),
            "alias_map": binding(self.alias_map),
            "alias_treatment": binding(self.alias_treatment),
            "hint_validation": binding(self.hint_validation),
            "alias_treatment_sha256": self.alias_sha,
            "hint_treatment_sha256": self.hint_sha,
            "runtimes": runtimes,
        }))

    def test_six_specs_keep_documents_and_treatments_orthogonal(self):
        ids = selected_ids(self.selected)
        runtimes = validated_runtimes(self.manifest, ids, digest(self.selected))
        common = {"schema": 1, "library": "sedonadb", "trials": 1,
                  "api_ids": ids, "runtime": {}, "generated_readme": None,
                  "document_bindings": [{"path": "original"}]}
        original = dict(common)
        generated = {**common, "generated_readme": {"path": "D1", "sha256": "d" * 64},
                     "document_bindings": [{"path": "original"}, {"path": "D1"}]}
        refs = [binding(self.selected), binding(self.manifest),
                binding(self.runtime_file), binding(self.alias_treatment)]
        specs = build_specs(original, generated, ids, refs[0], runtimes, refs[1],
                            self.root / "outputs", refs[2], refs[3])
        self.assertEqual(set(CONDITIONS), set(specs))
        self.assertNotIn("alias_interfaces", specs["error_hints"])
        self.assertNotIn("alias_interfaces", specs["readme_error_hints"])
        self.assertIn("alias_interfaces", specs["aliases"])
        self.assertIn("alias_interfaces", specs["combined"])
        self.assertIsNone(specs["alias_error_hints"]["generated_readme"])
        self.assertEqual({"path": "D1", "sha256": "d" * 64},
                         specs["combined"]["generated_readme"])
        self.assertTrue(specs["aliases"]["runtime"]["aliases_installed"])
        self.assertFalse(specs["aliases"]["runtime"]["native_hints_installed"])
        self.assertFalse(specs["error_hints"]["runtime"]["aliases_installed"])
        self.assertTrue(specs["error_hints"]["runtime"]["native_hints_installed"])
        self.assertTrue(specs["combined"]["runtime"]["aliases_installed"])
        self.assertTrue(specs["combined"]["runtime"]["native_hints_installed"])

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

    def test_hash_checking_launcher_may_bind_alias_map_without_environment(self):
        value = json.loads(self.manifest.read_text())
        for name in ("alias", "combined"):
            value["runtimes"][name]["command"] = (
                f"python launcher.py --alias-map {self.alias_map.resolve()} "
                f"--alias-map-sha256 {digest(self.alias_map)} {{test_file}}")
        self.manifest.write_text(json.dumps(value))
        validated = validated_runtimes(self.manifest, self.ids, digest(self.selected))
        self.assertEqual("validated", validated["status"])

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
            "def main(): return 0\n")
        spec = importlib.util.spec_from_file_location("sedona_wrapper_test", wrapper)
        module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
        shared = module._load_shared_runner()
        self.assertEqual(("original", False, True), shared.CONDITIONS["error_hints"])
        self.assertEqual(("aideal", False, True), shared.CONDITIONS["readme_error_hints"])
        self.assertEqual(6, len(shared.CONDITIONS))


if __name__ == "__main__":
    unittest.main()
