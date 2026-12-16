import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from workflow.ablation import bind as full_bind
from scripts.sedonadb.build_treatment_runtimes import (
    _expected_variant_bytes,
    merge_candidate_text,
    runtime_command,
    stage_worktree,
    verify_clean_baseline,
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


if __name__ == "__main__":
    unittest.main()
