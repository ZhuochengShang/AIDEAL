"""Offline report and chart checks using synthetic saved evidence only."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts import analyze_results as analysis

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def native_fixture():
    """Three paired APIs. One loses acceptance and two gain it."""
    manifest, attempts = [], []
    for code, docs, pin, counts, chains in [
        ("O", "Original documentation", "a" * 64, (1, 1, 1), ("P", "FFF", "I")),
        ("R", "Generated README", "b" * 64, (0, 1, 2), ("FFF", "FP", "FFP")),
    ]:
        manifest.append(dict(bank="Synthetic <grid>", condition=code, targets=3,
                             accepted_r0=counts[0], accepted_by_r1=counts[1], accepted_by_r2=counts[2],
                             infrastructure=0, provider_pending=0, completion_sha256=pin))
        for api, chain in zip(("cols", "rows", "tiles"), chains):
            for i, result in enumerate(chain):
                attempts.append({
                    "Bank": "Synthetic <grid>", "Documentation": docs, "Aliases": "No",
                    "Embedded hints": "No", "API": api, "Attempt": analysis.ROUNDS[i],
                    "Outcome": {"P": "pass", "F": "fail", "I": "generation_invalid"}[result],
                    "Failure category": {"P": "", "F": "compile", "I": "empty"}[result],
                    "Model calls": 1, "Input tokens": 10, "Output tokens": 2,
                    "Recorded seconds": 0.5, "Completion SHA256": pin})
    return manifest, attempts


class AnalysisTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.demo, self.out = self.root / "demo", self.root / "analysis"
        self.manifest = self.root / "CURRENT_RESULT_SOURCES.csv"
        self.attempts = self.root / "library-results/attempts/synthetic.csv"
        self.attempts.parent.mkdir(parents=True)

    def cli(self, script, *args):
        result = subprocess.run([sys.executable, "-B", SCRIPTS / script, *args],
                                cwd=self.root, capture_output=True, text=True, timeout=60)
        self.assertEqual(0, result.returncode, result.stderr)

    def original(self, name, repairs, selected, outcomes):
        metrics = {str(i): (dict(status='pass', pass_round=value) if isinstance(value, int)
                            else dict(status='fail', error_category=value))
                   for i, value in enumerate(outcomes)}
        providers = outcomes.count('provider-incomplete-output')
        complete = selected == len(outcomes) and not providers
        run = dict(max_fix_rounds=repairs, api_count=selected, complete=complete)
        folder = self.root/name
        folder.mkdir()
        (folder/'result.json').write_text(json.dumps(dict(doc_source='original', run=run, metrics=metrics)))
        return dict(status='completed' if complete else 'incomplete', repairs=repairs, selected=selected,
                    recorded=len(metrics), provider_errors=providers, passes=sum(m['status']=='pass' for m in metrics.values()))

    def test_original_batch_distinguishes_blocked_from_zero_and_counts_first_passes(self):
        batch = {'sample': self.original('sample', 2, 4, [0, 1, 2, 'compile']),
                 'zero': self.original('zero', 2, 1, ['compile']),
                 'blocked': dict(status='blocked', repairs=2),
                 'next': dict(status='not_started', repairs=2)}
        (self.root/'blocked').mkdir()
        (self.root/'blocked/result.json').write_text('stale evidence must not be read')
        (self.root/'summary.json').write_text(json.dumps(batch))
        self.cli('analyze_results.py', '--original', self.root)
        sample, zero, blocked, waiting = analysis.rows(self.out/'rounds.csv')
        self.assertEqual(['1','1','1','3','75.0'], [sample[key] for key in
                         ('new_r0','new_r1','new_r2','accepted','final_percent')])
        self.assertEqual(('0', '0.0'), (zero['accepted'],zero['final_percent']))
        self.assertEqual(('', '', ''), (blocked['new_r0'], blocked['accepted'], waiting['final_percent']))
        page = (self.out/'index.html').read_text()
        for text in ('Native API acceptance', 'R0 passes', 'R1 fixes', 'R2 fixes', 'Cumulative', '75.0%', 'blocked'):
            self.assertIn(text, page)
        with self.assertRaisesRegex(ValueError, 'Inconsistent Original batch'):
            analysis.save_original_report(self.root, batch, 0)

    def test_original_batch_interruption_has_no_final_rate(self):
        batch = {'a': self.original('a', 0, 3, [0, 'provider-incomplete-output']),
                 'b': self.original('b', 0, 1, ['infra'])}
        analysis.save_original_report(self.root, batch, 0)
        partial, setup = analysis.rows(self.out/'rounds.csv')
        self.assertNotIn('new_r1', partial)
        self.assertEqual(('1', '1', ''), (partial['completed'], partial['new_r0'], partial['final_percent']))
        self.assertEqual(('0', '', ''), (setup['completed'], setup['accepted'], setup['final_percent']))
        self.assertNotIn('R1 fixes', (self.out/'index.html').read_text())
        # A blocked restart must clear the old display without deleting the recorded attempts.
        analysis.save_original_report(self.root, {'a': {'status':'blocked'}}, 0)
        self.assertEqual('', next(analysis.rows(self.out/'rounds.csv'))['accepted'])
        self.assertTrue((self.root/'a/result.json').is_file())

    def test_paused_and_resumed_demo_then_tampered_report(self):
        for pause in (True, False):
            self.cli("reproduce_demo.py", "--output", self.demo, *(["--pause-after-first"] if pause else []))
            self.cli("analyze_results.py", "--results", self.demo / "results", "--output", self.out)
            page = (self.out / "index.html").read_text(encoding="utf-8")
            self.assertIn("Synthetic demonstration", page)
            self.assertIn("Unreported", page)
            self.assertNotIn('href="failures.csv"', page)
            rows = list(analysis.rows(self.out / "rounds.csv"))
            pairs = list(analysis.rows(self.out / "pairs.csv"))
            self.assertEqual((4, 2), (len(rows), len(pairs)))
            self.assertEqual(3 if pause else 0, sum(r["final_percent"] == "" for r in rows))
            self.assertEqual([1, 0, 0] if pause else [4, 2, 1],
                             [sum(int(r[k]) for r in rows) for k in ("accepted", "new_r0", "new_r1")])
            self.assertEqual(1, sum(int(r["new_r2"]) for r in rows))
            self.assertEqual(pause, "Pending" in page)
            self.assertEqual({""} if pause else {"0.0"}, {p["final_change_pp"] for p in pairs})
        path = self.demo / "results/report.json"
        report = analysis.read(path)
        report["metrics"]["Original README"]["puzzle"]["first_attempt_correct"] = 1
        path.write_text(json.dumps(report))
        with self.assertRaisesRegex(ValueError, "Report differs"):
            analysis.independent(path.parent, None)

    def test_native_recovery_regression_and_resources(self):
        manifest, attempts = native_fixture()
        write_csv(self.manifest, manifest)
        write_csv(self.attempts, attempts)
        self.cli("analyze_results.py", "--native", self.root, "--output", self.out)
        page = (self.out / "index.html").read_text(encoding="utf-8")
        self.assertIn("Synthetic &lt;grid&gt;", page)
        self.assertIn('href="failures.csv"', page)
        self.assertIn("+33.33 pp", page)
        pair, = analysis.rows(self.out / "pairs.csv")
        self.assertEqual(("3", "2", "1"), (pair["matched"], pair["gained"], pair["lost"]))
        original, generated = analysis.rows(self.out / "rounds.csv")
        self.assertEqual(("1", "2"), (original["accepted"], generated["accepted"]))
        self.assertEqual(("8", "80", "16", "4.0"), tuple(generated[k] for k in (
            "calls", "input_tokens", "output_tokens", "recorded_seconds")))
        self.assertEqual(10, sum(int(r["count"]) for r in analysis.rows(self.out / "failures.csv")))

    def test_invalid_native_evidence_cannot_enter_the_comparison(self):
        manifest, attempts = native_fixture()
        for label, cells, records in [
            ("missing condition", manifest, attempts[:5]),
            ("missing round", manifest, attempts[:-2] + attempts[-1:]),
            ("duplicate attempt", manifest, attempts + attempts[:1]),
            ("duplicate manifest", manifest + manifest[:1], attempts),
            ("unpaired API", manifest, [dict(attempts[0], API="other")] + attempts[1:]),
            ("stale attempt", manifest, [dict(attempts[0], **{"Completion SHA256": "c" * 64})] + attempts[1:]),
            ("incomplete cell", [dict(manifest[0], provider_pending=1), manifest[1]], attempts),
        ]:
            with self.subTest(label):
                write_csv(self.manifest, cells)
                write_csv(self.attempts, records)
                with self.assertRaises(ValueError):
                    analysis.native(self.root)
