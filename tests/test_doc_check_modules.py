"""Offline compatibility/parity checks for the native documentation-check split.

Only synthetic files and mocked providers/processes are used. These tests are
self-contained: archived source is not needed to run the regression suite.
"""
from contextlib import ExitStack, redirect_stderr
import inspect
import io
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'vendor/aideal_engine/src'))
from aideal import doc_checks, doc_check_execution, doc_check_provenance
from aideal.config import load_config
from aideal.readme_agent import ApiEntry


HELPERS = (
    '_sha256_files', '_comprehension_fingerprint_components', '_checkpoint_row_reusable',
    'form_check', '_load_manifest', '_shared_doc_text', '_markdown_chunks',
    '_relevant_original_texts', '_relevant_doc_inventory',
    '_comprehension_inventory', '_build_catalogue_context', '_resolve_class_context',
    'comprehension_check', '_fill_scaffold', '_strip_fences', '_kind_of',
    '_validate_sample_data', '_discover_fixtures', '_base_type', '_consumed_type_counts',
    '_useful_readers', '_drop_unconsumed_lines', '_resolve_preamble', '_resolve_io_hints',
    '_execute_sample_data', '_classify_error_py', '_classify_error_java', '_classify_error',
    '_owner_map', '_receiver_hint', '_codebase_frames', '_comprehension_execute',
    '_normalize', 'completeness_check', 'puzzle_check',
)


class DocCheckModuleTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='aideal-doc-check-parity-')
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        (self.root / 'configs').mkdir()
        (self.root / 'docs').mkdir()
        (self.root / 'runtime').mkdir()
        (self.root / 'runtime/synthetic.jar').write_bytes(b'not an executable library')
        (self.root / 'source.py').write_text('def f(x):\n    return x\n')
        (self.root / 'README.md').write_text('# Library\nUse `f(1)`.\n')
        (self.root / 'docs/LLM_readme.md').write_text(
            '## API Test: `f`\n### Goal\nReturn the input.\n'
            '### Prompt Snippet\nCall `f(1)`.\n')
        (self.root / 'scaffold.py').write_text('# AIDEAL_DATA_BINDINGS\n# START\n# END\n')
        config = {
            'project': {'name': 'synthetic', 'language': 'Python'},
            'codebase': {'source_globs': ['source.py']},
            'files': {'original_readme': 'README.md'},
            'models': {
                'registry': {'fake': {'provider': 'synthetic', 'model': 'no-provider'}},
                'roles': {'audience': 'fake', 'author': 'fake'},
            },
            'checks': {'required_sections': ['Goal', 'Prompt Snippet']},
            'comprehension': {'execute': {
                'command': f'"{sys.executable}" {{test_file}}', 'scaffold': 'scaffold.py',
                'region': ['# START', '# END'], 'work_dir': 'work',
                'test_filename': 'Generated.py', 'success_marker': 'DONE',
                'spark_jars': 'runtime/*.jar', 'max_fix_rounds': 1,
                'output_dir': str(self.root / 'output'), 'local_uris': False,
            }},
            'puzzle': {'command': 'synthetic --docs {api_doc} {runner_args}',
                       'runner_args': ['--name', 'two words']},
        }
        path = self.root / 'configs/aideal.yaml'
        path.write_text(yaml.safe_dump(config))
        self.cfg = load_config(path)
        # These tests count audience attempts only. Worker setup is exercised
        # with the real interpreter and fixtures in test_api_requirements.py.
        probe = patch.object(doc_check_execution, '_probe_python_scaffold', return_value='scaffold')
        probe.start()
        self.addCleanup(probe.stop)

    def helper_result(self, name, *args, **kwargs):
        return getattr(doc_checks, name)(*args, **kwargs)

    def test_facade_keeps_shared_helpers_and_entrypoint_signature(self):
        for name in HELPERS:
            with self.subTest(name=name):
                self.assertTrue(callable(getattr(doc_checks, name)))
        self.assertEqual('raster_tif', doc_checks._FIXTURE_TYPES['.tif'])
        self.assertEqual({'.tif', '.tiff'}, doc_checks._SUFFIXES_FOR_TYPE['raster_tif'])
        self.assertIs(doc_checks._comprehension_execute, doc_check_execution._comprehension_execute)
        parameters = inspect.signature(doc_checks.comprehension_check).parameters
        self.assertEqual(['cfg', 'sample', 'seed', 'doc_source', 'execute', 'show_code', 'api',
                          'class_context', 'rerun_failed', 'max_fix_rounds', 'resume',
                          'timeout_s', 'full_doc', 'doc_scope', 'manifest'], list(parameters))
        self.assertIsNone(parameters['max_fix_rounds'].default)
        self.assertIs(parameters['resume'].default, False)

    def test_markdown_manifest_and_inventory_preserve_document_exposure(self):
        text = '# Intro\ntext\n## Call\n```python\n# not a heading\nf(1)\n```\n## End\ntail'
        chunks = self.helper_result('_markdown_chunks', text)
        self.assertEqual(3, len(chunks))
        self.assertIn('# not a heading', chunks[1])
        self.assertEqual(['f'], [entry.name for entry in self.helper_result('_comprehension_inventory', self.cfg, 'aideal')[0]])
        full, shared, error = self.helper_result('_comprehension_inventory', self.cfg, 'original', manifest=['f'], full_doc=True)
        self.assertIsNone(error)
        self.assertEqual('', full[0].body)
        self.assertIn('Use `f(1)`', shared)
        self.assertTrue(self.helper_result('form_check', self.cfg)['passed'])
        manifest = self.root / 'manifest.json'
        manifest.write_text(json.dumps(['f', 'f']))
        self.assertEqual(['f'], self.helper_result('_load_manifest', self.cfg, 'manifest.json'))
        manifest.write_text(json.dumps(['not_public']))
        with self.assertRaisesRegex(ValueError, 'outside the configured public surface'):
            doc_checks._load_manifest(self.cfg, 'manifest.json')
        self.assertEqual('===== README.md =====\n# Library\nUse `f(1)`.',
                         self.helper_result('_relevant_original_texts', self.cfg, ['f'], 80)['f'])
        self.assertTrue(self.helper_result('completeness_check', self.cfg)['passed'])

    def test_scaffolds_fixtures_and_receiver_hints_preserve_contract(self):
        scaffold = 'def run():\n    # START\n    old()\n    # END\n    path="{{PATH}}"'
        rendered = self.helper_result('_fill_scaffold', scaffold, 'f()\nprint(1)', ['# START', '# END'], {'PATH': '/x'})
        self.assertIn('    f()\n    print(1)', rendered)
        self.assertNotIn('old()', rendered)
        self.assertIn('path="/x"', rendered)
        self.assertEqual('f()', self.helper_result('_strip_fences', '```python\nimport x\nf()\n```', strip_imports=True))
        fixtures = self.root / 'fixtures'
        fixtures.mkdir()
        raster = fixtures / 'a.tif'
        raster.write_bytes(b'synthetic fixture')
        self.assertEqual(str(raster), self.helper_result('_discover_fixtures', self.cfg, {})['raster_tif'])
        self.assertTrue(self.helper_result('_validate_sample_data', {'vector_shapefile': str(raster)}))
        data, description, warnings = self.helper_result('_execute_sample_data', self.cfg, {'local_uris': False})
        self.assertEqual([], warnings)
        self.assertEqual(str(raster), data['raster_tif'])
        self.assertIn('output_dir', description)
        self.assertIn('STATIC method', self.helper_result('_receiver_hint', 'f', {'f': ('Factory', 'static')}))
        self.assertEqual('RDD', self.helper_result('_base_type', 'pkg.RDD[Tile[Int]]'))
        self.assertEqual('val keep: RDD[Int] = f()', self.helper_result('_drop_unconsumed_lines',
            'val keep: RDD[Int] = f()\nval drop: Unknown = g()', {'RDD': 1}))
        self.assertEqual('literal', self.helper_result('_resolve_preamble', self.cfg, {'preamble': ' literal '}, {}))
        self.assertEqual('hint', self.helper_result('_resolve_io_hints', self.cfg, {'io_hints': ' hint '}, {}))

    def test_error_categories_and_source_frames_keep_exact_results(self):
        cases = [
            ('SyntaxError: invalid syntax', 1, 'python', 'compile'),
            ('ModuleNotFoundError: missing', 1, 'python', 'dependency-unverified'),
            ('ImportError: cannot import name bad', 1, 'python', 'api-import'),
            ('Source.java:9: error: cannot find symbol', 1, 'java', 'compile'),
            ('java.lang.NoClassDefFoundError: absent/Thing', 1, 'java', 'dependency-unverified'),
            ('Source.scala:2: error: not found', 1, 'scala', 'compile'),
            ('__ERR__ wrong\n at app.call(Source.scala:7)', 1, 'scala', 'runtime'),
            ('partial', 124, 'python', 'timeout'),
        ]
        for text, code, language, expected in cases:
            with self.subTest(language=language, text=text):
                self.assertEqual(expected, self.helper_result('_classify_error', text, code, '__ERR__', language)[0])
        self.assertEqual(['src/Source.scala:7', 'source.py:3'], self.helper_result('_codebase_frames',
            'at app.call(Source.scala:7)\nat app.call(Source.scala:7)\nFile "/tmp/source.py", line 3',
            {'Source.scala': 'src/Source.scala', 'source.py': 'source.py'}))
        self.assertTrue(self.helper_result('_checkpoint_row_reusable', {'experiment_fingerprint': 'x', 'status': 'pass'}, 'x'))
        self.assertFalse(self.helper_result('_checkpoint_row_reusable', {'experiment_fingerprint': 'x', 'error_category': 'llm-error'}, 'x'))

    def test_diagnostics_preserve_qualified_errors_and_compiler_details(self):
        error = "sedonadb._lib.SedonaError: Invalid function 'bad'"
        self.assertEqual(('runtime', error, ''),
                         doc_checks._classify_error('warning\n' + error, 1, '', 'python'))
        for code, signal in [(-11, 'SIGSEGV'), (-6, 'SIGABRT')]:
            self.assertIn(signal, doc_checks._classify_error('warning', code, '', 'python')[1])
        for lang in ('java', 'scala'):
            file = '/tmp/' + 'a/' * 160 + 'ApiTest.' + lang
            text = f'{file}:2: error: cannot find symbol\n  api.x()\n  ^\n  symbol: method x()'
            category, reason, location = doc_checks._classify_error(text, 1, '', lang)
            self.assertEqual(('compile', file + ':2'), (category, location))
            self.assertIn('cannot find symbol', reason)
            self.assertIn('symbol: method x()', reason)

    def fingerprint_arguments(self):
        return dict(ex=self.cfg.comprehension['execute'], doc_source='aideal', doc_scope='entry',
                    max_fix_rounds=1, manifest_sha256='manifest', document_sha256='document',
                    scaffold_file=self.root / 'scaffold.py', sample_data={'output_dir': str(self.root / 'output')},
                    class_context=False, timeout=20)

    def test_fingerprint_keeps_inputs_and_tracks_all_split_implementation_files(self):
        arguments = self.fingerprint_arguments()
        before = doc_checks._comprehension_fingerprint_components(self.cfg, **arguments)
        self.assertEqual('document', before['document_sha256'])
        self.assertEqual('manifest', before['manifest_sha256'])
        self.assertEqual(1, before['source']['file_count'])
        self.assertEqual(0, before['fixtures']['file_count'])  # Output contents are not fixture inputs.
        captured = []
        real_hash = doc_check_provenance._sha256_files
        def capture(paths, root=None):
            captured.extend(paths)
            return real_hash(paths, root)
        with patch.object(doc_check_provenance, '_sha256_files', side_effect=capture):
            doc_checks._comprehension_fingerprint_components(self.cfg, **arguments)
        engine_directory = Path(doc_checks.__file__).parent
        expected = {p.name for pattern in ('doc_check_*.py', 'readme_*.py', 'api_*.py')
                    for p in engine_directory.glob(pattern)}
        expected.add('scaffold_generation.py')
        self.assertTrue(expected <= {p.name for p in captured})
        self.assertTrue(all((engine_directory / name).is_file() for name in expected))
        # Hash a temporary relocated package, then edit just a moved module.
        copied = self.root / 'copied_engine'
        copied.mkdir()
        for path in captured:
            if path.is_file() and path.parent == Path(doc_checks.__file__).parent:
                shutil.copy2(path, copied / path.name)
        with patch.object(doc_check_provenance, '__file__', str(copied / 'doc_check_provenance.py')):
            first = doc_checks._comprehension_fingerprint_components(self.cfg, **arguments)
            changed = copied / 'doc_check_inputs.py'
            changed.write_text(changed.read_text() + '\n# synthetic implementation change\n')
            second = doc_checks._comprehension_fingerprint_components(self.cfg, **arguments)
        self.assertNotEqual(first['engine']['sha256'], second['engine']['sha256'])

    def test_native_check_requires_an_observation_for_the_right_target(self):
        from aideal.native_execution_contract import native_witness_issue
        name = 'python:example.skip'
        marker = 'VALUE ' + name + ' '
        for text in ('', 'VALUE other 4', 'echo ' + marker + '3', marker + '   ',
                     marker + 'SKIPPED_missing_fixture', marker + 'status: skipped',
                     marker + '0 (Skipped: no tool)', marker + 'unverifiable_contract',
                     marker + 'not verified', marker + 'dependency_missing',
                     marker + 'insufficient_fixtures', marker + 'failed: UnboundLocalError',
                     marker + 'skipped\n' + marker + 'unverifiable'):
            with self.subTest(text=text):
                self.assertTrue(native_witness_issue(text, name, 'VALUE'))
        for value in ('0', 'False', 'skipped=0', 'expected ValueError', 'NotImplementedError',
                      'skipped\n' + marker + 'count=4'):
            self.assertEqual('', native_witness_issue(marker + value, name, 'VALUE'))

    def test_preloaded_inputs_distinguish_files_directories_and_outputs(self):
        from aideal.doc_check_inputs import preloaded_path_roles
        fixture = self.root / 'private.gro'
        fixture.touch()
        info = preloaded_path_roles({
            'gro_path': fixture.as_uri(), 'fixture_dir': str(self.root),
            'ref': 's3://private/key', 'output_dir': 'work', 'saved_file': 'write.gro'
        }, ['saved_file'])
        for text in ('gro_path (file)', 'fixture_dir (directory)', 'ref (remote URI)'):
            self.assertIn(text, info)
        for text in ('private', 'output_dir', 'saved_file', str(self.root)):
            self.assertNotIn(text, info)

    def test_input_contract_rejects_explicit_replacements_only(self):
        from aideal.native_execution_contract import input_path_issue
        sample = self.root / 'sample.dat'
        inputs = {'data_path': str(sample), 'fixture_dir': str(self.root)}
        change = "data_path = os.path.join(fixture_dir, 'wrong.dat')"
        for code in [change, "data_path = 'http://['", "data_path: str = 'wrong.dat'", "data_path = 'file:///other'"]:
            self.assertIn('Keep the supplied data_path', input_path_issue(code, inputs))
        for code in [f'# {change}', f'def nested():\n    {change}', 'data_path = Path(data_path)',
                     change.replace('wrong', 'sample'), 'output_dir = ' + change.split(' = ')[1],
                     'data_path = ', 'data_path = custom(fixture_dir, "wrong.dat")']:
            self.assertEqual('', input_path_issue(code, inputs))

    def test_missing_declared_inputs_block_before_preamble_and_generation(self):
        ex = self.cfg.comprehension['execute']
        ex.update(preamble='auto', io_hints='auto')
        for name, value, issue in [
            ('gro_path', 'absent.gro', 'sample_data.gro_path file not found'),
            ('inputs_dir', 'README.md', 'should be a directory'),
            ('ref_file', 'docs', 'expects a file'),
            ('table_csv', 'README.md', 'expects .csv'),
            ('data', {'package': 'aideal', 'resource': 'absent.dat'}, 'package resource not found'),
        ]:
            with self.subTest(name=name), patch('aideal.llm.invoke_text') as model, \
                 patch('aideal.execution.run_command') as execute, redirect_stderr(io.StringIO()):
                ex['sample_data'] = {name: value}
                report = doc_check_execution._comprehension_execute(
                    self.cfg, [ApiEntry('f', '', '', 'Read input.')], 0, 42, 'original')
                self.assertEqual('blocked_inputs', report['status'])
                self.assertIn(issue, report['details']['error'])
                self.assertFalse(report['run']['complete'])
                self.assertIsNone(report['score'])
                self.assertFalse(report['metrics'])
                model.assert_not_called()
                execute.assert_not_called()

    def test_fixture_resolution_respects_working_directory_and_declared_outputs(self):
        fixture = self.root / 'a sample.gro'
        fixture.write_text('synthetic')
        ex = {'local_uris': False, 'output_bindings': ['saved_file'], 'sample_data': {
            'gro_path': fixture.name, 'gro_uri': fixture.as_uri(),
            'ref_file': {'path': fixture.name}, 'saved_file': 'output/missing.gro',
            'remote': 's3://fixtures/example.gro'}}
        data, _, warnings = self.helper_result('_execute_sample_data', self.cfg, ex)
        self.assertEqual([], warnings)
        self.assertEqual(str(fixture), data['gro_path'])
        self.assertEqual(str(fixture), data['ref_file'])
        self.assertEqual(fixture.as_uri(), data['gro_uri'])
        self.assertEqual('s3://fixtures/example.gro', data['remote'])
        with patch('os.access', return_value=False):
            problems = self.helper_result('_validate_sample_data', {'ref_file': str(fixture)})
        self.assertIn('not readable', problems[0])

    def test_explicit_dependencies_checked_in_the_actual_python_command(self):
        from aideal.doc_check_inputs import _check_python_requirements
        ex = self.cfg.comprehension['execute']
        ex.update(command=f'env PATH=/nowhere "{sys.executable}" "{{test_file}}"',
                  required_imports=['json', 'aideal_missing_module_for_test'], required_tools=['sh'])
        with patch('aideal.llm.invoke_text') as model:
            report = doc_check_execution._comprehension_execute(
                self.cfg, [ApiEntry('f', '', '', 'Read input.')], 0, 42, 'original')
        model.assert_not_called()
        self.assertEqual('blocked_dependencies', report['status'])
        self.assertFalse(report['metrics'])
        self.assertIn('Cannot import aideal_missing_module_for_test', report['details']['error'])
        self.assertIn('Missing executable sh', report['details']['error'])
        ex.update(required_imports=['json'], required_tools=[sys.executable])
        self.assertEqual([], _check_python_requirements(self.cfg, ex))
        self.assertEqual([], list((self.root / 'work').glob('preflight-*')))

    def test_missing_input_preserves_failure_and_reaches_repair_once(self):
        sample = self.root / 'sample.dat'
        sample.write_text('ok')
        self.cfg.comprehension['execute'].update(sample_data={'data_path': str(sample)})
        programs = ["data_path = 'wrong.dat'\nf(data_path)", 'f(data_path)']
        runs = [subprocess.CompletedProcess('synthetic', 0, 'DONE', '')]
        with patch('aideal.llm.invoke_text', side_effect=programs) as model, \
             patch('aideal.execution.run_command', side_effect=runs) as execute, \
             patch.object(doc_check_execution, 'public_api_details', return_value=[]), \
             patch.object(doc_check_execution, 'public_api_surface', return_value={'f'}), \
             patch('aideal.readme_agent.public_api_details', return_value=[]):
            report = doc_check_execution._comprehension_execute(
                self.cfg, [ApiEntry('f', '', '', 'Read input.')], 0, 42, 'original',
                show_code=True, max_fix_rounds=1)
        retry = model.call_args_list[1].args[-1]
        self.assertEqual(1, execute.call_count)
        directory = Path(report['metrics']['f']['attempt_evidence'][0])
        rejected = json.loads((directory / 'execution.json').read_text())
        self.assertFalse(rejected['launched'])
        self.assertIsNone(rejected['exit_code'])
        self.assertIn('wrong.dat', (directory / 'response.txt').read_text())
        self.assertEqual('input-contract', report['details']['f']['rounds'][0]['category'])
        self.assertEqual(1, retry.count('Keep the supplied data_path'))
        self.assertEqual(['fail','pass'], [step['status'] for step in report['details']['f']['rounds']])

    def test_skip_and_unverifiable_use_the_existing_repair_loop(self):
        self.cfg.comprehension['execute']['require_correctness'] = True
        checks = ['skipped', 'unverifiable', 'value=3']
        runs = [subprocess.CompletedProcess('synthetic', 0, f'__CHECK__ f {v}\nDONE\n', '') for v in checks]
        with patch('aideal.llm.invoke_text', return_value='f(3)') as model, \
             patch('aideal.execution.run_command', side_effect=runs) as execute, \
             patch.object(doc_check_execution, 'public_api_details', return_value=[]), \
             patch.object(doc_check_execution, 'public_api_surface', return_value={'f'}), \
             patch('aideal.readme_agent.public_api_details', return_value=[]):
            report = doc_check_execution._comprehension_execute(
                self.cfg, [ApiEntry('f', '', '', 'Return input.')], 0, 42, 'original',
                show_code=True, max_fix_rounds=2)
        self.assertEqual(3, model.call_count)
        self.assertEqual(3, execute.call_count)
        self.assertIn('Use `f` as the exact test label', model.call_args_list[0].args[-1])
        self.assertIn('skipped or unverifiable', model.call_args_list[1].args[-1])
        self.assertEqual(2, report['metrics']['f']['pass_round'])
        self.assertEqual(['fail', 'fail', 'pass'],
                         [step['status'] for step in report['details']['f']['rounds']])

    def _mocked_native_run(self, module, outcome):
        shutil.rmtree(self.root / 'work', ignore_errors=True)
        self.cfg.error_log.unlink(missing_ok=True)
        generated = ['print("first")', 'print("fixed")']
        runs = [subprocess.CompletedProcess('synthetic', 0, 'DONE', '')]
        if outcome == 'repair':
            runs.insert(0, subprocess.CompletedProcess('synthetic', 1, '', 'ValueError: synthetic wrong result'))
        elif outcome == 'provider_failure':
            generated = [RuntimeError('synthetic provider outage')]
        elif outcome == 'timeout':
            runs = [subprocess.TimeoutExpired('synthetic', 1, output=b'partial', stderr=b'trace')]
        with ExitStack() as stack:
            stack.enter_context(redirect_stderr(io.StringIO()))
            provider = stack.enter_context(patch('aideal.llm.invoke_text', side_effect=generated))
            executor = stack.enter_context(patch('aideal.execution.run_command', side_effect=runs))
            stack.enter_context(patch('subprocess.run', side_effect=AssertionError('Unexpected external process')))
            stack.enter_context(patch.object(module, 'public_api_details', return_value=[]))
            stack.enter_context(patch.object(module, 'public_api_surface', return_value={'f'}))
            stack.enter_context(patch('aideal.readme_agent.public_api_details', return_value=[]))
            stack.enter_context(patch.object(module, 'new_run_id', return_value='synthetic-run'))
            stack.enter_context(patch('time.time', return_value=100.0))
            result = module._comprehension_execute(self.cfg,
                [ApiEntry('f', 'Return input', '', 'Documentation for f')], 0, 42, 'aideal',
                show_code=True, max_fix_rounds=1 if outcome == 'repair' else 0)
            prompts = [call.args for call in provider.call_args_list]
        checkpoint = [json.loads(line) for line in Path(result['run']['checkpoint']).read_text().splitlines()]
        self.assertEqual(result['run']['experiment_fingerprint'], checkpoint[0]['experiment_fingerprint'])
        components = result['run']['fingerprint_components']
        expected = hashlib.sha256(json.dumps(components, sort_keys=True,
            separators=(',', ':'), default=str).encode('utf-8')).hexdigest()
        self.assertEqual(expected, result['run']['experiment_fingerprint'])
        identity = json.loads((self.root / 'work/run_identity.json').read_text())
        self.assertEqual(components, identity['fingerprint_components'])
        self.assertEqual(expected, identity['experiment_fingerprint'])
        return result, prompts, executor.call_count

    def test_native_success_repair_timeout_and_provider_failure_keep_contract(self):
        for outcome in ('success', 'repair', 'timeout', 'provider_failure'):
            with self.subTest(outcome=outcome):
                result, prompts, calls = self._mocked_native_run(doc_check_execution, outcome)
                self.assertEqual(outcome in ('success', 'repair'), result['passed'])
                self.assertEqual(2 if outcome == 'repair' else 1, len(prompts))
                if outcome == 'provider_failure':
                    self.assertEqual(0, calls)
                    self.assertEqual('llm-error', result['metrics']['f']['error_category'])
                if outcome == 'timeout':
                    self.assertEqual('timeout', result['metrics']['f']['error_category'])

    def test_native_provider_stop_preserves_exact_attempts_and_resumes_append_only(self):
        self.cfg.comprehension['execute']['stop_on_provider_error'] = True
        inventory = [ApiEntry(name, 'Return input', '', 'Documentation for ' + name)
                     for name in ('f', 'g', 'h')]
        raw_response = '```python\nprint("DONE")  # exact response, including café\n```\n'
        output = 'DONE\nfull execution stdout\n'
        diagnostic = 'full execution stderr\n'

        def run(responses, resume=False):
            with ExitStack() as stack:
                stack.enter_context(redirect_stderr(io.StringIO()))
                provider = stack.enter_context(patch('aideal.llm.invoke_text', side_effect=responses))
                executor = stack.enter_context(patch('aideal.execution.run_command',
                    return_value=subprocess.CompletedProcess('synthetic', 0, output, diagnostic)))
                stack.enter_context(patch('subprocess.run', side_effect=AssertionError('Unexpected external process')))
                stack.enter_context(patch.object(doc_check_execution, 'public_api_details', return_value=[]))
                stack.enter_context(patch.object(doc_check_execution, 'public_api_surface', return_value={'f', 'g', 'h'}))
                stack.enter_context(patch('aideal.readme_agent.public_api_details', return_value=[]))
                result = doc_check_execution._comprehension_execute(
                    self.cfg, inventory, 0, 42, 'original', max_fix_rounds=0, resume=resume)
                return result, list(provider.call_args_list), executor.call_count

        result, calls, executions = run([raw_response, RuntimeError('synthetic billing outage')])
        self.assertEqual((2, 1), (len(calls), executions))
        self.assertEqual({'f', 'g'}, set(result['metrics']))
        self.assertEqual((3, 2, 1), tuple(result['run'][key] for key in
            ('selected_api_count', 'attempted_api_count', 'remaining_api_count')))
        self.assertFalse(result['run']['complete'])
        self.assertTrue(result['run']['stopped_on_provider_error'])
        self.assertEqual('selected_apis_incomplete', result['score_scope'])
        self.assertEqual(0.333, result['score'])  # Existing selected-API denominator.
        self.assertEqual(2, result['coverage']['executed'])
        self.assertEqual(['h'], result['coverage']['untested_intended'])
        checkpoint = Path(result['run']['checkpoint'])
        rows = [json.loads(line) for line in checkpoint.read_text().splitlines()]
        self.assertEqual(['f', 'g'], [row['name'] for row in rows])
        self.assertEqual('llm-error', rows[-1]['error_category'])

        first_dir = Path(result['metrics']['f']['attempt_evidence'][0])
        failed_dir = Path(result['metrics']['g']['attempt_evidence'][0])
        for directory, call in zip((first_dir, failed_dir), calls):
            request = json.loads((directory / 'request.json').read_text())
            self.assertEqual(call.args[1:], (request['system'], request['user']))
            self.assertEqual('no-provider', request['model'])
            self.assertEqual(0, request['round'])
            self.assertNotIn('api_key', request)
            self.assertNotIn('env', request)
        self.assertEqual(raw_response, (first_dir / 'response.txt').read_text())
        self.assertEqual(output, (first_dir / 'stdout.txt').read_text())
        self.assertEqual(diagnostic, (first_dir / 'stderr.txt').read_text())
        self.assertEqual(0, json.loads((first_dir / 'execution.json').read_text())['exit_code'])
        self.assertIn('print("DONE")', (first_dir / 'Generated.py').read_text())
        self.assertFalse((failed_dir / 'execution.json').exists())
        self.assertEqual('error', json.loads((failed_dir / 'provider.json').read_text())['status'])
        old_evidence = {path: path.read_bytes() for directory in (first_dir, failed_dir)
                        for path in directory.iterdir() if path.is_file()}

        resumed, calls, executions = run([raw_response, raw_response], resume=True)
        self.assertEqual((2, 2), (len(calls), executions))
        self.assertTrue(resumed['run']['complete'])
        self.assertEqual(1, resumed['run']['resumed_apis'])
        self.assertEqual(1.0, resumed['score'])
        self.assertEqual(first_dir, Path(resumed['metrics']['f']['attempt_evidence'][0]))
        self.assertEqual('attempt_0002', Path(resumed['metrics']['g']['attempt_evidence'][0]).name)
        self.assertEqual(['f', 'g', 'g', 'h'],
                         [json.loads(line)['name'] for line in checkpoint.read_text().splitlines()])
        for path, contents in old_evidence.items():
            self.assertEqual(contents, path.read_bytes())

        # Existing configurations keep scheduling after provider failures.
        self.cfg.comprehension['execute'].pop('stop_on_provider_error')
        default, calls, executions = run([RuntimeError('synthetic outage'), raw_response, raw_response])
        self.assertEqual((3, 2), (len(calls), executions))
        self.assertFalse(default['run']['stopped_on_provider_error'])
        self.assertEqual({'f', 'g', 'h'}, set(default['metrics']))

    def test_public_grading_and_puzzle_entrypoints_use_mocked_boundaries(self):
        with patch('aideal.profile.require_profile', return_value={}), \
             patch('aideal.llm.invoke_text', side_effect=['f(1)', 'PASS: documented']) as provider, \
             patch('aideal.execution.run_command', side_effect=AssertionError('Unexpected execution')):
            result = doc_checks.comprehension_check(self.cfg, sample=0, show_code=True)
            self.assertEqual(2, provider.call_count)
            self.assertTrue(result['passed'])
            self.assertEqual({'status': 'pass', 'code': 'f(1)'}, result['details']['f'])
        with patch('subprocess.run', return_value=subprocess.CompletedProcess('synthetic', 0, 'finished', '')) as runner, \
             patch('aideal.llm.invoke_text', side_effect=AssertionError('Unexpected model call')):
            result = doc_checks.puzzle_check(self.cfg, dry_run=True, memory='off')
            self.assertEqual(1, runner.call_count)
            self.assertTrue(result['passed'])
            self.assertIsNone(result['score'])
            self.assertIn('--dry-run', runner.call_args.args[0])
            self.assertIn('two words', runner.call_args.args[0])

    def test_document_repair_uses_latest_native_failure_in_the_next_diagnosis(self):
        from aideal import doc_repair
        from aideal.error_log import ErrorLog
        ErrorLog(self.cfg.error_log).append(function='f', status='fail', error='original failure',
            code='original_code()', error_category='runtime')
        diagnoses = []

        def prompt(cfg, name, **fields):
            if name == 'aideal/docfix_diagnose':
                diagnoses.append(fields)
            return name, json.dumps(fields)

        snippets = iter(['first_attempt()', 'latest_failed_attempt()', 'third_attempt()', 'fourth_attempt()'])

        def provider(spec, system, user):
            if system == 'aideal/docfix_diagnose':
                return 'ROOT CAUSE: observed failure ' + str(len(diagnoses))
            if system == 'aideal/docfix_rewrite':
                return '## API Test: `f`\n### Goal\nReturn input.\n### Prompt Snippet\nf(1)\n'
            if system == 'aideal/comprehension_write_exec':
                return next(snippets)
            raise AssertionError('Unexpected model prompt ' + system)

        runs = [subprocess.CompletedProcess('synthetic', 1, '', 'ValueError: ' + error)
                for error in ('first failure', 'latest failure', 'third failure', 'fourth failure')]
        with ExitStack() as stack:
            stack.enter_context(redirect_stderr(io.StringIO()))
            stack.enter_context(patch('aideal.profile.require_profile', return_value={}))
            stack.enter_context(patch('aideal.prompts.load', side_effect=prompt))
            stack.enter_context(patch('aideal.llm.invoke_text', side_effect=provider))
            executor = stack.enter_context(patch('aideal.execution.run_command', side_effect=runs))
            stack.enter_context(patch('subprocess.run', side_effect=AssertionError('Unexpected external process')))
            stack.enter_context(patch.object(doc_repair, 'repair_identity', return_value='offline-repair'))
            stack.enter_context(patch('aideal.docfix._fabricated_members', return_value=[]))
            stack.enter_context(patch('aideal.fixreport.auto_report', return_value=None))
            result = doc_repair.run(self.cfg, apis=['f'], retry_rounds=1, doc_rounds=2,
                                   doc_stuck=0, report_path=self.root / 'repair.json')
        self.assertEqual(4, executor.call_count)
        self.assertEqual(2, len(diagnoses))
        self.assertEqual('original failure', diagnoses[0]['error'])
        self.assertIn('latest failure', diagnoses[1]['error'])
        self.assertNotIn('original failure', diagnoses[1]['error'])
        self.assertEqual('latest_failed_attempt()', diagnoses[1]['snippet'])
        self.assertEqual('still-failing (entry reverted)', result['apis']['f']['status'])


if __name__ == '__main__':
    unittest.main()
