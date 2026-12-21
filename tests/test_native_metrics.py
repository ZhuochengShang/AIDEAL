"""Only the public aggregate files are needed to check the native snapshot."""
import csv
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from scripts.native_metrics import DEFAULT, report


class NativeMetricsTests(unittest.TestCase):
    def test_published_counts(self):
        result = report()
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

    def test_corrupted_or_partial_snapshot(self):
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
                for path in DEFAULT.glob('*.csv'):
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
                    report(folder)
