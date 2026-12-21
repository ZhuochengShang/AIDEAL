"""Public metrics tests use only synthetic, anonymized outcome flags."""
from collections import Counter
import unittest

from scripts.discovery_metrics import LIBRARIES, LEVELS, PROMPTS, report, validate


class DiscoveryMetricsTests(unittest.TestCase):
    def setUp(self):
        subjects = zip(Counter(LIBRARIES).elements(), Counter(LEVELS).elements())
        self.rows = [dict(puzzle=str(i), library=lib, level=level, prompt=prompt,
                          aliases=flag, rechecked='0', before='Failed', outputs='Failed',
                          accepted='Failed', strict='0', target_alias='0')
                     for i, (lib, level) in enumerate(subjects, 1)
                     for prompt in PROMPTS for flag in ('0', '1')]

    def test_pairs_and_independent_output_filter(self):
        self.rows[0].update(outputs='R0', accepted='R1', rechecked='1')
        self.rows[1].update(outputs='R1')
        self.rows[5].update(outputs='R2', accepted='R2', before='R2', strict='1')
        lines = report(self.rows).splitlines()
        self.assertEqual(lines[2].split(), 'guided off 0 0 1 1 1 0'.split())
        self.assertEqual(lines[3].split(), 'guided on 1 0 0 1 2 1'.split())
        self.assertIn('1 gained and 1 lost', lines[4])

    def test_missing_and_duplicate_cells(self):
        with self.assertRaisesRegex(ValueError, 'four conditions'):
            validate(self.rows[:-1])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            validate(self.rows[:-1] + self.rows[:1])

    def test_invalid_outcomes(self):
        for change in [dict(library='other'), dict(level='unknown'), dict(prompt='other'),
                       dict(accepted='R3'), dict(strict='1'), dict(aliases='yes'),
                       dict(outputs='R1', accepted='R0', before='R0'),
                       dict(outputs='R0', accepted='R0', target_alias='1', before='R0'),
                       dict(outputs='R0', accepted='R0')]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate([dict(self.rows[0], **change)] + self.rows[1:])
