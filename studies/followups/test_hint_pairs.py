"""Offline controls for replay integrity and private native execution."""
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from . import hint_pairs as hints


class HintPairTests(unittest.TestCase):
    def setUp(self):
        self.base = 'Index out of range.'
        self.suffix = ' [AIDEAL fix:index] Use "index" ≥ 0.'
        self.message = self.base + self.suffix

    def context(self, snippet='x = 1', extra=''):
        feedback = f'ValueError: {self.message}\n    frame\n{self.message}{extra}'
        raw = json.dumps(dict(previous_complete_snippet=snippet,
                              ordinary_execution_feedback=feedback), ensure_ascii=False)
        return raw, dict(user='Preamble\n' + raw + '\nAfter', system='Keep this.')

    def test_remove_every_copy_only_in_feedback(self):
        raw, request = self.context(snippet='x = "a"\n' + self.base)
        user, copies, diagnostic = hints.remove_hint(request, raw, self.message)
        self.assertEqual(copies, 2)
        self.assertEqual(user, request['user'].replace(
            json.dumps(self.suffix, ensure_ascii=False)[1:-1], ''))
        plain = f'ValueError: {self.base}\n    frame\n{self.base}'
        self.assertEqual(diagnostic, hints.sha(plain))
        self.assertIn(self.message.split(' [')[0], user)
        self.assertEqual(request['system'], 'Keep this.')
        self.assertEqual(request['user'].count('[AIDEAL fix:'), 2)

    def test_reject_mixed_diagnostics_or_message_outside_feedback(self):
        for args in [{'snippet': self.message}, {'extra': ' [AIDEAL fix:other] X'},
                     {'extra': self.suffix}]:
            raw, request = self.context(**args)
            with self.assertRaises(ValueError):
                hints.remove_hint(request, raw, self.message)
        raw, request = self.context()
        for wrong in (self.base, self.message + 'More'):
            with self.assertRaises(ValueError):
                hints.remove_hint(request, raw, wrong)
        for changed in (dict(user=raw + raw), dict(user=raw + self.message),
                        dict(system=self.message), dict(user='unrelated')):
            with self.assertRaises(ValueError):
                hints.remove_hint(dict(request, **changed), raw, self.message)

    def test_scaffold_boundaries_keep_indentation_and_strip_prior_solution(self):
        markers = ['# TODO API_TEST_START', '# TODO API_TEST_END']
        old = 'def run():\n    # TODO API_TEST_START\n    old()\n    # TODO API_TEST_END\n'
        prefix, snippet, suffix, indent = hints.region(old, markers)
        self.assertEqual((snippet, indent), ('old()', '    '))
        self.assertEqual(prefix + indent + 'new()\n' + suffix, old.replace('old()', 'new()'))
        for broken in (old + old, old.replace(markers[0], ''), old.replace(markers[1], '')):
            with self.assertRaises(ValueError):
                hints.region(broken, markers)

    def test_changed_file_is_rejected(self):
        with TemporaryDirectory() as tmp:
            f = Path(tmp)/'request.json'
            f.write_text('a')
            self.assertEqual(hints.checked(f, hints.sha('a')), b'a')
            f.write_text('b')
            with self.assertRaises(ValueError):
                hints.checked(f, hints.sha('a'))

    def test_checker_never_exposes_request_or_host_environment(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = root/'source/apis/key/round_01/execution/run/attempt_0001'
            old.mkdir(parents=True)
            (root/'private.json').write_text('not for candidate')
            program = old/'api_test.py'
            program.write_text(f'output="{old}/output"\n# start\nold()\n# end\n')
            contract = old/'execution_contract.json'
            contract.write_text(json.dumps(dict(version='native-execution-v2', cwd=str(old),
                                                output_root=str(old/'output'), jvm_assertions=False)))
            launch = old.parents[5]/'LAUNCH.json'
            cfg = dict(require_correctness=True, strip_snippet_imports=False, region=['# start','# end'])
            launch.write_text(json.dumps(dict(native_inputs=dict(execute_config=cfg, timeout_s=5),
                                              runtime={})))
            row = dict(api='python:api', source_attempt=str(old), launch_sha256=hints.sha(launch.read_bytes()),
                       contract_sha256=hints.sha(contract.read_bytes()),
                       scaffold_sha256=hints.sha(program.read_bytes()))
            def fake(cmd, **opts):
                self.assertEqual(cmd[0], '/usr/bin/bwrap')
                self.assertNotIn('TEST_SECRET', opts['env'])
                self.assertEqual(opts['stdin'], subprocess.DEVNULL)
                folder = opts['cwd']
                self.assertEqual({p.name for p in folder.iterdir()}, {'output','api_test.py'})
                self.assertEqual((folder/'api_test.py').read_text(),
                                 'output="/work/output"\n# start\nnew()\n# end\n')
                return subprocess.CompletedProcess(cmd, 0)
            with patch.dict('os.environ', TEST_SECRET='must stay private'), \
                 patch.object(hints, 'checker', return_value=lambda *_: True), \
                 patch.object(hints, 'isolated_command', return_value=['/usr/bin/bwrap']), \
                 patch.object(hints.subprocess, 'run', side_effect=fake):
                result = hints.check(row, 'new()', directory=root/'private')
            self.assertEqual(result['status'], 'pass')
            self.assertEqual(result['public_feedback'], '')
            self.assertIn('old()', program.read_text())
