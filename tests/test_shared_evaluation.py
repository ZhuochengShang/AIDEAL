"""Cross-protocol safety and context checks for the shared execution lifecycle."""
from contextlib import redirect_stdout
import importlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import unittest
from unittest.mock import patch

import test_evaluation as readme_fixtures
import test_condition_evaluation as condition_fixtures
from workflow import evaluation, condition_evaluation
from workflow.ablation import load
from workflow.evaluation_program_generation import rounds


class SharedEvaluationTests(unittest.TestCase):
    def fixture(self, mode):
        factory = readme_fixtures.EvaluationTests if mode == 'readme' else condition_fixtures.ConditionEvaluationTests
        fixture = factory(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        if mode == 'readme':
            return fixture, evaluation, evaluation.run_evaluation, 'Original README'
        cfg = fixture.cfg['condition_evaluation']
        cfg['design'] = 'refactor_pair'
        cfg['conditions'] = {arm: cfg['conditions'][arm] for arm in ('original', 'refactor_only')}
        fixture.write_config()
        return fixture, condition_evaluation, condition_evaluation.run_conditions, 'original'

    def test_missing_runtime_blocks_all_pending_calls_even_after_an_earlier_probe_passes(self):
        for mode in ('readme', 'condition'):
            with self.subTest(mode=mode), redirect_stdout(io.StringIO()):
                fixture, module, run, arm = self.fixture(mode)
                # The script is frozen. Simulate a dependency disappearing
                # outside the manifest after the bank controls completed.
                marker = fixture.root / 'missing-runtime'
                script = fixture.adapter.read_text()
                fixture.adapter.write_text(
                    'from pathlib import Path\n'
                    f'if Path({str(marker)!r}).exists(): raise RuntimeError("runtime missing")\n'
                    + script)
                study = fixture.freeze()
                output = fixture.root / 'run'
                run(study, output, condition=arm, max_units=1)
                marker.touch()
                with patch.object(module, '_request_solution', side_effect=AssertionError('paid call')):
                    with self.assertRaisesRegex(ValueError, 'Reference preflight failed'):
                        run(study, output, condition=arm)
                self.assertEqual(1, len(list(output.glob('*/*/result.json'))))
                attempts = list((output / 'preflight').rglob('process.json'))
                controls_per_case = 2 if mode == 'readme' else 3
                self.assertEqual(controls_per_case + 1, len(attempts))
                self.assertIn('adapter_error', [load(p)['status'] for p in attempts])
                marker.unlink()
                run(study, output, condition=arm)
                done = list((output / 'preflight').rglob('process.json'))
                self.assertEqual(2 * controls_per_case + 1, len(done))
                run(study, output, condition=arm)
                self.assertEqual(done, list((output / 'preflight').rglob('process.json')))

    def test_live_checker_accepting_wrong_output_blocks_both_routes(self):
        for mode in ('readme', 'condition'):
            with self.subTest(mode=mode), redirect_stdout(io.StringIO()):
                fixture, module, run, arm = self.fixture(mode)
                marker = fixture.root / 'skip-oracle'
                # Simulate lost assertion checking without changing the frozen
                # script or affecting any reference programs.
                check = "r['code']==expected" if mode == 'readme' else "r['code']==oracle['answer']"
                script = fixture.adapter.read_text()
                fixture.adapter.write_text(script.replace(check, f'({check} or Path({str(marker)!r}).exists())'))
                study = fixture.freeze()
                output = fixture.root / 'run'
                run(study, output, condition=arm, max_units=1)
                marker.touch()
                with patch.object(module, '_request_solution') as provider:
                    with self.assertRaisesRegex(ValueError, 'Wrong output preflight failed'):
                        run(study, output, condition=arm)
                    provider.assert_not_called()
                self.assertEqual(1, len(list(output.glob('*/*/result.json'))))

    def test_condition_preflight_checks_backend_and_missing_target(self):
        fixture, module, run, arm = self.fixture('condition')
        marker = fixture.root / 'backend'
        script = fixture.adapter.read_text().replace('print(json.dumps(', f"""
if 'preflight' in Path.cwd().parts and r['code'] == 'no_target':
    if Path({str(marker)!r}).exists():
        receipt = 'unexpected-worker'
    else:
        r['code'] = 'correct'
print(json.dumps(""")
        fixture.adapter.write_text(script)
        study = fixture.freeze()
        output = fixture.root / 'run'
        for mismatch in (False, True):
            if mismatch:
                marker.touch()
            with self.subTest(backend_mismatch=mismatch), patch.object(module, '_request_solution') as provider:
                with self.assertRaisesRegex(ValueError, 'No target call preflight failed'):
                    run(study, output, condition=arm, max_units=1)
                provider.assert_not_called()

    def test_alias_controls_are_repeated_on_a_new_launch(self):
        import test_eight_condition_evaluation as eight
        fixture = eight.EightConditionTests(methodName='runTest')
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        # If alias tracing stops working, canonical programs can still pass.
        marker = fixture.root / 'disable-tracing'
        script = fixture.adapter.read_text()
        fixture.adapter.write_text(script.replace("'aliases_reached': aliases,",
            f"'aliases_reached': [] if pathlib.Path({str(marker)!r}).exists() else aliases,"))
        study = fixture.freeze()
        output = fixture.root / 'run'
        eight.run_conditions(study, output, condition='alias_only', max_units=1)
        marker.touch()
        with patch.object(condition_evaluation, '_request_solution') as provider:
            with self.assertRaisesRegex(ValueError, 'Alias preflight failed'):
                eight.run_conditions(study, output, condition='alias_only', max_units=1)
            provider.assert_not_called()
        records = sorted((output / 'preflight' / 'aliases').glob('launch_*/validation.json'))
        self.assertEqual([True, False], [load(p)['validated'] for p in records])

    def test_readme_freeze_cannot_drop_or_relabel_control_evidence(self):
        from workflow.ablation import digest
        fixture, module, run, arm = self.fixture('readme')
        with redirect_stdout(io.StringIO()):
            study = fixture.freeze()
        original = study.read_text()
        for mutation in ('missing', 'duplicate', 'wrong role'):
            with self.subTest(mutation=mutation):
                frozen = json.loads(original)
                del frozen['study_sha256']
                controls = frozen['validation']['controls']
                if mutation == 'missing':
                    controls.pop()
                elif mutation == 'duplicate':
                    controls[-1] = controls[0]
                else:
                    controls[0]['role'] = 'wrong_output'
                frozen['study_sha256'] = digest(frozen)
                study.write_text(json.dumps(frozen))
                with self.assertRaisesRegex(ValueError, 'control'):
                    module.open_frozen(study)
        study.write_text(original)
        probe = next(study.parent.glob('validation/*/reference/attempt_001/request.json'))
        probe.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'control'):
            module.open_frozen(study)

    def test_setup_errors_are_never_scored_as_agent_failures(self):
        from workflow.evaluation_setup import verified_outcome
        payload = dict(execution_pass=False, oracle_pass=False, target_reached=False)
        self.assertIs(verified_outcome(dict(status='ok', payload=payload)), False)
        for flag in ('setup_error', 'infrastructure_error'):
            value = dict(payload, **{flag: 'required tool unavailable'})
            self.assertIsNone(verified_outcome(dict(status='ok', payload=value)))

    def test_saved_preparation_imports_share_canonical_implementations(self):
        aliases = [('condition_setup', 'evaluation_freeze', 'read_condition_config'),
                   ('condition_inputs', 'evaluation_inputs', 'bind_command')]
        for old_name, current_name, function in aliases:
            with self.subTest(alias=old_name):
                old = importlib.import_module('workflow.' + old_name)
                current = importlib.import_module('workflow.' + current_name)
                self.assertIs(old, current)
                with patch.object(old, function) as replacement:
                    self.assertIs(replacement, getattr(current, function))

    def test_model_keeps_credentials_but_controls_and_checkers_never_receive_them(self):
        credentials = {'GOOGLE_API_KEY': 'fake', 'GEMINI_API_KEY': 'fake',
                       'GOOGLE_APPLICATION_CREDENTIALS': 'fake', 'OPENAI_API_KEY': 'fake',
                       'SYNTHETIC_API_TOKEN': 'fake', 'SYNTHETIC_ACCESS_TOKEN': 'fake',
                       'SYNTHETIC_SECRET_ACCESS_KEY': 'fake'}
        for mode in ('readme', 'condition'):
            with self.subTest(mode=mode), redirect_stdout(io.StringIO()), \
                    patch.dict(os.environ, credentials, AIDEAL_TEST_RUNTIME='kept'):
                fixture, _, run, arm = self.fixture(mode)
                # Check inside the child processes so this covers both controls and trials.
                for script, expected in ((fixture.model, 'fake'), (fixture.adapter, None)):
                    script.write_text("import os\nassert os.getenv('AIDEAL_TEST_RUNTIME') == 'kept'\n"
                                      f"assert all(os.getenv(k) == {expected!r} for k in {list(credentials)!r})\n"
                                      + script.read_text())
                study = fixture.freeze()
                output = fixture.root / 'run'
                run(study, output, condition=arm, max_units=1)
                self.assertIn(load(next(output.glob('*/*/result.json')))['status'], ('pass', 'fail'))
                self.assertEqual('fake', os.environ['GEMINI_API_KEY'])

    def test_changed_shared_runner_rejects_both_protocols_before_commands(self):
        for mode in ('readme', 'condition'):
            with self.subTest(mode=mode), redirect_stdout(io.StringIO()):
                fixture, module, run, arm = self.fixture(mode)
                study = fixture.freeze()
                copied = fixture.root / 'controller-copy'
                shutil.copytree(Path(evaluation.__file__).parent, copied / 'workflow',
                                ignore=shutil.ignore_patterns('__pycache__'))
                shared = copied / 'workflow/evaluation_runner.py'
                shared.write_text(shared.read_text() + '\n# Synthetic controller edit.\n')
                output = fixture.root / 'copy-run'
                script = '''import importlib, json, sys
from pathlib import Path
from unittest.mock import patch
module = importlib.import_module(sys.argv[1])
with patch('workflow.evaluation_program_generation.invoke', side_effect=AssertionError('Unexpected provider call')) as provider, \\
     patch('workflow.evaluation_freeze.invoke', side_effect=AssertionError('Unexpected checker call')) as checker:
    try:
        getattr(module, sys.argv[2])(sys.argv[3], sys.argv[4], max_units=1)
    except Exception as error:
        result = {'type':type(error).__name__, 'message':str(error)}
    else:
        result = {'type':None, 'message':''}
    result.update(calls=provider.call_count+checker.call_count, output_exists=Path(sys.argv[4]).exists())
print(json.dumps(result))
'''
                process = subprocess.run([sys.executable, '-c', script, module.__name__, run.__name__,
                                          str(study), str(output)], cwd=copied, text=True, capture_output=True,
                                         env=dict(os.environ, PYTHONPATH=str(copied), PYTHONDONTWRITEBYTECODE='1'),
                                         timeout=15)
                self.assertEqual(0, process.returncode, process.stderr)
                result = json.loads(process.stdout)
                self.assertEqual('ValueError', result['type'], result)
                self.assertIn('controller', result['message'].lower())
                self.assertEqual(0, result['calls'])
                self.assertFalse(result['output_exists'])

    def test_interrupted_attempts_require_their_original_identity_and_context(self):
        for mode in ('readme', 'condition'):
            with self.subTest(mode=mode), redirect_stdout(io.StringIO()):
                fixture, module, run, arm = self.fixture(mode)
                study = fixture.freeze()
                output = fixture.root / 'run'
                run(study, output, condition=arm, max_units=1)
                # Emulate a stop before result.json, with the first response saved.
                result = next(output.glob('*/*/result.json'))
                result.unlink()
                identity = output / 'identity.json'
                original = identity.read_bytes()
                identity.unlink()
                with patch.object(module, '_request_solution') as provider:
                    with self.assertRaisesRegex(ValueError, 'lack identity.json'):
                        run(study, output, condition=arm)
                    self.assertFalse(identity.exists())
                    identity.write_bytes(original)
                    receipt = result.parent / ('documentation_exposure.json' if mode == 'readme'
                                               else 'round_00/context_exposure.json')
                    receipt.write_text('{}')
                    with self.assertRaisesRegex(ValueError, 'differs from the frozen prompt'):
                        run(study, output, condition=arm)
                    self.assertEqual('{}', receipt.read_text())
                    provider.assert_not_called()

    def test_output_review_hold_blocks_both_protocols_before_provider_or_output(self):
        for mode in ('readme', 'condition'):
            with self.subTest(mode=mode), redirect_stdout(io.StringIO()):
                fixture, module, run, arm = self.fixture(mode)
                study = fixture.freeze()
                parent = fixture.root / 'separate-output'
                parent.mkdir()
                (parent / 'REVIEW_HOLD.json').write_text('{"reason":"Review this output first"}')
                output = parent / 'run'
                with patch.object(module, '_request_solution') as provider:
                    with self.assertRaisesRegex(ValueError, 'paused for user code review'):
                        run(study, output, condition=arm)
                    provider.assert_not_called()
                self.assertFalse(output.exists())

    def test_readme_distilled_receipt_is_replayed_not_only_hash_checked(self):
        with redirect_stdout(io.StringIO()):
            fixture, module, run, arm = self.fixture('readme')
            cfg = fixture.config['readme_evaluation']
            cfg['common'].update(repair_context='distilled', max_snippet_fixes=1, repair_max_output_tokens=77)
            fixture.write_config()
            study = fixture.freeze()
            output = fixture.root / 'run'
            run(study, output, condition=arm, max_units=1)
            result = next(output.glob('*/*/result.json'))
            receipt = result.parent / 'round_01/repair_context.json'
            self.assertTrue(receipt.exists())
            request = load(next((result.parent / 'round_01').glob('provider_*/request.json')))
            self.assertEqual(77, request['max_output_tokens'])
            # Complete the remaining unit so a normal resume has no outstanding work.
            summary = run(study, output, condition=arm)
            with patch.object(module, '_request_solution') as provider:
                self.assertEqual(summary, run(study, output, condition=arm))
                provider.assert_not_called()
            value = load(receipt)
            value['code_truncated'] = not value['code_truncated']
            receipt.write_text(json.dumps(value))
            row = load(result)
            row['round_evidence'] = rounds(result.parent.resolve())
            result.write_text(json.dumps(row))
            with patch.object(module, '_request_solution') as provider:
                with self.assertRaisesRegex(ValueError, 'repair context differs from the frozen prompt'):
                    run(study, output, condition=arm)
                provider.assert_not_called()

    def test_native_diagnostic_reaches_repair_without_external_hint_retrieval(self):
        with redirect_stdout(io.StringIO()):
            fixture, module, run, arm = self.fixture('condition')
            cfg = fixture.cfg['condition_evaluation']
            cfg['schema_version'] = 3
            marker = '[AIDEAL fix:numeric_input] Pass a numeric argument.'
            fixture.adapter.write_text(fixture.adapter.read_text().replace(
                'TypeError: expected numeric argument', 'TypeError: expected numeric argument. ' + marker))
            fixture.model.write_text('import json,sys\nr=json.load(sys.stdin)\nprint(json.dumps({"code": '
                                     '"correct" if "[AIDEAL fix:numeric_input]" in r["prompt"] else "wrong", '
                                     '"usage":{"input_tokens":5,"output_tokens":2}}))\n')
            fixture.write_config()
            study = fixture.freeze()
            output = fixture.root / 'native-run'
            with patch('workflow.evaluation_legacy_hints.append_legacy_guidance', side_effect=AssertionError('No retrieval')):
                summary = run(study, output, condition=arm)
                for result in output.glob('*/*/result.json'):
                    self.assertEqual(1, load(result)['first_pass_round'])
                    first = load(next((result.parent / 'round_00').glob('provider_*/request.json')))
                    repair = load(next((result.parent / 'round_01').glob('provider_*/request.json')))
                    self.assertNotIn(marker, first['prompt'])
                    self.assertEqual(1, repair['prompt'].count(marker))
                    receipt = load(result.parent / 'round_01/context_exposure.json')
                    self.assertEqual(['numeric_input'], receipt['native_diagnostics']['observed_requirement_ids'])
                    self.assertFalse(receipt['native_diagnostics']['guidance_retrieved'])
                    self.assertEqual(0, receipt['hint_characters'])
                with patch.object(module, '_request_solution') as provider:
                    self.assertEqual(summary, run(study, output, condition=arm))
                    provider.assert_not_called()


if __name__ == '__main__':
    unittest.main()
