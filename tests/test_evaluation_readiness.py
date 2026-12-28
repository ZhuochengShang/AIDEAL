"""Exercise the pre-provider boundary with real interpreters and no network."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import venv

import test_evaluation as readme
from workflow import evaluation
from workflow.evaluation_context import public_context
from workflow.evaluation_readiness import runtime_snapshot
from workflow.evaluation_readme import _ReadmePolicy
from workflow.evaluation_setup import bind_command


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.command = {'command': [sys.executable], 'artifacts': [__file__]}
        self.study = {'system_prompt': 'common', 'controller_sha256': {}, 'bank': {},
                      'config': {'common': {}, 'model': self.command, 'adapter': self.command}}

    def test_virtual_environment_link_survives_binding(self):
        home = self.root / 'venv'
        venv.EnvBuilder(with_pip=False, symlinks=True).create(home)
        self.command['command'] = ['venv/bin/python']
        bind_command(self.command, 'model', self.root, [])
        receipt = runtime_snapshot(self.study)['model']
        self.assertEqual(str(home / 'bin/python'), receipt['launcher'])
        self.assertEqual(str(home), receipt['interpreter']['prefix'])

    def test_declared_missing_import_tool_and_launcher_block(self):
        with self.assertRaisesRegex(ValueError, 'missing or non-executable'):
            bind_command({'command': ['does-not-exist-3491']}, 'model', self.root, [])
        with self.assertRaisesRegex(ValueError, 'missing adapter script'):
            bind_command({'command': [sys.executable, 'absent.py']}, 'model', self.root, [])
        with self.assertRaisesRegex(ValueError, 'required tool'):
            runtime_snapshot(self.study | {'config': self.study['config'] | {
                'adapter': dict(self.command, required_tools=['does-not-exist-3491'])}})
        self.command['required_imports'] = ['missing_package_for_aideal_3491']
        with self.assertRaisesRegex(ValueError, 'missing_package_for_aideal'):
            runtime_snapshot(self.study)

    def test_edited_import_and_wheel_records_change_worker_identity(self):
        module = self.root / 'sample_dep.py'
        module.write_text('__version__ = "1"\nvalue = 1')
        info = self.root / "sample_dep-1.dist-info"
        info.mkdir()
        record = info / 'RECORD'
        record.write_text("first")
        self.command["required_imports"] = ["sample_dep"]
        with patch.dict(os.environ, {'PYTHONPATH': str(self.root)}):
            old = runtime_snapshot(self.study)['checker']['interpreter']
            module.write_text('__version__ = "1"\nvalue = 2')
            updated = runtime_snapshot(self.study)['checker']['interpreter']
            self.assertEqual(old['imports'], updated['imports'])
            self.assertNotEqual(old['loaded_sha256'], updated['loaded_sha256'])
            record.write_text("second")
            replaced = runtime_snapshot(self.study)['checker']['interpreter']
            self.assertNotEqual(updated['inventory_sha256'], replaced['inventory_sha256'])

    def test_changed_backend_detected_without_recording_settings_or_secrets(self):
        with patch.dict(os.environ, {'KERAS_BACKEND': 'torch', 'GEMINI_API_KEY': 'private-123'}):
            old = runtime_snapshot(self.study)
            os.environ['GEMINI_API_KEY'] = 'private-456'
            self.assertEqual(old, runtime_snapshot(self.study))
            self.assertNotIn('private-123', str(old))
            os.environ['KERAS_BACKEND'] = 'tensorflow'
            self.assertNotEqual(old, runtime_snapshot(self.study))

    def test_sdk_probe_never_calls_provider(self):
        home = self.root / 'empty'
        venv.EnvBuilder(with_pip=False).create(home)
        self.command['command'] = [str(home / 'bin/python'), 'model_adapter.py']
        with patch.dict(os.environ, {'PYTHONPATH': ''}):
            with self.assertRaisesRegex(ValueError, 'google.genai'):
                runtime_snapshot(self.study)

    def test_mixed_checker_flags_and_overrides_block(self):
        cfg = self.study['config']
        del cfg['adapter']
        arms = cfg['conditions'] = {name: {'source': {'worktree': name}, 'adapter': self.command}
                                    for name in ('left', 'right')}
        arms['right']['adapter'] = dict(self.command, command=[sys.executable, '--skip'])
        with self.assertRaisesRegex(ValueError, 'share one checker'):
            runtime_snapshot(self.study)
        arms['right'].update(adapter=self.command, prompt='different')
        with self.assertRaisesRegex(ValueError, 'per-condition'):
            runtime_snapshot(self.study)

    def test_runtime_drift_blocks_provider_on_resume(self):
        fixture = readme.EvaluationTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        study = fixture.freeze()
        output = fixture.root / 'run'
        evaluation.run_evaluation(study, output, max_units=1)
        with patch('workflow.evaluation_runner.runtime_snapshot', return_value={}), \
                patch.object(evaluation, '_request_solution') as provider:
            with self.assertRaisesRegex(ValueError, 'Runtime changed'):
                evaluation.run_evaluation(study, output)
            provider.assert_not_called()

    def test_identical_public_prompt_in_both_protocols(self):
        path = self.root / 'guide.md'
        path.write_text('General advice.\n\n## Class.f\nUse f(x).')
        case = {'target_apis': ['lib.Class.f'], 'prompt': 'Call f'}
        arm = 'Original README'
        cfg = self.study['config']
        cfg.update(documents={arm: [str(path)]}, conditions={arm: {'documents': [str(path)]}},
                   common={'repair_context': 'distilled', 'temperature': 0, 'max_output_tokens': 100,
                           'documentation_max_characters': 23}, model={'name': 'synthetic'})
        policy = _ReadmePolicy(self.study | {'study_sha256': 'sample'})
        document = policy.prepare(arm, case, self.root, False)
        for i, prior in enumerate([None, {'code': 'f()', 'feedback': 'TypeError: missing x'}]):
            prompt, receipt = public_context(self.study, arm, case, prior)
            request, _ = policy.request(arm, case, prior, i, document)
            self.assertEqual(prompt, request['prompt'])
            self.assertIn('Class.f', receipt['documentation']['retrieval_terms'])
