"""Offline checks for the public view. No local research workspace required."""
import csv
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.public_dashboard import AUDIT, REVIEW, read_native, render


EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
NATIVE = "native-2026-12-22"


def copy_tables(dest):
    shutil.copytree(EVIDENCE / REVIEW, dest / REVIEW)
    for release in (NATIVE, AUDIT, "discovery-31", "rdpro-scala"):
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
        for label in ("1,113 / 2,711", "1,131 / 2,711", "1,503 / 2,711", "1,512 / 2,711",
                      "48 library and condition combinations", "1,426 APIs pass with both documents",
                      "763 APIs", "+14 / −0", "+2 / −5"):
            self.assertIn(label, html)
        self.assertIn("1,685 / 2,711", html)
        self.assertIn("1,689 / 2,711", html)
        self.assertIn("getTileIDAtPixel", html)
        self.assertIn("Thumbnailator", html)
        self.assertNotIn("RDPro Java", html)
        self.assertNotIn("GeoKeyEntry", html)
        self.assertEqual(html, (EVIDENCE.parent / "docs/public-dashboard.html").read_text(encoding="utf-8"))
        self.assertEqual(html.count("<table>"), 16)
        self.assertIn("23 of 10,901 repair requests", html)
        self.assertEqual(html.count("8 of 8 scored"), 6)
        self.assertIn('<strong class="best">62.9%</strong>', html)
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
        for name in (f"{REVIEW}/paired-apis.csv", f"{AUDIT}/conditions.csv", f"{AUDIT}/revision.csv", f"{AUDIT}/requests.csv",
                     f"{AUDIT}/outcomes.csv", "rdpro-scala/tasks.csv", f"{NATIVE}/six-trials.csv", f"{NATIVE}/six-conditions.csv",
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

    def test_distinct_study_views_and_revision_cohorts(self):
        html = render(EVIDENCE)
        for label, trials, d1, d2 in (
            ("As recorded", "13,608", "1,124", "1,163"),
            ("Worker corrected", "13,613", "1,126", "1,165"),
            ("First screen", "13,535", "1,117", "1,156"),
            ("Final screen", "13,474", "1,117", "1,156"),
        ):
            self.assertIn(f'{label}</th><td>{trials}</td><td>{d1}</td><td>{d2}</td>', html)
        self.assertIn("Edited</th><td>85</td><td>10</td><td>53</td><td>50 / 7</td><td>+43", html)
        self.assertIn("Unchanged</th><td>2,626</td><td>1,107</td><td>1,103</td><td>1 / 5</td><td>-4", html)
        self.assertIn("577 APIs", html)
        self.assertIn("43,494 requests", html)
        self.assertIn("29,168,603", html)

    def test_invalid_review_or_untrusted_text_never_renders(self):
        for name, field, value in (
            ("conditions", "held", "999"),
            ("revision", "D1", "3333"),
            ("requests", "calls", "0"),
            ("outcomes", "delivered", "10000"),
            ("conditions", "library", "<script>unsafe</script>"),
            ("requests", "input", "<b>999</b>"),
        ):
            with self.subTest(name=name, field=field), TemporaryDirectory() as tmp:
                base = Path(tmp)
                copy_tables(base)
                path = base / AUDIT / f"{name}.csv"
                with path.open(newline="") as f:
                    rows = list(csv.DictReader(f))
                rows[-1][field] = value
                with path.open("w", newline="") as f:
                    writer = csv.DictWriter(f, fieldnames=list(rows[0]))
                    writer.writeheader()
                    writer.writerows(rows)
                with self.assertRaises(ValueError):
                    render(base)
