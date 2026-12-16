import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from workflow.ablation import bind, digest
from scripts.sedonadb.build_treatment_runtimes import sha, tree_digest
from scripts.sedonadb.run_treatment_admission import run as run_admission_step
from scripts.sedonadb.python_entrypoint import describe_python_entrypoint


ROOT = Path(__file__).resolve().parents[1]


class SedonaTreatmentRuntimeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_hash_checking_launcher_selects_alias_map(self):
        site = self.root / "site"; site.mkdir()
        (site / "identity.txt").write_text("runtime\n")
        helper = self.root / "helper.py"
        helper.write_text(
            "import os\n"
            "assert os.environ['AIDEAL_SQL_ALIAS_MAP_SHA256']\n"
            "print('LAUNCH_OK')\n")
        test = self.root / "test.py"; test.write_text("# test\n")
        aliases = self.root / "aliases.json"; aliases.write_text("{}\n")
        launcher = ROOT / "scripts/sedonadb/treatment_runtime_launcher.py"
        result = subprocess.run([
            sys.executable, launcher, "--site", site,
            "--site-sha256", tree_digest(site), "--helper", helper,
            "--alias-map", aliases, "--alias-map-sha256", sha(aliases), test,
        ], text=True, capture_output=True)
        self.assertEqual(0, result.returncode, result.stderr)
        self.assertIn("LAUNCH_OK", result.stdout)

    def test_paired_control_adapter_binds_candidate_runtime(self):
        repository = self.root / "source"; repository.mkdir()
        source = repository / "lib.rs"; source.write_text("baseline\n")
        subprocess.run(["git", "init", repository], check=True, capture_output=True)
        subprocess.run(["git", "-C", repository, "add", "."], check=True)
        subprocess.run([
            "git", "-C", repository, "-c", "user.name=AIDEAL Test",
            "-c", "user.email=test@example.invalid", "commit", "-m", "base",
        ], check=True, capture_output=True)
        revision = subprocess.check_output(
            ["git", "-C", repository, "rev-parse", "HEAD"], text=True).strip()
        candidate = self.root / "candidate.rs"; candidate.write_text("candidate\n")
        baseline_site = self.root / "baseline-site"; baseline_site.mkdir()
        candidate_site = self.root / "candidate-site"; candidate_site.mkdir()
        (baseline_site / "runtime.txt").write_text("baseline\n")
        (candidate_site / "runtime.txt").write_text("candidate\n")
        helper = self.root / "sedona_runtime.py"; helper.write_text("# helper\n")
        scaffold = self.root / "scaffold.py"
        scaffold.write_text(
            "# AIDEAL_CONTROL_CODE\n"
            "print('__AIDEAL_REACHED__')\n")
        allowed = {"lib.rs": bind(candidate)}
        context = self.root / "context.json"
        context.write_text(json.dumps({
            "schema_version": 1, "language": "sedonadb-wheel",
            "python": describe_python_entrypoint(Path(sys.executable)),
            "source_revision": revision,
            "runtimes": {
                "baseline": {"site_packages": str(baseline_site),
                             "tree_sha256": tree_digest(baseline_site)},
                "candidate": {"site_packages": str(candidate_site),
                              "tree_sha256": tree_digest(candidate_site)},
            },
            "runtime_helper": bind(helper), "scaffold": bind(scaffold),
            "scaffold_marker": "# AIDEAL_CONTROL_CODE", "timeout_s": 30,
            "allowed_candidate_sources": allowed,
            "artifacts": [bind(source), bind(candidate)],
        }))
        request = {
            "protocol": "native_hint_development_v1", "case_id": "case-1",
            "role": "corrected", "variant": "candidate", "code": "value = 1",
            "source_root": str(repository), "source_overrides": allowed,
            "source_bindings": [bind(source)],
            "checker_context_path": str(context),
        }
        work = self.root / "work"; work.mkdir()
        adapter = ROOT / "scripts/sedonadb/treatment_control_adapter.py"
        result = subprocess.run([sys.executable, adapter], input=json.dumps(request),
                                text=True, capture_output=True, cwd=work)
        self.assertEqual(0, result.returncode, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(digest(request), payload["request_sha256"])
        self.assertTrue(payload["execution_pass"])
        self.assertEqual(str(candidate_site), payload["runtime_site_packages"])

    def test_native_diagnostic_survives_visible_assertion_only(self):
        helper = self.root / "sedona_runtime.py"
        helper.write_text("from unittest.mock import Mock\ndef initialize_sedona(): return Mock()\n")
        scaffold = (ROOT / "scripts/sedonadb/treatment_control_scaffold.py").read_text()
        for ending, expected in (("", "sedonadb._lib.SedonaError"),
                                 (" from None", "builtins.AssertionError")):
            code = ("Native = type('SedonaError', (Exception,), {'__module__': 'sedonadb._lib'})\n"
                    "try:\n    raise Native('native reason')\n"
                    "except Native as cause:\n    raise AssertionError(str(cause))" + ending)
            program = self.root / "control.py"
            program.write_text(scaffold.replace("        # AIDEAL_CONTROL_CODE",
                                      "\n".join("        " + line for line in code.splitlines())))
            run = subprocess.run([sys.executable, program], cwd=self.root,
                                 capture_output=True, text=True)
            self.assertNotEqual(0, run.returncode)
            line = next(x for x in run.stdout.splitlines() if x.startswith("__AIDEAL_ERROR__"))
            record = json.loads(line.removeprefix("__AIDEAL_ERROR__"))
            self.assertEqual(expected, record["type"])
            self.assertEqual("builtins.AssertionError", record["terminal"]["type"])

    def test_admission_child_scripts_receive_repository_import_path(self):
        child = self.root / "child.py"
        child.write_text(
            "from workflow.ablation import digest\n"
            "print(digest({'ready': True}))\n")
        receipt = self.root / "child-process.json"
        result = run_admission_step([sys.executable, child], receipt, timeout=30)
        self.assertEqual(0, result["returncode"])
        self.assertTrue(result["stdout"].strip())
        self.assertTrue(receipt.is_file())


if __name__ == "__main__":
    unittest.main()
