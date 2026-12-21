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
from aideal.doc_check_execution import _comprehension_execute, inspect_launcher, prepare_environment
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

    def test_reject_empty_manifest_even_for_a_generated_document(self):
        import json
        from aideal.doc_check_sources import _load_manifest
        path = self.cfg.root / 'bank.json'
        with patch('aideal.doc_check_sources.public_api_surface') as discovery:
            for entries in ([], {'apis': []}, [' '], {}):
                path.write_text(json.dumps(entries))
                with self.subTest(entries=entries), self.assertRaisesRegex(ValueError, 'non-empty'):
                    _load_manifest(self.cfg, str(path))
        discovery.assert_not_called()

    def test_empty_filters_and_private_targets_do_not_generate_or_score(self):
        (self.cfg.root / 'library/example.py').write_text('def f(x): return x\ndef _hidden(): pass\n')
        for options, names in (({'include': []}, ['f']), ({'entrypoint_classes': ['NoMatch']}, ['f']),
                               ({'entrypoint_classes': ['NoMatch'], 'include': ['f']}, ['f']),
                               ({}, ['_hidden']), ({}, ['absent'])):
            with self.subTest(options=options, names=names), patch.dict(self.ex, options), \
                    patch('aideal.llm.invoke_text') as model:
                result = _comprehension_execute(self.cfg, [ApiEntry(n, '', '', '') for n in names],
                                                0, 42, 'aideal', max_fix_rounds=0)
                self.assertEqual('blocked_inputs', result['status'])
                self.assertIsNone(result['score'])
                self.assertEqual(0, result['run']['attempted_api_count'])
                model.assert_not_called()

    def test_owner_filter_uses_real_extension_and_intersects_include(self):
        from aideal.doc_check_execution import _execution_targets
        for suffix in ('.java', '.scala', '.py'):
            rows = [dict(name='f', file='library/Owner'+suffix, visibility='public'),
                    dict(name='h', file='library/Owner'+suffix, visibility='non-public')]
            ex = {'entrypoint_classes': ['Owner'], 'include': ['f','g','h']}
            with patch('aideal.doc_check_execution.public_api_details', return_value=rows):
                actual = _execution_targets(self.cfg, ex, [ApiEntry(n, '', '', '') for n in 'fgh'], 0, 42)
                self.assertEqual(['f'], [e.name for e in actual])

    def test_access_review_requires_public_route_and_available_input(self):
        row = dict(status='eligible', route='public_factory', inputs=['data_file'],
                   evidence='Owner.open returned an instance in the control.')
        data = self.cfg.root / 'available.txt'
        data.write_text('test fixture')
        self.ex.update(sample_data={'data_file': data.name})
        for review in ({}, None, {'f':dict(row, status='blocked')},
                       {'f':dict(row, status='excluded')}, {'f':dict(row, route='private')},
                       {'f':dict(row, evidence='')}, {'f':dict(row, inputs=['unknown'])},
                       {'f':dict(row, inputs=['output_dir'])}, {'f':dict(row, inputs=None)}):
            with self.subTest(review=review), patch.dict(self.ex, api_eligibility=review), \
                    patch('aideal.doc_check_execution._resolve_preamble') as build:
                result = self.evaluate(['f'])
                self.assertEqual('blocked_inputs', result['status'])
                self.assertIsNone(result['score'])
                self.assertEqual(0, result['run']['attempted_api_count'])
                build.assert_not_called()
        self.ex['api_eligibility'] = {'f':row, 'g':{'status':'blocked', 'evidence':'missing data'}}
        self.assertTrue(self.evaluate(['f'])['passed'])
        row['inputs'] = []
        self.assertTrue(self.evaluate(['f'])['passed'])

    def test_remote_paths_and_outputs_are_not_verified_inputs(self):
        from aideal.doc_check_execution import _check_api_access
        self.ex['api_eligibility'] = {'f':dict(status='eligible', route='public_fixture',
                                                  evidence='external review', inputs=['item'])}
        for bindings, item in [([], 's3://demo/unverified'), (['item'], '/tmp/out')]:
            self.ex['output_bindings'] = bindings
            self.assertIn('unverified local input item',
                          _check_api_access(self.cfg, self.ex, ['f'], {'item':item})[0])

    def test_missing_tool_blocks_batch_before_automatic_preamble(self):
        self.ex['preamble'] = 'auto'
        with patch('aideal.doc_check_execution._resolve_preamble') as build:
            report = self.evaluate()
        build.assert_not_called()
        self.assertEqual('blocked_dependencies', report['status'])
        self.assertIn('Missing executable missing_test_tool', report['details']['error'])

    def test_scan_is_static_and_checks_worker_behind_env_and_build_steps(self):
        self.ex.update(build='never-build', preamble='auto')
        with patch('subprocess.Popen', side_effect=AssertionError('scan started a process')), \
             patch('aideal.llm.invoke_text', side_effect=AssertionError('scan used a model')):
            report = inspect_launcher(self.cfg)
            self.assertEqual('checked', report['status'])
            self.assertEqual(sys.executable, report['launcher'])
            with patch.dict(self.ex, command=f'env -u PYTHONPATH -u PYTHONHOME OMP_NUM_THREADS=1 "{sys.executable}" {{test_file}}'):
                self.assertEqual(sys.executable, inspect_launcher(self.cfg)['launcher'])
            self.assertEqual(['# START', '# END'], report['region'])
            for cmd in ('missing_aideal_worker {test_file}', 'env PATH=/nowhere python {test_file}',
                        'mkdir -p {work}/classes && missing_aideal_java {test_file}'):
                with self.subTest(command=cmd), patch.dict(self.ex, command=cmd):
                    blocked = inspect_launcher(self.cfg)
                    self.assertEqual('blocked_setup', blocked['status'])
                    self.assertIn('launcher', blocked['issues'][0])

    def test_invalid_regions_and_missing_launcher_stop_before_any_model_or_probe(self):
        for change in ({'region': ['# END', '# START']}, {'region': ['# START', '# absent']},
                       {'region': []}, {'command': 'no_such_aideal_worker {test_file}'},
                       {'test_filename': '../escaped.py'}):
            with self.subTest(change=change), patch.dict(self.ex, change), \
                 patch('aideal.llm.invoke_text') as model, patch('subprocess.Popen') as worker:
                report = self.evaluate(['f'])
                self.assertEqual('blocked_setup', report['status'])
                self.assertIsNone(report['score'])
                model.assert_not_called()
                worker.assert_not_called()

    def test_worker_catches_undeclared_scaffold_import_and_never_calls_auto_preamble(self):
        self.ex.update(preamble='auto', io_hints='auto')
        scaffold = self.cfg.root / self.ex['scaffold']
        scaffold.write_text('import missing_aideal_scaffold_module\n' + scaffold.read_text())
        with patch('aideal.doc_check_execution._resolve_preamble') as preamble, \
             patch('aideal.llm.invoke_text') as model:
            report = self.evaluate(['f'])
        self.assertEqual('blocked_setup', report['status'])
        self.assertIn('missing_aideal_scaffold_module', report['details']['error'])
        self.assertEqual(0, report['run']['attempted_api_count'])
        self.assertIsNone(report['score'])
        model.assert_not_called()
        preamble.assert_not_called()

    def test_probe_and_real_attempt_render_top_level_fixture_and_preamble(self):
        sample = self.cfg.root / 'quoted "file".txt'
        sample.write_text('example')
        self.ex.update(sample_data={'input_file': sample.name},
                       preamble='from pathlib import Path\nassert Path(input_file).read_text() == "example"\n'
                                'Path(output_dir, "isolated.txt").write_text("ready")')
        report = self.evaluate(['f'])
        self.assertTrue(report['passed'], report)
        evidence = Path(report['metrics']['f']['attempt_evidence'][0])
        self.assertEqual('ready', (evidence / 'output/isolated.txt').read_text())
        self.assertFalse(list((self.cfg.root / self.ex['work_dir']).glob('preflight-*')))

    def test_adapter_import_probe_avoids_creating_fake_task_evidence(self):
        adapter = self.cfg.root / 'adapter.py'
        adapter.write_text('raise AssertionError("Only invoke on genuine attempts")')
        (self.cfg.root / 'adapter_support.py').write_text('VALUE = 42')
        (self.cfg.root / self.ex['scaffold']).write_text(
            'from adapter_support import VALUE\nif __name__ == "__main__":\n'
            '    raise AssertionError("No task metadata")\n    # START\n    # END\n')
        self.ex.update(command=f'"{sys.executable}" "{adapter}" "{{test_file}}"')
        setup = prepare_environment(self.cfg, [ApiEntry('f', '', '', '')], 0, 42, 'original')
        self.assertEqual('adapter_imports', setup['python_probe'])
        self.assertFalse(list(self.cfg.root.rglob('requested_target.json')))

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

    @patch('aideal.doc_check_execution.public_api_surface',
           return_value={'python:demo.A.run', 'python:demo.B.run'})
    def test_same_method_name_different_owner(self, surface):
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
