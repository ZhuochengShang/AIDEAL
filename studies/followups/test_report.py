from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import audit, paired, regenerate, rdpro


class PairedReports(unittest.TestCase):
    def test_regeneration_is_fresh_and_reuses_only_verified_answers(self):
        with tempfile.TemporaryDirectory() as home:
            parent = Path(home)
            row = dict(task='fixed', kind='micro', request={'model':paired.MODEL, 'prompt':'public'},
                       initial=dict(checked=True,passed=False,code='previous'), repairs=[])
            def generate(query, folder):
                self.assertEqual(query, row['request'])
                (folder/'dispatched').touch()
                return dict(code='new', finish_reason='STOP', model_version=paired.MODEL,
                            model_seconds=1.0, usage=dict(input_tokens=5,output_tokens=1))
            def check(study, task, code, folder):
                return dict(passed=True,public_feedback='',status='pass')
            root = {'study':parent,'output':parent}
            with patch.object(rdpro,'check',check):
                result = regenerate.run(root, [row], generate)
            fresh = result[0]['branches']['regenerate']
            self.assertEqual(len(fresh),1)
            self.assertEqual(result,regenerate.run(root,[row], None))
            f = parent/'case-001/regenerate-1'
            self.assertEqual(audit.one(f,row['request'],fresh[0]),fresh[0])
            with self.assertRaises(ValueError):
                audit.one(f,row['request'],dict(fresh[0],passed=False))
            with self.assertRaises(ValueError):
                audit.one(f,{'model':'changed'},fresh[0])

    def test_pair_counts_use_one_unit_per_case(self):
        self.assertEqual(audit.wins([1,0,1,0],[0,1,1,0]),
                         {'both':1,'left_only':1,'right_only':1,'neither':1})
