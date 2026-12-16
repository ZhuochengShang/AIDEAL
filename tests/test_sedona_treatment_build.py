import inspect
import json
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import venv

from workflow.ablation import bind as full_bind, save, seal_record
from scripts.sedonadb import build_treatment_runtimes as runtime_builder
from scripts.sedonadb.build_treatment_runtimes import (
    _expected_variant_bytes,
    enabled_variants,
    merge_candidate_text,
    runtime_command,
    stage_worktree,
    verify_clean_baseline,
    bind as runtime_bind,
)
from scripts.sedonadb.validate_alias_runtimes import verify_alias_static_evidence
from scripts.sedonadb.validate_alias_runtimes import calculate_checks
from scripts.sedonadb.python_entrypoint import (
    describe_python_entrypoint,
    python_entrypoint_path,
    resolved_python_path,
    verify_python_entrypoint,
)


class SedonaTreatmentBuildTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_disjoint_alias_and_hint_source_edits_merge(self):
        baseline = "fn target() {\n    call();\n    plan_err!(\"bad\")\n}\n"
        alias = baseline.replace("call();", "call().with_aliases(vec![\"clear\"]);")
        hint = baseline.replace('"bad"', '"bad [AIDEAL fix:req] use raster"')
        merged = merge_candidate_text(baseline, alias, hint)
        self.assertIn('with_aliases(vec!["clear"])', merged)
        self.assertIn('[AIDEAL fix:req]', merged)

    def test_empty_factor_does_not_block_unrelated_runtime(self):
        self.assertEqual(("baseline", "alias"), enabled_variants(True, False))
        self.assertEqual(("baseline", "hint"), enabled_variants(False, True))
        self.assertEqual(
            ("baseline", "alias", "hint", "combined"),
            enabled_variants(True, True),
        )
        self.assertEqual(("baseline",), enabled_variants(False, False))

    def test_alias_controls_accept_alias_only_runtime(self):
        key = {"target_function": "sql:RS_Test", "alias": "rs_clear_test"}
        canonical_output = {"ok": True, "rows": [{"value": 1}]}
        canonical_error = {"ok": False, "error_message": "bad input"}
        unrelated = {"ok": True, "rows": [{"area": 0.0}]}
        baseline = {
            "schema": "aideal.sedonadb_alias_control_payload.v1",
            "mode": "baseline",
            "cases": [{**key, "alias_absent": True,
                       "canonical_output": canonical_output,
                       "canonical_error": canonical_error,
                       "unrelated": unrelated}],
        }
        treatment = {
            "schema": "aideal.sedonadb_alias_control_payload.v1",
            "mode": "treatment",
            "cases": [{**key, "source_forwarding": True,
                       "output_equal": True, "error_equal": True, "smoke": True,
                       "canonical_output": canonical_output,
                       "canonical_error": canonical_error,
                       "unrelated": unrelated}],
        }
        candidate = {
            "aliases": [{"target_function": "sql:RS_Test",
                         "name": "rs_clear_test"}],
            "proofs": [{"target_function": "sql:RS_Test",
                        "aliases": ["rs_clear_test"]}],
        }
        checks = calculate_checks(candidate, baseline, {"alias": treatment})
        self.assertEqual(1, len(checks))
        self.assertTrue(checks[0]["valid"])

    def test_overlapping_source_edits_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "overlap"):
            merge_candidate_text("abcdef", "abXXef", "abYYef")

    def test_exact_variant_bytes_and_git_worktree(self):
        repository = self.root / "repo"
        source = repository / "rust/pkg/src/lib.rs"
        source.parent.mkdir(parents=True)
        source.write_text('pub fn udf() { call() }\nconst ERROR: &str = "bad";\n')
        subprocess.run(["git", "init", repository], check=True, capture_output=True)
        subprocess.run(["git", "-C", repository, "add", "."], check=True)
        subprocess.run([
            "git", "-C", repository, "-c", "user.name=AIDEAL Test",
            "-c", "user.email=test@example.invalid", "commit", "-m", "base",
        ], check=True, capture_output=True)
        revision = subprocess.check_output(
            ["git", "-C", repository, "rev-parse", "HEAD"], text=True).strip()
        alias = self.root / "alias.rs"
        alias.write_text(source.read_text().replace("call()", 'call().with_aliases(vec!["clear"])'))
        hint = self.root / "hint.rs"
        hint.write_text(source.read_text().replace('"bad"', '"bad [AIDEAL fix:req] fix"'))
        rows_a = {"rust/pkg/src/lib.rs": {"path": "rust/pkg/src/lib.rs",
                  "baseline": full_bind(source), "candidate": full_bind(alias)}}
        rows_h = {"rust/pkg/src/lib.rs": {"path": "rust/pkg/src/lib.rs",
                  "baseline": full_bind(source), "candidate": full_bind(hint)}}
        expected = _expected_variant_bytes(repository, rows_a, rows_h, "combined")
        verify_clean_baseline(repository, revision)
        staged = stage_worktree(repository, self.root / "combined", revision, expected)
        built = (self.root / "combined/rust/pkg/src/lib.rs").read_text()
        self.assertIn('with_aliases(vec!["clear"])', built)
        self.assertIn("[AIDEAL fix:req]", built)
        self.assertEqual({"rust/pkg/src/lib.rs"}, set(staged["modified_files"]))

    def test_runtime_command_binds_alias_map_hash(self):
        alias_map = self.root / "aliases.json"
        alias_map.write_text(json.dumps({"schema_version": 1, "aliases_by_target": {
            "RS_Test": ["rs_clear_test"]}}))
        helper = self.root / "run.py"; helper.write_text("# helper\n")
        launcher = self.root / "launcher.py"; launcher.write_text("# launcher\n")
        command = runtime_command(Path(sys.executable), launcher, helper,
                                  self.root / "site packages", "a" * 64, alias_map)
        self.assertIn("--alias-map", command)
        self.assertIn("--alias-map-sha256", command)
        self.assertIn("--site-sha256", command)
        self.assertIn('"{test_file}"', command)

    def test_native_build_binds_the_measured_python_interpreter(self):
        source = inspect.getsource(runtime_builder.build_runtime)
        self.assertIn(
            'env["PYO3_PYTHON"] = str(resolved_python_path(python))', source)
        self.assertIn('[python_path, "-m", "pip"', source)
        self.assertIn('[python_path, preflight', source)

    def test_each_treatment_has_its_own_compiled_artifacts(self):
        class ReachedBuild(Exception):
            pass

        for variant in ("baseline", "alias", "hint", "combined"):
            def inspect_build(argv, **kwargs):
                target = self.root / "cargo" / variant
                self.assertEqual(kwargs["env"]["CARGO_TARGET_DIR"], str(target))
                self.assertEqual(kwargs["env"]["CARGO_BUILD_BUILD_DIR"], str(target / "intermediates"))
                raise ReachedBuild

            with self.subTest(variant=variant), patch.object(runtime_builder, "run", side_effect=inspect_build):
                with self.assertRaises(ReachedBuild):
                    runtime_builder.build_runtime(
                        self.root, variant, self.root, self.root / "maturin",
                        describe_python_entrypoint(Path(sys.executable)), self.root / "preflight.py",
                        self.root / "registry", self.root / "cargo")

    def test_wheel_build_requests_s2_and_rejects_missing_feature(self):
        helper = self.root / "preflight.py"
        helper.touch()
        def probe(argv, **kwargs):
            if argv[1] == "build":
                self.assertEqual(argv[argv.index("--features") + 1], "s2geography")
                (argv[argv.index("--out") + 1] / "test.whl").touch()
            elif argv[1] == helper:
                argv[argv.index("--output") + 1].write_text('{"features": []}')
            return {}
        with patch.object(runtime_builder, "run", side_effect=probe):
            with self.assertRaisesRegex(ValueError, "features differ"):
                runtime_builder.build_runtime(
                    self.root, "baseline", self.root, self.root / "maturin",
                    describe_python_entrypoint(Path(sys.executable)),
                    helper, self.root / "registry", self.root / "cache")

    def test_symlinked_venv_entrypoint_preserves_prefix_and_fails_closed(self):
        base = self.root / "base-env"
        venv.EnvBuilder(with_pip=False, symlinks=True).create(base)
        measured = self.root / "measured-env"
        (measured / "bin").mkdir(parents=True)
        config_bytes = (base / "pyvenv.cfg").read_bytes()
        (measured / "pyvenv.cfg").write_bytes(config_bytes)
        entrypoint = measured / "bin/python"
        entrypoint.symlink_to(base / "bin/python")

        identity = describe_python_entrypoint(entrypoint)
        self.assertEqual(str(entrypoint.absolute()), identity["path"])
        self.assertGreaterEqual(len(identity["symlink_chain"]), 1)
        self.assertEqual(str(measured / "pyvenv.cfg"),
                         identity["pyvenv_cfg"]["path"])
        verify_python_entrypoint(identity)

        raw_prefix = subprocess.check_output([
            python_entrypoint_path(identity), "-c", "import sys; print(sys.prefix)"
        ], text=True).strip()
        resolved_prefix = subprocess.check_output([
            resolved_python_path(identity), "-c", "import sys; print(sys.prefix)"
        ], text=True).strip()
        self.assertEqual(measured.resolve(), Path(raw_prefix).resolve())
        self.assertNotEqual(Path(raw_prefix).resolve(), Path(resolved_prefix).resolve())
        command = runtime_command(
            python_entrypoint_path(identity), self.root / "launcher.py",
            self.root / "helper.py", self.root / "site", "a" * 64)
        self.assertTrue(command.startswith(shlex.quote(identity["path"]) + " "))
        self.assertFalse(command.startswith(
            shlex.quote(identity["resolved"]["path"]) + " "))

        (measured / "pyvenv.cfg").write_text("changed = true\n")
        with self.assertRaisesRegex(ValueError, "changed"):
            verify_python_entrypoint(identity)
        (measured / "pyvenv.cfg").write_bytes(config_bytes)
        resolved_target = Path(identity["resolved"]["path"])
        entrypoint.unlink()
        entrypoint.symlink_to(resolved_target)
        with self.assertRaisesRegex(ValueError, "changed"):
            verify_python_entrypoint(identity)

    def test_alias_replay_binds_plan_worker_and_development_evidence(self):
        artifact = self.root / "artifact.txt"; artifact.write_text("evidence\n")
        candidate = self.root / "candidate.json"
        save(candidate, seal_record({
            "schema": "aideal.registered-sql-alias-candidate/v1",
            "status": "unvalidated", "aliases": [], "proofs": [],
            "sources": [], "artifacts": [full_bind(artifact)],
        }))
        ledger = self.root / "ledger.json"; ledger.write_text("{}\n")
        selected = self.root / "selected.json"; selected.write_text("[]\n")
        result = self.root / "result.json"; result.write_text("{}\n")
        plan = self.root / "plan.json"
        save(plan, seal_record({
            "schema": "aideal.sedonadb_alias_control_plan.v1",
            "split": "development", "held_out_evidence_included": False,
            "evidence_relation": "adaptive_same_api_bank_prior_r0",
            "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
            "candidate": full_bind(candidate), "ledger": full_bind(ledger),
            "selected_manifest": full_bind(selected),
            "development_results": [full_bind(result)],
            "cases": [{"target_function": "sql:ST_Test", "alias": "ST_Clear"}],
            "evidence": {"ST_Clear": {"program": full_bind(artifact)}},
        }))
        worker = self.root / "worker.py"; worker.write_text("# worker\n")
        validation = {"plan": runtime_bind(plan), "worker": runtime_bind(worker)}
        opened_candidate, opened_plan = verify_alias_static_evidence(
            validation, candidate)
        self.assertEqual("unvalidated", opened_candidate["status"])
        self.assertEqual("development", opened_plan["split"])
        worker.write_text("# changed worker\n")
        with self.assertRaisesRegex(ValueError, "plan or worker changed"):
            verify_alias_static_evidence(validation, candidate)
        worker.write_text("# worker\n")
        plan.write_text(plan.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "plan or worker changed"):
            verify_alias_static_evidence(validation, candidate)


if __name__ == "__main__":
    unittest.main()
