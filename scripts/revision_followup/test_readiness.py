"""Check launch gates without a provider, an installed study or real customer data."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import controls
import isolated
import native


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        switch = patch.object(controls, "ROOT", self.root)
        switch.start()
        self.addCleanup(switch.stop)
        self.bank = "mir_eval"
        self.target, _, self.answer = controls.PROBES[self.bank]
        self.folder = self.root / self.bank
        self.folder.mkdir()

    def test_unbound_formats_block_before_a_control_or_model_can_run(self):
        self.assertEqual(len(controls.MISSING_FORMATS), 6)
        for api in controls.MISSING_FORMATS:
            with self.subTest(api=api), patch.object(controls, "native_attempt") as run:
                with self.assertRaisesRegex(RuntimeError, "Missing worker input format"):
                    controls.run_controls("mdanalysis", None, [api])
                run.assert_not_called()

    def test_archive_dependencies_are_checked_before_any_execution(self):
        owner = "python:tslearn.datasets.ucr_uea.UCR_UEA_datasets."
        controls.require_offline_support("tslearn", [owner + "list_cached_datasets"])
        controls.require_offline_support("tslearn", ["python:other.load_dataset"])
        for method in ("cache_all", "load_dataset", "baseline_accuracy", "list_univariate_datasets",
                       "list_multivariate_datasets", "list_datasets"):
            with self.subTest(method=method), patch.object(controls, "native_attempt") as attempt:
                with self.assertRaisesRegex(RuntimeError, "UCR/UEA"):
                    controls.run_controls("tslearn", None, [owner + method])
                attempt.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "UCR/UEA"):
            controls.validate_controls("tslearn", [owner + "cache_all"])

    def test_distinguish_existing_profile_from_legacy_reader_and_extraction(self):
        owner = "python:MDAnalysis.analysis.legacy.x3dna."
        controls.require_offline_support("mdanalysis", [owner + "BaseX3DNA.sorted_profiles_iter"])
        for name in ("X3DNAtraj", "mean_std_from_x3dnaPickle"):
            with self.assertRaisesRegex(RuntimeError, "X3DNA"):
                controls.require_offline_support("mdanalysis", [owner + name])

    def test_rdpro_requires_file_operations_before_assertion(self):
        for wanted in (7, 17):
            snippet = controls.example("rdpro_scala", wanted)
            for tool in ("/usr/bin/chmod", "/usr/bin/rm"):
                self.assertLess(snippet.index(tool), snippet.index("assert(value"))
            self.assertIn(f"assert(value == {wanted})", snippet)

    def test_sql_registry_uses_selected_names_and_accepts_extra_functions(self):
        from types import SimpleNamespace

        registry = SimpleNamespace(list_scalar_udfs=lambda: ["st_z", "st_extra", "ambiguous"],
                                   list_aggregate_udfs=lambda: ["ST_Collect_Agg", "ambiguous"])
        worker = dict(sd=SimpleNamespace(_impl=registry))
        exec(controls.sql_probe(["sql:ST_Z", "sql:st_collect_agg"]), worker)
        for missing in ("sql:typo", "sql:ambiguous"):
            with self.assertRaisesRegex(RuntimeError, "Unresolved"):
                exec(controls.sql_probe([missing]), worker)
        with self.assertRaisesRegex(RuntimeError, "duplicate"):
            controls.sql_probe(["sql:ST_Z", "sql:st_z"])

    def test_check_all_symbols_and_missing_import(self):
        with patch.dict(controls.IMPORTS, {self.bank: ("math",)}):
            probe = controls.python_probe(self.bank, ["python:math.sqrt", "python:pathlib.Path.name"])
            exec(probe, {})
            with redirect_stdout(io.StringIO()), self.assertRaisesRegex(RuntimeError, "Unavailable"):
                exec(controls.python_probe(self.bank, ["python:math.sqrt", "python:math.unknown"]), {})
        with patch.dict(controls.IMPORTS, {self.bank: ("missing_study_package",)}):
            with self.assertRaises(ModuleNotFoundError):
                exec(controls.python_probe(self.bank, ["python:math.sqrt"]), {})

    def test_profile_controls_only_run_for_selected_operations(self):
        prefix = "python:MDAnalysis.analysis.legacy.x3dna.BaseX3DNA."
        self.assertEqual(controls.profile_probe(["python:math.sqrt"]), "")
        script = controls.profile_probe([prefix + "mean", prefix + "std"])
        compile(script, "profile_control", "exec")
        self.assertIn("for _method in ['mean', 'std']", script)
        self.assertIn('raise RuntimeError("Profile controls blocked:', script)

    def test_failed_rerun_invalidates_old_success_without_touching_frozen_controls(self):
        path = self.folder / "controls.json"
        path.write_text('{"passed": true}')
        frozen = self.root / "release.json"
        frozen.write_text("{}")
        with self.assertRaisesRegex(RuntimeError, "frozen"):
            controls.check(self.bank)
        self.assertTrue(json.loads(path.read_text())["passed"])
        frozen.unlink()
        with patch.object(controls, "setup", side_effect=ImportError("missing dependency")):
            with self.assertRaises(ImportError):
                controls.check(self.bank)
        self.assertFalse(json.loads(path.read_text())["passed"])

    def test_only_a_real_assertion_counts_as_the_negative_control(self):
        path = self.folder / "controls/1/wrong/execution/case/attempt_0001"
        path.mkdir(parents=True)
        result = dict(path=str(path.relative_to(self.root)), rc=1, passed=False)
        (path / "execution.json").write_text('{"exit_code": 1}')
        (path / "response.txt").write_text("wrong")
        (path / "stdout.txt").write_text("")
        error = path / "stderr.txt"
        for message in ("javac: invalid source", "ModuleNotFoundError", "AssertionError"):
            error.write_text(message)
            if message == "AssertionError":
                controls.require_result(self.bank, self.target, "wrong", result)
            else:
                with self.assertRaisesRegex(RuntimeError, "assertion"):
                    controls.require_result(self.bank, self.target, "wrong", result)

    @patch.object(controls, "worker_digest", return_value="initial")
    def test_block_unexpected_results_and_changed_control_logs(self, snapshot):
        ids = [self.target]

        def execute(env, bank, target, dest, invoke):
            correct = dest.name == "correct"
            path = dest / "execution/case/attempt_0001"
            path.mkdir(parents=True)
            code = 0 if correct else 1
            (path / "execution.json").write_text(json.dumps(dict(exit_code=code)))
            (path / "response.txt").write_text(invoke("", ""))
            (path / "stdout.txt").write_text(f"__CHECK__ {target} result=69.0" if correct else "")
            (path / "stderr.txt").write_text("" if correct else "AssertionError")
            return dict(path=str(path.relative_to(self.root)), passed=correct, status="test",
                        witness="result=69.0" if correct else None, rc=code)

        with patch.object(controls, "native_attempt", side_effect=execute), redirect_stdout(io.StringIO()):
            row = controls.run_controls(self.bank, None, ids)
        controls.save(self.folder / "controls.json", row)
        controls.validate_controls(self.bank, ids)
        snapshot.return_value = "changed"
        with self.assertRaisesRegex(RuntimeError, "packages or binaries"):
            controls.validate_controls(self.bank, ids)
        snapshot.return_value = "initial"
        controls.save(self.folder / "controls.json", dict(row, control_source="stale"))
        with self.assertRaisesRegex(RuntimeError, "stale"):
            controls.validate_controls(self.bank, ids)
        controls.save(self.folder / "controls.json", row)
        with self.assertRaisesRegex(RuntimeError, "stale"):
            controls.validate_controls(self.bank, ids + ["python:extra"])
        ref = row["results"]["correct"]
        path = self.root / ref["path"]
        (path / "response.txt").write_text("replaced")
        with self.assertRaisesRegex(RuntimeError, "Changed"):
            controls.validate_controls(self.bank, ids)
        (path / "stdout.txt").write_text(f"__CHECK__ {self.target} result=1")
        with self.assertRaisesRegex(RuntimeError, "witness"):
            controls.require_result(self.bank, self.target, "correct", dict(ref, witness="result=1"))

    def test_mdanalysis_package_order_and_worker_selection(self):
        dirs = {k: self.root / k for k in ("python_venv", "mdanalysis_venv", "mdanalysis_extra")}
        sites = [d / "lib/python3.12/site-packages" for d in dirs.values()]
        for d in sites:
            d.mkdir(parents=True)
        (sites[1] / "aideal_readonly_base.pth").write_text(str(sites[0]))
        manifest = sites[2] / "aideal_readonly_layers.pth"
        manifest.write_text(f"{sites[1]}\n{sites[0]}\n")
        with patch.object(isolated, "directory", side_effect=dirs.__getitem__):
            def run(command, bank="mdanalysis"):
                return isolated._python_mounts(bank, command, [], lambda path: None)
            base = str(dirs["python_venv"] / "bin/python")
            for bank in ("mdanalysis", "tslearn", "mir_eval"):
                self.assertEqual(run(base, bank), str(dirs["mdanalysis_extra"] / "bin/python"))
            with self.assertRaisesRegex(RuntimeError, "interpreter"):
                run("python")
            manifest.write_text(f"{sites[0]}\n{sites[1]}\n")
            with self.assertRaisesRegex(RuntimeError, "layer order"):
                run(base)

    def test_failure_placeholders_are_not_checked_values(self):
        for value in ("dependency_missing", "DependencyMissing", "missing_fixture", "dependency_error=True",
                      "insufficient_fixtures", "insufficient_data_to_verify", "insufficient_contract_or_unsupported_version",
                      "FAILED_WITH_EXCEPTION_KeyError", "failed: UnboundLocalError", "(0, 'Binary not found')"):
            with self.subTest(value=value):
                self.assertIsNotNone(native.SKIP.search(value))
        for value in ("expected ValueError", "dependency_missing=False", "failed=0", "skipped=0", "0"):
            self.assertIsNone(native.SKIP.search(value))
