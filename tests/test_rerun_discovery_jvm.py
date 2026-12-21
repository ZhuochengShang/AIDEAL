"""The corrected discovery runner can reuse a reply only on the original history."""
import importlib.util
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

if not importlib.util.find_spec('studies.discovery'):
    raise unittest.SkipTest('Requires the frozen study release')

from scripts.rerun_discovery_jvm import (
    SIGNATURE, NeedsRepair, affected, corrected_check, digest, reply, reusable,
)
from workflow.execution import atomic_json


class DiscoveryCorrectionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.args = SimpleNamespace(pilot=Path(temp.name)/'original', output=Path(temp.name)/'new')
        self.saved = self.args.pilot/'run/chains/task'
        self.work = self.args.output/'chains/task'
        self.req = {'prompt': 'stated problem'}
        self.body = {'code': 'first'}
        for n in range(3):
            for root in (self.saved, self.work):
                folder = root/f'R{n}'
                atomic_json(folder/'request.json', self.req)
                if root == self.saved or n < 2:
                    atomic_json(folder/'response.json', dict(body=self.body, checksum=digest([self.req, self.body])))

    def test_same_prompt_cannot_hide_a_different_history(self):
        self.assertTrue(reusable(self.saved/'R2', self.work/'R2', self.req))
        atomic_json(self.work/'R1/response.json', {'body': {'code': 'other'}})
        self.assertFalse(reusable(self.saved/'R2', self.work/'R2', self.req))

    def test_offline_stops_before_dispatch_and_never_replaces_r0(self):
        budget = Mock()
        with self.assertRaises(NeedsRepair):
            reply(self.args, budget, None, {'prompt': 'changed'}, self.work/'R1')
        with self.assertRaises(ValueError):
            reply(self.args, budget, Mock(), {'prompt': 'changed'}, self.work/'R0')
        budget.call.assert_not_called()

    def test_reuse_has_no_new_provider_marker(self):
        budget = Mock()
        self.assertEqual(reply(self.args, budget, Mock(), self.req, self.work/'R2'), self.body)
        self.assertTrue((self.work/'R2/reuse.json').exists())
        self.assertFalse((self.work/'R2/dispatched').exists())
        budget.call.assert_not_called()

    def test_paid_repair_resumes_without_a_second_dispatch(self):
        budget = Mock()
        budget.call.return_value = {'code': 'changed'}
        for _ in range(2):
            actual = reply(self.args, budget, Mock(), {'prompt': 'new'}, self.work/'R2')
            self.assertEqual(actual['code'], 'changed')
        budget.call.assert_called_once()
        with self.assertRaises(ValueError):
            reply(self.args, budget, Mock(), {'prompt': 'different'}, self.work/'R2')

    def test_later_header_also_selects_the_chain(self):
        for n, code in enumerate(('Array(k)', SIGNATURE['rdpro'] + '\nArray(k)\n}')):
            atomic_json(self.saved/f'R{n}/verdict.json', {'body': {'code': code}})
        self.assertTrue(affected(dict(library='rdpro', key='task'), self.saved.parent))
        self.assertFalse(affected(dict(library='mir_eval', key='task'), self.saved.parent))

    @patch('scripts.rerun_discovery_jvm.pilot_checks.evaluate')
    def test_retry_isolation_and_original_feedback(self, check):
        check.return_value = {'public_feedback': 'original', 'passed': False}
        code = SIGNATURE['rdpro'] + '\nArray(k)\n}'
        for i in range(2):
            res = corrected_check(None, dict(library='rdpro', aliases=False), {}, code, self.work/'R0')
            self.assertTrue(res['wrapper']['removed'])
            self.assertEqual(res['wrapper']['evidence'], f'check-{i:03d}')
            self.assertEqual(check.call_args.args[3], '\nArray(k)\n')
            self.assertEqual(res['public_feedback'], 'original')
