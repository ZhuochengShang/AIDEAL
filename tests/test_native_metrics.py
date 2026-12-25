"""The public tables must reproduce both the completed and earlier partial snapshots."""
import csv
import json
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.native_metrics import ARCHIVE, DEFAULT, archive_report, report
from scripts.native_results import BANKS, LABEL, TOTAL, read_native


class NativeMetricsTests(unittest.TestCase):
    def test_published_counts(self):
        result = report()
        self.assertIn("48 reviewed configurations, 21,688 eligible trials", result)
        self.assertIn("551 APIs had no credited pass", result)
        self.assertIn("22/10,902", result)
        study = read_native()
        self.assertEqual(study.first[TOTAL, "RAH"], (1129, 405, 188))
        self.assertEqual(study.changes["RAH"], (285, 268))
        self.assertEqual(study.hints, (10902, 22, 7))
        self.assertEqual(tuple(map(sum, zip(*study.compared.values()))), (1437, 268, 268, 738))

    def test_study_metadata_distinguishes_screened_and_scheduled(self):
        manifest = json.loads((DEFAULT.parents[1] / "CURRENT_STUDY.json").read_text())
        self.assertEqual(manifest["screened"], BANKS)
        self.assertEqual(manifest["screened_targets"], sum(BANKS.values()))
        self.assertEqual(manifest["results"], "evidence/" + DEFAULT.name)
        self.assertEqual(manifest["reviewed_configurations"], len(BANKS) * len(LABEL))
        self.assertEqual(manifest["reviewed_trials"], sum(manifest["selected"].values()) * len(LABEL))
        self.assertEqual(manifest["screened_trials"], sum(BANKS.values()) * len(LABEL))

    def test_inconsistent_data_rejected(self):
        for name, field, change in [
            ("six-trials", "O", "R3"), ("six-trials", "H", "R0"),
            ("persistent", "classification", "Screened out"),
            ("six-conditions", "gains", "10"), ("six-conditions", "mean_input", "7.60"),
            ("six-conditions", "repair_calls", "1"),
            ("hint-delivery", "repairs", "0"), ("hint-delivery", "delivered", "9000"),
            ("Table-4-all-conditions", "tslearn (352)", "1"),
            ("Table-4-all-conditions", "All six %", "0.0")
        ]:
            with self.subTest(name=name, field=field), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                for path in DEFAULT.glob("*.csv"):
                    shutil.copyfile(path, folder / path.name)
                target = folder / (name + ".csv")
                with target.open(newline="") as source:
                    rows = list(csv.DictReader(source))
                rows[0][field] = change
                with target.open("w", newline="") as out:
                    writer = csv.DictWriter(out, fieldnames=rows[0])
                    writer.writeheader()
                    writer.writerows(rows)
                with self.assertRaises(ValueError):
                    report(folder)

    def test_repair_counts_must_fit_first_pass_rounds(self):
        # Change both totals together so their sum still agrees. Original has
        # 1,122 initial passes, 400 first repairs and 183 second repairs.
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for path in DEFAULT.glob("*.csv"):
                shutil.copyfile(path, folder / path.name)
            target = folder / "six-conditions.csv"
            with target.open(newline="") as source:
                rows = list(csv.DictReader(source))
            original = next(row for row in rows if row["condition"] == "Original")
            for repairs in (0, 765, 2779):
                with self.subTest(repairs=repairs):
                    original.update(repair_calls=str(repairs), calls=str(2711 + repairs))
                    with target.open("w", newline="") as out:
                        writer = csv.DictWriter(out, fieldnames=rows[0])
                        writer.writeheader()
                        writer.writerows(rows)
                    with self.assertRaisesRegex(ValueError, "Invalid model call totals"):
                        report(folder)

    def test_earlier_aggregate_counts(self):
        result = archive_report()
        self.assertIn('43 reviewed configurations, 20,283 trials, 68 matched', result)
        self.assertIn('Original 1,363/2,098', result)
        self.assertIn('Combined 1,401/2,098', result)
        self.assertIn('1,889 passes, 488 more', result)
        self.assertIn('1,746/2,098', result)
        self.assertIn('143 APIs', result)
        self.assertIn('245 gained and 207 lost', result)
        self.assertIn('16/9,722', result)
        self.assertIn('1,722 vs 1,742, after review 1,705 vs 1,705', result)
        self.assertIn('Original only 268, generated only 268, both 1,437, neither 738', result)

    def test_corrupted_earlier_snapshot(self):
        for name, field, reason in [
            ('rounds', 'new_r0', 'trial counts'), ('rounds', 'completed', 'trial counts'),
            ('pairs', 'gained', 'pair'), ('pairs', 'matched', 'pair'),
            ('screened', 'Recorded passes by R2', 'trial counts'),
            ('screened', 'Screened APIs', 'trial counts'),
            ('screened', 'R1 first pass', 'subtotal'),
            ('pairs', 'duplicate', 'Duplicate'), ('screened', 'remove', 'Missing'),
            ('overlap', 'apis', 'overlap'), ('overlap', 'duplicate', 'Duplicate'),
            ('hints', 'repairs', 'hint'), ('hints', 'remove', 'hint'),
            ('coverage', 'remove', 'coverage'), ('coverage', 'both', 'coverage'),
            ('failures_by_initial_error', 'New R2', 'failure counts'),
            ('failures_by_initial_error', 'Incomplete', 'failure counts'),
            ('failures_by_initial_error', 'remove', 'failure groups'),
            ('coverage', 'withheld_generated', 'coverage')
        ]:
            with self.subTest(field=field), TemporaryDirectory() as tmp:
                folder = Path(tmp)
                for path in ARCHIVE.glob('*.csv'):
                    shutil.copyfile(path, folder/path.name)
                target = folder/(name+'.csv')
                with target.open(encoding='utf-8-sig', newline='') as f:
                    rows = list(csv.DictReader(f))
                if field == 'duplicate':
                    rows.append(rows[0])
                elif field == 'remove':
                    rows.pop()
                else:
                    row = next(r for r in rows if r.get('API set or subtotal') == 'Four complete banks') \
                        if reason == 'subtotal' else rows[0]
                    row[field] = str(int(row[field]) + 1)
                with target.open('w', newline='') as f:
                    writer = csv.DictWriter(f, fieldnames=rows[0])
                    writer.writeheader()
                    writer.writerows(rows)
                with self.assertRaisesRegex(ValueError, reason):
                    archive_report(folder)
