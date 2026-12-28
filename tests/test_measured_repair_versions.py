"""Exercise the archived feedback formats offline with synthetic evidence."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


VERIFY = Path(__file__).resolve().parents[1] / 'studies/matched_repairs/versions/verify.py'


@unittest.skipUnless(shutil.which('patch'), 'The historical source patches require patch')
class MeasuredRepairVersions(unittest.TestCase):
    def test_sources_and_prior_snippets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output = root / 'sources'
            report = subprocess.check_output(
                [sys.executable, '-B', str(VERIFY), '--output', str(output)],
                text=True, timeout=30,
            )
            self.assertIn('12 exact source identities, 1 redacted', report)
            self.assertIn('46 exact file sets, 2 with a redacted wrapper', report)
            groups = list(output.glob('*/repair_context.py'))
            self.assertEqual(len(groups), 9)
            error = 'ValueError: invalid sample'
            hint = '[AIDEAL fix:sample] Pass a positive value.'
            code = 'sample(-1)'
            (root / 'request.json').write_text(json.dumps({'api': 'sample'}))
            (root / 'response.txt').write_text(code)
            (root / 'stdout.txt').write_text('')
            (root / 'stderr.txt').write_text(error + '\n' + hint)
            (root / 'execution.json').write_text(json.dumps({'exit_code': 1}))
            result = {'metrics': {'sample': {'attempt_evidence': [tmp], 'error': error}}}
            for path in groups:
                with self.subTest(group=path.parent.name):
                    spec = importlib.util.spec_from_file_location('feedback_example', path)
                    context = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(context)
                    text, _ = context.feedback(result, 'sample', 1, str.strip)
                    body = json.loads(text)
                    self.assertEqual(body['previous_complete_snippet'], code)
                    self.assertIn(hint, body['ordinary_execution_feedback'])
