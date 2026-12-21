"""Offline controls for assignment, context isolation, completion and resumption."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from . import paired as p


def verdict(code='x', passed=False):
    return dict(checked=True, passed=passed, code=code, public_feedback='public-'+code,
                secret='hidden', usage={'input_tokens': 5, 'output_tokens': 3})


class Arms(unittest.TestCase):
    def test_equal_maximum_and_no_cross_arm_context(self):
        seen = {}
        q = dict(prompt='task', model='model', temperature=0, max_output_tokens=20)
        def act(arm, i, r):
            seen[arm, i] = r
            return verdict(arm+str(i))
        p.paired_sql(q, 'task1', act)
        self.assertEqual(len(seen), 5)
        for i in (1, 2):
            self.assertEqual(seen['regenerate',i], q)
            self.assertEqual(seen['repair',i] | {'prompt':'task'}, q)
            self.assertNotIn('hidden', seen['repair',i]['prompt'])
        self.assertIn('public-initial0', seen['repair',1]['prompt'])
        self.assertIn('public-repair1', seen['repair',2]['prompt'])
        self.assertNotIn('public-initial0', seen['repair',2]['prompt'])

    def test_success_stops_each_branch_separately(self):
        def act(arm, i, r):
            return verdict(passed=arm=='repair')
        b = p.paired_sql({'prompt':'a'}, 'case', act)['branches']
        self.assertEqual((len(b['repair']),len(b['regenerate'])), (1,2))
        for early in [verdict(passed=True),dict(checked=False,passed=False)]:
            self.assertFalse(p.paired_sql({},'a',lambda *_: early)['branches'])

    def test_sql_input_projection(self):
        task = dict(id='a',kind='micro',api='op',hidden=['never'],reference_sql='private')
        reqs = p.sql_requests([task], {k:{'op':k} for k in p.SQL}, lambda t: 'public')
        self.assertEqual(len(reqs),2)
        for r in reqs:
            self.assertNotIn('never',str(r))
            self.assertNotIn('private',str(r))
            self.assertIn('public',r['request']['prompt'])

    def test_hints_need_both_arms(self):
        row = dict(system='s', model='m', temperature=0, max_output_tokens=10,
                   bank='b',api='a', pair_id='1')
        a = dict(row,arm='with_hint',user='x [AIDEAL fix:x]')
        b = dict(row,arm='without_hint',user='x')
        self.assertEqual(len(p.pair_rows([a,b])),1)
        for bad in [[a],[a,a],[a,dict(b,user=a['user'])],[a,dict(b,system='changed')]]:
            with self.assertRaises(ValueError):
                p.pair_rows(bad)

    def test_resume_without_rebilling(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            def generate(*args):
                return dict(code='snippet',finish_reason='STOP',model_seconds=1,usage={})
            def fail(*args):
                raise RuntimeError('stopped')
            with self.assertRaises(RuntimeError):
                p.recorded(root,{},generate,fail)
            v = p.recorded(root,{},fail,lambda code,d: verdict(code,True))
            self.assertEqual(v, p.recorded(root,{},fail,fail))
            self.assertTrue(v['passed'])
            with self.assertRaises(ValueError):
                p.recorded(root,{'prompt':'changed'},fail,fail)
            d = root/'other'
            d.mkdir()
            (d/'dispatched').touch()
            with self.assertRaises(ValueError):
                p.recorded(d,{},fail,fail)

    def test_incomplete_never_executed(self):
        with TemporaryDirectory() as tmp:
            outcome = p.recorded(Path(tmp),{},lambda *_:dict(code='partial',
                finish_reason='MAX_TOKENS',model_seconds=1,usage={}), None)
            self.assertFalse(outcome['checked'])
            self.assertFalse(outcome['passed'])
