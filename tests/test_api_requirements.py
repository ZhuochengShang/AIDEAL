"""Offline dependency checks with the native Python launcher and synthetic API bank."""
import hashlib
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'vendor/aideal_engine/src'))
from aideal.config import load_config
from aideal.doc_check_execution import _comprehension_execute
from aideal.readme_agent import ApiEntry

spec = importlib.util.spec_from_file_location('launcher_fixture', ROOT / 'tests/test_original_micro_launcher.py')
fixture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)


class ApiRequirementsTests(unittest.TestCase):
    def setUp(self):
        bank = fixture.OriginalMicroLauncherTests()
        bank.setUp()
        self.addCleanup(bank.doCleanups)
        self.cfg = load_config(bank.config)
        self.ex = self.cfg.comprehension['execute']
        self.ex.update(command=f'env PATH=/nowhere "{sys.executable}" "{{test_file}}"',
                       required_tools_by_api={'g': ['missing_test_tool']})

    def evaluate(self, names=('f', 'g'), sample=0):
        entries = [ApiEntry(name, '', '', 'Use an integer.') for name in names]
        with patch('aideal.llm.invoke_text', return_value='assert f(2) == 2') as model:
            report = _comprehension_execute(self.cfg, entries, sample, 42, 'original', max_fix_rounds=0)
        if report.get('status') == 'blocked_dependencies':
            model.assert_not_called()
            self.assertIsNone(report['score'])
            self.assertEqual(0, report['run']['attempted_api_count'])
        return report

    def test_missing_tool_blocks_batch_before_automatic_preamble(self):
        self.ex['preamble'] = 'auto'
        with patch('aideal.doc_check_execution._resolve_preamble') as build:
            report = self.evaluate()
        build.assert_not_called()
        self.assertEqual('blocked_dependencies', report['status'])
        self.assertIn('Missing executable missing_test_tool', report['details']['error'])

    def test_selection_matches_execution_without_changing_manifest(self):
        for scope, sample in [({'include': ['f']}, 0), ({'exclude': ['g']}, 0), ({}, 1)]:
            with self.subTest(scope=scope), patch.dict(self.ex, scope):
                report = self.evaluate(sample=sample)
                self.assertTrue(report['passed'])
                self.assertEqual(['f'], list(report['metrics']))
                self.assertEqual(hashlib.sha256(b'f\ng').hexdigest(), report['run']['manifest_sha256'])

    def test_valid_omitted_target_on_resume_and_global_requirement(self):
        self.ex['required_tools_by_api']['f'] = [sys.executable]
        self.assertTrue(self.evaluate(['f'])['passed'])
        self.ex['required_tools'] = ['global_test_tool']
        report = self.evaluate(['f'])
        self.assertIn('Missing executable global_test_tool', report['details']['error'])

    def test_same_method_name_different_owner(self):
        names = ['python:demo.A.run', 'python:demo.B.run']
        self.ex['required_tools_by_api'] = {names[1]: ['missing_test_tool']}
        self.ex['include'] = [names[1]]
        self.assertEqual('blocked_dependencies', self.evaluate(names)['status'])
        self.ex['include'] = [names[0]]
        # Stop at the preamble boundary before qualified source bindings are needed.
        with patch('aideal.doc_check_execution._resolve_preamble', side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                self.evaluate(names)

    def test_bad_declarations_and_unknown_ids_block_before_generation(self):
        for bad in (None, [], {'g': 'tool'}, {'f': []}, {'f': [' ']}, {'typo': ['tool']}):
            with self.subTest(declaration=bad):
                self.ex['required_tools_by_api'] = bad
                report = self.evaluate()
                self.assertEqual('blocked_dependencies', report['status'])
                self.assertIn('required_tools_by_api', report['details']['error'])
