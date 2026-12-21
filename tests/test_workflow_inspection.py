"""Inspection must not invent completeness, pair different banks, or execute evidence."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'notebooks'))
from inspection_tools import paired_rows, TraceSession
from scripts.inspect_workflow import inspect_arm, sha


class InspectionTests(unittest.TestCase):
    def test_missing_run_is_unavailable_not_zero_success(self):
        with tempfile.TemporaryDirectory() as root:
            row = inspect_arm(Path(root), 'demo', 'original')
            self.assertFalse(row['available'])
            self.assertNotIn('passes', row)

    def test_changed_completion_binding_is_visible(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root)
            result = {'run': {'complete': True, 'selected_api_count': 0}, 'details': {}, 'passes': 0}
            (p/'result.json').write_text(json.dumps(result))
            receipt = {'complete': True, 'selected_api_count': 0,
                       'result': {'path': str(p/'result.json'), 'sha256': 'wrong'}}
            (p/'completion.json').write_text(json.dumps(receipt))
            row = inspect_arm(p, 'demo', 'original')
            self.assertIn('completion_result_binding_mismatch', [x['reason'] for x in row['issues']])

    def test_unmatched_or_pending_ids_have_no_effect_estimate(self):
        arms = [{'bank': 'demo', 'arm': a, 'available': True, 'complete': True,
                 'issues': [], 'passes': 1, 'targets': [{'api': api, 'status': 'pass'}]}
                for a, api in [('original', 'f'), ('generated_d1', 'g')]]
        row = paired_rows({'arms': arms})[0]
        self.assertEqual(2, row['unmatched_targets'])
        self.assertIsNone(row['delta_percentage_points'])
        arms[1]['targets'] = [{'api': 'f', 'status': 'provider_pending'}]
        self.assertIsNone(paired_rows({'arms': arms})[0]['delta_percentage_points'])

    def test_notebook_stepper_uses_real_native_r0_r1_r2_and_resume(self):
        with tempfile.TemporaryDirectory() as root:
            session = TraceSession(ROOT, root)
            self.addCleanup(session.close)
            pieces = []
            for _ in range(15):
                pieces.append(session.advance(show=False))
                if session.done: break
            self.assertTrue(session.done)
            summary = json.loads((session.output/'summary.json').read_text())
            self.assertEqual(('scripted', 'pass', 3), (summary['mode'], summary['status'], summary['requests']))
            resumed = json.loads((session.output/'resume_result.json').read_text())
            self.assertEqual(1, resumed['run']['resumed_apis'])
            self.assertIn('expected 5, got 6', '\n'.join(pieces))
            self.assertIn('passed at R2', '\n'.join(pieces))


if __name__ == '__main__': unittest.main()
