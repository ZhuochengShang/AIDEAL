"""Offline checks for the public view. No local research workspace required."""
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.public_dashboard import render


EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"


class PublicDashboardTest(unittest.TestCase):
    def test_three_rounds_and_separate_corrected_pilot(self):
        html = render(EVIDENCE)
        for label in ["1,133 / 2,780", "1,142 / 2,780", "1,550 / 2,780", "1,540 / 2,780",
                      "1,742 / 2,780", "1,730 / 2,780", "+14 / −0", "+2 / −5"]:
            self.assertIn(label, html)
        self.assertIn("1,705 original and 1,705 generated passes across 2,711 APIs", html)
        self.assertIn("getTileIDAtPixel", html)
        self.assertNotIn("GeoKeyEntry", html)
        self.assertEqual(html, (EVIDENCE.parent/'docs/public-dashboard.html').read_text(encoding='utf-8'))
        self.assertEqual(html.count("<table>"), 13)
        self.assertEqual(html.count("No eligible exception"), 4)
        self.assertEqual(html.count("Not evaluated"), 4)
        self.assertEqual(html.count("Awaiting review"), 1)
        for private in ("<script", " src=", "https://", "/Users/", "/home/", "file://"):
            self.assertNotIn(private, html)

    def test_incomplete_aggregate_or_puzzle_rejected(self):
        for name in ("rdpro-scala/tasks.csv", "native-2026-12-21/coverage.csv", "native-2026-12-21/screened.csv",
                     "discovery-31/outcomes.csv", "discovery-31/summary.csv"):
            with self.subTest(file=name), TemporaryDirectory() as tmp:
                base = Path(tmp)
                for release in ("native-2026-12-21", "discovery-31", "rdpro-scala"):
                    (base / release).mkdir()
                    for source in (EVIDENCE / release).glob("*.csv"):
                        shutil.copyfile(source, base / release / source.name)
                path = base / name
                lines = path.read_text().splitlines(keepends=True)
                path.write_text("".join(lines[:-1]))
                with self.assertRaises((KeyError, ValueError)):
                    render(base)
