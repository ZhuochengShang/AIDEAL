"""Offline launcher checks with a synthetic library and mocked model responses.

The original-document path, profile gate, source scan, scaffold rendering,
local Python execution, checkpoints, and reports use the real implementation.
"""
from contextlib import redirect_stdout
import importlib.util
import io
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'vendor/aideal_engine/src'))
spec = importlib.util.spec_from_file_location('original_micro_launcher', ROOT / 'scripts/run_original_micro.py')
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class OriginalMicroLauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='aideal-original-launcher-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.original = self.root / 'original'
        self.source = self.original / 'library'
        self.source.mkdir(parents=True)
        (self.original / 'configs').mkdir()
        (self.original / 'runtime').mkdir()
        (self.original / 'runtime/synthetic.jar').write_bytes(b'No Spark runtime is used in this Python test.')
        (self.source / 'example.py').write_text(
            'def f(x):\n    return x\n\ndef g(x):\n    return x + 1\n\ndef h(x):\n    return x + 2\n')
        (self.source / 'README.md').write_text(
            '# Original example library\n'
            'Call f(x) to return x, g(x) to add one, or h(x) to add two.\n')
        (self.original / 'scaffold.py').write_text(
            'import sys\n'
            f'sys.path.insert(0, {str(self.source)!r})\n'
            'from example import f, g, h\n'
            '# AIDEAL_DATA_BINDINGS\n# START\n# END\nprint("DONE")\n')
        profile = {
            'project': {'name': 'example', 'language': 'Python', 'description': 'Small integer operations.'},
            'domain': 'arithmetic', 'target_users': ['Python developers'],
            'use_cases': ['Add small integers'],
        }
        (self.original / 'configs/project_profile.yaml').write_text(yaml.safe_dump(profile))
        config = {
            'project': {'name': 'example', 'language': 'Python'},
            'codebase': {'source_globs': ['library/*.py']},
            'files': {'original_readme': 'library/README.md',
                      'project_profile': 'configs/project_profile.yaml'},
            'models': {'registry': {'original': {'provider': 'synthetic', 'model': 'original-model'}},
                       'roles': {'audience': 'original', 'author': 'original'}},
            'comprehension': {'execute': {
                'command': shlex.quote(sys.executable) + ' {test_file}',
                'scaffold': 'scaffold.py', 'region': ['# START', '# END'],
                'test_filename': 'Generated.py', 'work_dir': 'existing_execution',
                'max_fix_rounds': 4, 'success_marker': 'DONE',
                'spark_jars': 'runtime/*.jar', 'local_uris': False,
            }},
        }
        self.config = self.original / 'configs/aideal.yaml'
        self.config.write_text(yaml.safe_dump(config))
        self.manifest = self.original / 'manifest.json'
        self.manifest.write_text(json.dumps(['f', 'g', 'h']))
        self.library = {'base_config': str(self.config), 'manifest': str(self.manifest),
                        'source_link': {'name': 'library', 'target': str(self.source)}}
        self.destination = self.root / 'batch/example'
        self.model = 'synthetic-offline-model'
        self.original_files = {p: p.read_bytes() for p in self.original.rglob('*') if p.is_file()}
        # The launcher temporarily sets MPLCONFIGDIR. Restore the caller's environment.
        self.environment = patch.dict(os.environ, {'PYTHONDONTWRITEBYTECODE': '1'})
        self.environment.start()
        self.addCleanup(self.environment.stop)

    def assert_original_unchanged(self):
        current = {p: p.read_bytes() for p in self.original.rglob('*') if p.is_file()}
        self.assertEqual(self.original_files, current)

    def run_library(self, cfg, responses, sample=None):
        with redirect_stdout(io.StringIO()), \
             patch('aideal.llm.invoke_text', side_effect=responses) as provider:
            summary = launcher.run_library(cfg, self.destination, sample)
        result = json.loads((self.destination / 'result.json').read_text())
        return summary, result, provider

    def test_prepare_isolated_original_r0_and_rejects_changed_launch_settings(self):
        with patch('aideal.llm.invoke_text', side_effect=AssertionError('Preparation cannot call a model')):
            cfg, names = launcher.prepare(self.library, self.destination, self.model, 1)
            self.assertEqual(['f', 'g', 'h'], names)
            self.assertEqual(self.source, (self.destination / 'library').resolve())
            self.assertEqual(self.destination, cfg.root)
            self.assertEqual(0, cfg.comprehension['execute']['max_fix_rounds'])
            self.assertTrue(cfg.comprehension['execute']['stop_on_provider_error'])
            self.assertFalse(cfg.comprehension['class_context'])
            self.assertEqual([self.source / 'README.md'], cfg.original_readme_files)
            self.assertEqual(self.destination / 'logs/error_log.jsonl', cfg.error_log)
            saved = (self.destination / 'configs/aideal.yaml').read_bytes()
            same, _ = launcher.prepare(self.library, self.destination, self.model, 1)
            self.assertEqual(cfg.raw, same.raw)
            for model, sample in ((self.model + '-changed', 1), (self.model, 2)):
                with self.subTest(model=model, sample=sample):
                    with self.assertRaisesRegex(ValueError, 'Prepared input changed'):
                        launcher.prepare(self.library, self.destination, model, sample)
            self.assertEqual(saved, (self.destination / 'configs/aideal.yaml').read_bytes())
        self.assert_original_unchanged()

    def batch(self, stage, answers=(), *, specs=None, repairs=2):
        catalog = self.root / 'catalog.yaml'
        catalog.write_text(yaml.safe_dump(specs or {'example': self.library}))
        argv = ['run_original_micro', stage, '--catalog', str(catalog),
                '--output', str(self.destination.parent), '--repairs', str(repairs)]
        with patch.object(sys, 'argv', argv), redirect_stdout(io.StringIO()), \
             patch.dict(os.environ, {'GOOGLE_API_KEY': 'offline-test'}), \
             patch('aideal.llm.invoke_text', side_effect=answers) as provider:
            status = launcher.main()
        return status, provider

    def test_scan_precedes_task_selection_and_can_save_a_draft(self):
        config = yaml.safe_load(self.config.read_text())
        config.pop('models')
        config.pop('files')
        config.pop('comprehension')
        self.config.write_text(yaml.safe_dump(config))
        rc, provider = self.batch('--scan', specs={'example': {'base_config': str(self.config)}})
        self.assertEqual(2, rc)
        provider.assert_not_called()
        row = json.loads((self.destination.parent / 'scan.json').read_text())['example']
        self.assertEqual(['f', 'g', 'h'], row['apis'])
        self.assertIn('API_TEST_START', Path(row['draft']).read_text())
        self.assertFalse((self.destination / 'launch.json').exists())

    def test_scan_prepare_run_and_report_with_two_repairs_then_resume(self):
        root = self.destination.parent
        for stage in ('--scan', '--prepare'):
            rc, provider = self.batch(stage)
            self.assertEqual(0, rc)
            provider.assert_not_called()
        setup = json.loads((root / 'preparation.json').read_text())['example']
        self.assertEqual(('prepared', 'scaffold', 3),
                         (setup['status'], setup['worker_check'], setup['selected']))
        self.assertFalse((self.destination / 'result.json').exists())
        # A prior trial can inform development but cannot reveal its solution here.
        history = self.destination / 'logs/error_log.jsonl'
        history.parent.mkdir(exist_ok=True)
        history.write_text(json.dumps(dict(function='g', status='fixed', error='earlier trial',
                                           suggested_fix_code='private_solution')) + '\n')
        rc, provider = self.batch('--run', ['assert f(1) == 1', 'assert g(1) == 0, "current mistake"',
                                           'assert g(1) == 2', 'assert h(1) == 0',
                                           'assert h(1) == 2', 'assert h(1) == 3'])
        self.assertEqual((0, 6), (rc, provider.call_count))
        self.assertIn('current mistake', provider.call_args_list[2].args[-1])
        self.assertNotIn('private_solution', str(provider.call_args_list))
        report = root / 'analysis/analysis.json'
        row = json.loads(report.read_text())['rows'][0]
        self.assertEqual([1, 1, 1, 3], [row[k] for k in ('new_r0', 'new_r1', 'new_r2', 'accepted')])
        self.assertTrue((root / 'analysis/index.html').is_file())
        self.assertTrue((root / 'analysis/rounds.csv').is_file())
        before = (root / 'summary.json').read_bytes()
        self.assertEqual(0, self.batch('--prepare')[0])
        self.assertEqual(before, (root / 'summary.json').read_bytes())
        rc, provider = self.batch('--run')
        self.assertEqual(0, rc)
        provider.assert_not_called()
        self.assertEqual(row, json.loads(report.read_text())['rows'][0])
        self.assert_original_unchanged()

    def test_blocked_library_has_no_score_and_does_not_prevent_other_libraries(self):
        specs = {'absent': {'blocked': 'Worker unavailable'}, 'example': self.library}
        rc, provider = self.batch('--run', ['assert f(1)==1', 'assert g(1)==2', 'assert h(1)==3'],
                                  specs=specs, repairs=0)
        self.assertEqual((2, 3), (rc, provider.call_count))
        rows = json.loads((self.destination.parent / 'analysis/analysis.json').read_text())['rows']
        self.assertIsNone(rows[0]['final_percent'])
        self.assertEqual(100, rows[1]['final_percent'])
        self.assertNotIn('new_r1', rows[1])

    def test_empty_selection_blocks_before_the_first_request(self):
        config = yaml.safe_load(self.config.read_text())
        config['comprehension']['execute']['exclude'] = ['f', 'g', 'h']
        self.config.write_text(yaml.safe_dump(config))
        for stage in ('--prepare', '--run'):
            rc, provider = self.batch(stage)
            self.assertEqual(2, rc)
            provider.assert_not_called()
        self.assertFalse((self.destination / 'result.json').exists())
        row = json.loads((self.destination.parent / 'summary.json').read_text())['example']
        self.assertEqual('blocked_inputs', row['stage'])

    def test_missing_input_blocks_safely_even_when_prior_results_exist(self):
        cfg, _ = launcher.prepare(self.library, self.destination, self.model, 1)
        saved = self.destination / 'result.json'
        saved.write_text('{"old":true}')
        cfg.comprehension['execute']['sample_data'] = {'input_file':'missing.txt'}
        summary, result, provider = self.run_library(cfg, [], 1)
        provider.assert_not_called()
        self.assertEqual('blocked', summary['status'])
        self.assertEqual('blocked_inputs', summary['stage'])
        self.assertIn('missing.txt', summary['reason'])
        self.assertEqual({'old': True}, result)
        blocked = json.loads((self.destination / 'setup_blocked.json').read_text())
        self.assertIsNone(blocked['score'])

    def test_build_and_scaffold_failures_are_unscored_and_protect_old_results(self):
        cfg, _ = launcher.prepare(self.library, self.destination, self.model, 1)
        saved = self.destination / 'result.json'
        saved.write_text('{"old":true}')
        for change in ({'scaffold': 'absent.py'}, {'command': ''},
                       {'command': '/no/such/python {test_file}'},
                       {'build': '/no/such/tool'}, {'build': '/usr/bin/false'},
                       {'jars': 'no-jars/*.jar'}, {'uberjar': 'no-assembly.jar'},
                       {'spark_jars': 'no-spark/*.jar'}):
            with self.subTest(change=change), patch.dict(cfg.comprehension['execute'], change):
                summary, prior, provider = self.run_library(cfg, [], 1)
                provider.assert_not_called()
                self.assertEqual('blocked_setup', summary['stage'])
                self.assertEqual({'old': True}, prior)
                report = json.loads((self.destination / 'setup_blocked.json').read_text())
                self.assertIsNone(report['score'])
                self.assertIsNone(report['score_with_infra'])
                self.assertEqual(0, report['run']['attempted_api_count'])
                self.assertFalse(report['run']['complete'])

    def test_offline_preparation_probes_dependencies_and_does_not_start_any_api(self):
        raw = yaml.safe_load(self.config.read_text())
        raw['comprehension']['execute']['required_tools_by_api'] = {'f': ['missing_demo_tool']}
        self.config.write_text(yaml.safe_dump(raw))
        catalog = self.root / 'catalog.yaml'
        catalog.write_text(yaml.safe_dump({'example': self.library}))
        with patch.object(sys, 'argv', ['run_original_micro', '--prepare', '--catalog', str(catalog),
                                       '--output', str(self.destination.parent)]), redirect_stdout(io.StringIO()), \
             patch('aideal.llm.invoke_text') as provider:
            self.assertEqual(2, launcher.main())
        provider.assert_not_called()
        summary = json.loads((self.destination.parent / 'summary.json').read_text())['example']
        self.assertEqual('blocked_dependencies', summary['stage'])
        self.assertIn('missing_demo_tool', summary['reason'])
        self.assertFalse((self.destination / 'result.json').exists())

    def test_output_representation_can_differ_from_spark_inputs(self):
        from aideal.doc_check_inputs import _execute_sample_data
        cfg, _ = launcher.prepare(self.library, self.destination, self.model, 1)
        ex = cfg.comprehension['execute']
        ex.update(local_uris=True, sample_data={'fixture': str(self.source / 'README.md')})
        original, _, _ = _execute_sample_data(cfg, ex)
        self.assertTrue(original['output_dir'].startswith('file://'))
        ex['output_dir_format'] = 'path'
        resolved, _, _ = _execute_sample_data(cfg, ex)
        self.assertEqual(original['fixture'], resolved['fixture'])
        self.assertTrue(resolved['fixture'].startswith('file://'))
        self.assertTrue(Path(resolved['output_dir']).is_absolute())
        ex['output_dir_format'] = 'invalid'
        with self.assertRaisesRegex(ValueError, 'output_dir_format'):
            _execute_sample_data(cfg, ex)

    def test_native_result_replays_only_the_failed_program_then_resumes_without_work(self):
        spec = importlib.util.spec_from_file_location('saved_replay', ROOT / 'scripts/rescore_native_programs.py')
        replay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(replay)
        cfg, _ = launcher.prepare(self.library, self.destination, self.model, None)
        _, _, provider = self.run_library(cfg, ['assert f(1) == 1', 'assert g(1) == 3', 'assert h(1) == 3'])
        self.assertEqual(3, provider.call_count)
        source = self.destination / 'result.json'
        original = source.read_bytes()
        review = self.root / 'review'
        with patch('aideal.llm.invoke_text', side_effect=AssertionError('unexpected LLM call')):
            result = replay.run_bank(source, review, failed_only=True)
            self.assertEqual(['g'], list(result['details']))
            self.assertEqual('fail', result['details']['g']['status'])
            self.assertIsNone(result['score_with_infra'])
            with patch('aideal.execution.run_command', side_effect=AssertionError('already replayed')):
                self.assertEqual(result, replay.run_bank(source, review, failed_only=True))
        self.assertEqual(original, source.read_bytes())

    def test_r0_runs_once_and_resume_reuses_a_completed_failure(self):
        cfg, _ = launcher.prepare(self.library, self.destination, self.model, 1)
        summary, result, provider = self.run_library(cfg, ['raise ValueError("deliberate R0 failure")'], 1)
        self.assertEqual(1, provider.call_count)
        self.assertEqual('completed', summary['status'])
        self.assertEqual(0, summary['passes'])
        self.assertEqual(0, result['run']['max_fix_rounds'])
        self.assertEqual(1, len(result['metrics']))
        metric = next(iter(result['metrics'].values()))
        self.assertEqual(('fail', 1), (metric['status'], metric['attempts']))
        checkpoint = Path(result['run']['checkpoint'])
        before = checkpoint.read_bytes()
        summary, resumed, provider = self.run_library(cfg, [AssertionError('Finished R0 unit must not regenerate')], 1)
        self.assertEqual(0, provider.call_count)
        self.assertEqual('completed', summary['status'])
        self.assertEqual(1, resumed['run']['resumed_apis'])
        self.assertEqual(before, checkpoint.read_bytes())
        self.assertTrue((self.destination / 'REPORT.md').is_file())
        self.assert_original_unchanged()

    def test_provider_outage_is_incomplete_then_resumes_without_replacing_evidence(self):
        cfg, _ = launcher.prepare(self.library, self.destination, self.model, None)
        summary, result, provider = self.run_library(cfg, ['assert f(1) == 1', RuntimeError('offline provider outage')])
        self.assertEqual((2, 'incomplete', 1), (provider.call_count, summary['status'], summary['provider_errors']))
        self.assertEqual((3, 2), (summary['selected'], summary['recorded']))
        self.assertEqual({'f', 'g'}, set(result['metrics']))
        failed_dir = Path(result['metrics']['g']['attempt_evidence'][0])
        request = json.loads((failed_dir / 'request.json').read_text())
        self.assertEqual(provider.call_args.args[1:], (request['system'], request['user']))
        self.assertIn('Original example library', request['user'])
        earlier = {p: p.read_bytes() for p in (self.destination / 'execution').glob('run_*/attempt_*/*')
                   if p.is_file()}
        summary, resumed, provider = self.run_library(cfg, ['assert g(1) == 2', 'assert h(1) == 3'])
        self.assertEqual((2, 'completed', 3), (provider.call_count, summary['status'], summary['passes']))
        self.assertEqual(1, resumed['run']['resumed_apis'])
        self.assertEqual('attempt_0002', Path(resumed['metrics']['g']['attempt_evidence'][0]).name)
        for path, contents in earlier.items():
            self.assertEqual(contents, path.read_bytes())
        rows = [json.loads(line) for line in Path(resumed['run']['checkpoint']).read_text().splitlines()]
        self.assertEqual(['f', 'g', 'g', 'h'], [row['name'] for row in rows])
        self.assert_original_unchanged()


if __name__ == '__main__':
    unittest.main()
