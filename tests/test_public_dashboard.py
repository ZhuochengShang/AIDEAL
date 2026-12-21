"""Offline checks for the public view. No local research workspace required."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.public_dashboard import read_native, render


EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
NATIVE = "native-2026-12-21"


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

    def test_three_rounds_and_separate_corrected_pilot(self):
        html = render(EVIDENCE)
        for label in ("1,122 / 2,711", "1,138 / 2,711", "1,522 / 2,711", "1,521 / 2,711",
                      "43 of 48 configurations scored", "1,437 APIs pass with both documents",
                      "738 APIs", "+14 / −0", "+2 / −5"):
            self.assertIn(label, html)
        self.assertEqual(html.count("1,705 / 2,711"), 2)
        self.assertIn("getTileIDAtPixel", html)
        self.assertIn("Thumbnailator", html)
        self.assertNotIn("RDPro Java", html)
        self.assertNotIn("GeoKeyEntry", html)
        self.assertEqual(html, (EVIDENCE.parent / "docs/public-dashboard.html").read_text(encoding="utf-8"))
        self.assertEqual(html.count("<table>"), 12)
        self.assertEqual(html.count("<td>Prepared</td>"), 4)
        self.assertEqual(html.count("<td>In progress</td>"), 1)
        for private in ("<script", " src=", "https://", "/Users/", "/home/", "file://"):
            self.assertNotIn(private, html)

    def test_six_library_scope_is_identical_with_or_without_archived_rows(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            copy_tables(base)
            archive = {
                "screened.csv": "RDPro Java,Original,O,69,37,69,11,17,9,37,0",
                "coverage.csv": "RDPro Java,no,69,23,14,2,30,0,0",
            }
            for name in archive:
                path = base / NATIVE / name
                lines = path.read_text().splitlines(keepends=True)
                path.write_text("".join(line for line in lines if not line.startswith("RDPro Java,")))
            six = render(base)
            for name, row in archive.items():
                with (base / NATIVE / name).open("a") as file:
                    file.write(row + "\n")
            self.assertEqual(render(base), six)
            self.assertEqual(render(EVIDENCE), six)
            sizes, _, pairs = read_native(base / NATIVE)
            self.assertEqual(sizes["Thumbnailator"], 221)
            self.assertEqual(sizes["RDPro Scala"], 261)
            self.assertEqual(len(pairs), 6)
            self.assertEqual(tuple(map(sum, zip(*pairs.values()))), (1437, 268, 268, 738))

    def test_incomplete_aggregate_or_puzzle_rejected(self):
        for name in ("rdpro-scala/tasks.csv", f"{NATIVE}/coverage.csv", f"{NATIVE}/screened.csv",
                     "discovery-31/outcomes.csv", "discovery-31/summary.csv"):
            with self.subTest(file=name), TemporaryDirectory() as tmp:
                base = Path(tmp)
                copy_tables(base)
                path = base / name
                lines = path.read_text().splitlines(keepends=True)
                # The pilot reads only the corrected outcomes.
                index = next(i for i, line in enumerate(lines)
                             if i and not line.startswith(("RDPro Java,", "original,")))
                del lines[index]
                path.write_text("".join(lines))
                with self.assertRaises((KeyError, ValueError)):
                    render(base)
