"""Offline checks for the public view. No local research workspace required."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.public_dashboard import read_native, render


EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
NATIVE = "native-2026-12-22"


def copy_tables(dest):
    for release in (NATIVE, "discovery-31", "rdpro-scala"):
        (dest / release).mkdir()
        for source in (EVIDENCE / release).glob("*.csv"):
            shutil.copyfile(source, dest / release / source.name)


class PublicDashboardTest(unittest.TestCase):
    def test_fresh_output_folder_and_private_dashboard_protection(self):
        script = EVIDENCE.parent / 'scripts' / 'public_dashboard.py'
        with TemporaryDirectory() as temp:
            dest = Path(temp) / 'fresh' / 'report.html'
            args = [sys.executable, str(script), '--evidence', str(EVIDENCE), '--output']
            subprocess.run([*args, str(dest)], check=True)
            self.assertEqual(dest.read_text(encoding='utf-8'), render(EVIDENCE))
            private = dest.with_name('DASHBOARD.html')
            private.write_text('private')
            result = subprocess.run([*args, str(private)], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(private.read_text(), 'private')
            evidence = dest.with_name('six-trials.csv')
            evidence.write_text('existing results')
            result = subprocess.run([*args, str(evidence)], capture_output=True)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(evidence.read_text(), 'existing results')

    def test_three_rounds_and_separate_corrected_pilot(self):
        html = render(EVIDENCE)
        for label in ("1,122 / 2,711", "1,138 / 2,711", "1,522 / 2,711", "1,521 / 2,711",
                      "48 of 48 configurations scored", "1,437 APIs pass with both documents",
                      "738 APIs", "+14 / −0", "+2 / −5"):
            self.assertIn(label, html)
        self.assertEqual(html.count("1,705 / 2,711"), 2)
        self.assertIn("getTileIDAtPixel", html)
        self.assertIn("Thumbnailator", html)
        self.assertNotIn("RDPro Java", html)
        self.assertNotIn("GeoKeyEntry", html)
        self.assertEqual(html, (EVIDENCE.parent / "docs/public-dashboard.html").read_text(encoding="utf-8"))
        self.assertEqual(html.count("<table>"), 12)
        self.assertIn("22 of 10,902 repair requests", html)
        self.assertEqual(html.count("8 of 8 scored"), 6)
        self.assertIn('<strong class="best">63.5%</strong>', html)
        for private in ("<script", " src=", "https://", "/Users/", "/home/", "file://"):
            self.assertNotIn(private, html)

    def test_ambiguous_trial_rows_rejected(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_tables(base)
            path = base / NATIVE / "six-trials.csv"
            original = path.read_text().splitlines(keepends=True)
            for row, message in [
                (original[1], "Duplicate"),
                ("RDPro Java,extra,R1,R1,R1,R1,R1,R1,R1,R1\n", "unexpected APIs"),
                ("MDAnalysis,missing,R0\n", "Incomplete row")
            ]:
                path.write_text("".join(original) + row)
                with self.assertRaisesRegex(ValueError, message):
                    render(base)
            self.assertEqual(read_native(EVIDENCE / NATIVE).first["RDPro Scala", "RAH"], (13, 18, 9))

    def test_incomplete_aggregate_or_puzzle_rejected(self):
        for name in ("rdpro-scala/tasks.csv", f"{NATIVE}/six-trials.csv", f"{NATIVE}/six-conditions.csv",
                     "discovery-31/outcomes.csv", "discovery-31/summary.csv"):
            with self.subTest(file=name), TemporaryDirectory() as tmp:
                base = Path(tmp)
                copy_tables(base)
                path = base / name
                lines = path.read_text().splitlines(keepends=True)
                # The pilot reads only the corrected outcomes.
                index = next(i for i, line in enumerate(lines)
                             if i and not line.startswith("original,"))
                del lines[index]
                path.write_text("".join(lines))
                with self.assertRaises((KeyError, ValueError)):
                    render(base)
