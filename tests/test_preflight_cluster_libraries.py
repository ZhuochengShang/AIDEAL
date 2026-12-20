"""Real native execution controls in temporary synthetic inputs, no providers."""
from pathlib import Path
import importlib.util
import json
import sys
import unittest
from unittest.mock import patch
import yaml

ROOT = Path(__file__).resolve().parents[1]


def imported(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

helper = imported('cluster_preflight', ROOT / 'scripts/preflight_cluster_libraries.py')
fixture_module = imported('native_launcher_fixture', ROOT / 'tests/test_original_micro_launcher.py')


class NativePreflightTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.OriginalMicroLauncherTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        config = yaml.safe_load(self.fixture.config.read_text())
        config['comprehension']['execute']['require_correctness'] = True
        config['comprehension']['execute']['check_marker'] = '__CHECK__'
        self.fixture.config.write_text(yaml.safe_dump(config))
        self.launcher = helper.load_launcher(ROOT)

    @staticmethod
    def response(name, spec, case):
        code = 'assert f(1) == 1\nprint("__IDENTITY__ temporary synthetic source")\n'
        if case != 'witness_omitted':
            code += 'print("__CHECK__ f value=1")\n'
        if case == 'assertion_failure':
            code += f'assert False, "{helper.SENTINEL}"\n'
        return code

    def test_three_controls_exercise_native_pass_failure_and_witness_gate(self):
        with patch.dict(helper.APIS, {'demo': 'f'}), patch.object(helper, 'snippet', side_effect=self.response):
            for case in helper.CASES:
                with self.subTest(case=case):
                    row = helper.check_case('demo', self.fixture.library, case, self.fixture.root / case, self.launcher)
                    self.assertEqual('verified', row['status'])
                    self.assertEqual(0, row['actual_model_calls'])

    def test_unrelated_execution_failure_cannot_be_counted_as_expected_assertion(self):
        with patch.dict(helper.APIS, {'demo': 'f'}), patch.object(helper, 'snippet', return_value='raise ImportError("broken environment")'):
            with self.assertRaisesRegex(AssertionError, 'identity check'):
                helper.check_case('demo', self.fixture.library, 'assertion_failure', self.fixture.root / 'wrong', self.launcher)

    def configure(self, **values):
        config = yaml.safe_load(self.fixture.config.read_text())
        config['comprehension']['execute'].update(values)
        self.fixture.config.write_text(yaml.safe_dump(config))

    def test_prepare_and_preflight_resolve_the_same_inputs(self):
        f = self.fixture
        fixture = f.original / 'with space #1.gro'
        fixture.write_text('fixture')
        package = f.original / 'synthetic_aideal_assets'
        package.mkdir()
        (package / '__init__.py').touch()
        resource = package / 'asset.txt'
        resource.write_text('data')
        spec = {'package': package.name, 'resource': resource.name}
        # The cluster audit rejects machine-specific local interpreter paths.
        self.configure(command='python3 {test_file}', output_bindings=['target_file'],
                       sample_data={'gro_file': fixture.as_uri(),
                                    'uri_record': {'path': fixture.as_uri()},
                                    'package_file': spec, 'target_file': 'output/not_created.txt'})
        self.addCleanup(sys.modules.pop, package.name, None)
        with patch.object(sys, 'path', [str(f.original), *sys.path]), patch.dict(helper.APIS, {'demo': 'f'}):
            audit = helper.audit_inputs('demo', f.library, self.launcher)
            self.assertEqual({str(fixture), str(resource)}, set(audit['fixture_paths']))
            cfg, _ = self.launcher.prepare(f.library, f.destination, f.model, None)
            data = cfg.comprehension['execute']['sample_data']
            self.assertEqual(fixture.as_uri(), data['gro_file'])
            self.assertEqual(fixture.as_uri(), data['uri_record']['path'])
            self.assertEqual(spec, data['package_file'])
            # The new output must not change the input digest on resume.
            (f.original / 'output').mkdir()
            (f.original / data['target_file']).touch()
            self.launcher.prepare(f.library, f.destination, f.model, None)
            fixture.write_text('changed')
            with self.assertRaisesRegex(ValueError, 'Prepared input changed'):
                self.launcher.prepare(f.library, f.destination, f.model, None)

    def test_remote_inputs_are_preserved_and_explicitly_unverified(self):
        f = self.fixture
        remote = {'remote_file': 's3://example/data.txt', 'host_path': 'file://other/tmp/a.txt'}
        self.configure(sample_data=remote)
        cfg, _ = self.launcher.prepare(f.library, f.destination, f.model, None)
        self.assertEqual(remote, cfg.comprehension['execute']['sample_data'])
        identity = json.loads((f.destination / 'launch.json').read_text())
        self.assertEqual(sorted(remote), identity['unverified_remote_inputs'])
        with patch.dict(helper.APIS, {'demo': 'f'}):
            with self.assertRaisesRegex(ValueError, 'cannot verify remote inputs'):
                helper.audit_inputs('demo', f.library, self.launcher)


if __name__ == '__main__':
    unittest.main()
