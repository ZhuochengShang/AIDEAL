"""Synthetic offline demo integration tests, including its actual subprocess adapters."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.reproduce_demo import check


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/reproduce_demo.py"


class ReproduceDemoTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "synthetic run"
        self.results = self.root / "results"

    def launch(self, *flags, success=True):
        result = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--output", str(self.root), *flags],
            cwd=self.root.parent, capture_output=True, text=True, timeout=60)
        self.assertEqual(success, result.returncode == 0, result.stdout + result.stderr)
        return result

    def records(self):
        with (self.results / "results.csv").open(newline="") as stream:
            return list(csv.DictReader(stream))

    def test_pause_and_resume_without_repeating_the_first_repair(self):
        first = self.launch("--pause-after-first")
        self.assertIn("SYNTHETIC", first.stdout)
        self.assertIn("R0 fail -> R1 fail -> R2 pass", first.stdout)
        self.launch("--pause-after-first")
        frozen = json.loads((self.root / "freeze/frozen.json").read_text())
        controls = frozen["validation"]["controls"]
        self.assertEqual(6, len(controls))
        self.assertTrue(all(c["valid"] for c in controls))
        self.assertEqual({"reference", "wrong_output", "no_target_call"}, {c["role"] for c in controls})
        partial = (self.root / "partial.json").read_bytes()
        self.assertFalse(json.loads(partial)["all_complete"])
        row, = self.records()
        self.assertEqual(("puzzle", "False", "2"), (row["kind"], row["first_attempt_pass"], row["first_pass_round"]))
        unit = self.results / row["arm"] / (row["case_id"] + "--" + row["trial_id"])
        guide = json.loads((SCRIPT.parents[1] / "docs/review_routes.json").read_text())["example"]
        self.assertEqual(len(guide), 3)
        prior = feedback = None
        for n in range(3):
            attempt = unit / f"round_{n:02}"
            request = json.loads((attempt / "provider_001/request.json").read_text())
            self.assertNotIn("oracle_path", str(request))
            self.assertNotIn("expected", request["prompt"])
            if prior:
                self.assertIn(prior["code"], request["prompt"])
                self.assertIn(feedback, request["prompt"])
            prior = json.loads((attempt / "provider_001/process.json").read_text())["payload"]
            verdict = json.loads((attempt / "execution_001/process.json").read_text())["payload"]
            # Keep the walkthrough grounded in the running, offline example.
            self.assertEqual(guide[n], dict(request=request, response=prior, verdict=verdict))
            self.assertEqual(n == 2, verdict["oracle_pass"])
            self.assertTrue(verdict["target_reached"])
            feedback = verdict["public_feedback"]

        before = {p: p.stat().st_mtime_ns for p in unit.rglob("process.json")}
        self.launch()
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in unit.rglob("process.json")})
        self.assertEqual(partial, (self.root / "partial.json").read_bytes())
        rows = self.records()
        self.assertTrue(all(r["synthetic"] == "True" and r["status"] == "pass" for r in rows))
        self.assertEqual({("Original README", "micro"): 1, ("Original README", "puzzle"): 2,
                          ("Generated README", "micro"): 0, ("Generated README", "puzzle"): 0},
                         {(r["arm"], r["kind"]): int(r["first_pass_round"]) for r in rows})
        report = json.loads((self.results / "report.json").read_text())
        self.assertTrue(report["all_complete"])
        self.assertIn("SYNTHETIC", report["scope"])
        self.assertIn("SYNTHETIC", (self.results / "REPORT.md").read_text())
        self.assertEqual(7, sum(r["calls_without_usage"] for r in report["resources"].values()))
        self.launch()
        self.assertEqual(rows, self.records())
        self.assertEqual(7, len(list(self.results.rglob("provider_*/process.json"))))

    def test_one_command_keeps_existing_results_when_the_input_changes(self):
        self.launch()
        original = (self.results / "report.json").read_bytes()
        doc = self.root / "inputs/generated.md"
        doc.write_text("Edited synthetic example")
        self.assertIn("changed", self.launch(success=False).stderr)
        self.assertEqual("Edited synthetic example", doc.read_text())
        self.assertEqual(original, (self.results / "report.json").read_bytes())

    def test_checker_rejects_arbitrary_python_and_partial_matches(self):
        oracle = self.root.parent / "synthetic.json"
        oracle.write_text(json.dumps({"tests": [
            {"input": {"width": 8, "tile": 4}, "expected": 2},
            {"input": {"width": 9, "tile": 4}, "expected": 3}]}))

        def run(code):
            return check({"code": code, "oracle_path": str(oracle)})

        self.assertFalse(run("__import__('sys').exit()")["execution_pass"])
        self.assertFalse(run("tile_count(width, tile) // 0")["execution_pass"])
        self.assertFalse(run("width // tile")["oracle_pass"])
        bypass = run("(width + tile - 1) // tile")
        self.assertTrue(bypass["oracle_pass"])
        self.assertFalse(bypass["target_reached"])
