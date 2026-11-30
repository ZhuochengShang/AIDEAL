"""Offline protocol checks: no provider access or mutation of an experiment."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace
import sys
import repair_context as context
import matched_repairs as runner


class Engine:
    @staticmethod
    def write_once(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.read_bytes() != content:
            raise ValueError('Immutable input changed')
        path.write_bytes(content)
    @staticmethod
    def atomic_json(path, content):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(content))


class ProtocolTests(unittest.TestCase):
    @staticmethod
    def predecessor_round(predecessor, api, number, context_text, outcome):
        root = (Path(predecessor) / 'apis' / context.digest(api.encode())[:20]
                / f'round_{number:02d}')
        root.mkdir(parents=True)
        result = {'metrics': {api: {
            'status': 'pass' if outcome == 'pass' else 'fail',
            'error_category': None if outcome == 'pass' else 'runtime'}}}
        round_record = {'api': api, 'logical_round': number, 'native_round': 0,
                        'context': context_text, 'context_receipt': {}}
        (root / 'result.json').write_text(json.dumps(result))
        (root / 'ROUND.json').write_text(json.dumps(round_record))
        stable = {'outcome': outcome, 'bindings': [
            context.bind(root / 'result.json'), context.bind(root / 'ROUND.json')]}
        (root / 'STABLE.json').write_text(json.dumps(stable))
        return root

    def test_long_stdout_keeps_exact_native_hint(self):
        hint = 'ValueError: lengths differ. [AIDEAL fix:length] Match lengths.'
        selected, receipt = context.bounded_diagnostics('noise\n' * 20000,
            'trace\n' * 10000 + hint + '\n' + 'tail\n' * 10000, 'lengths differ', 8000)
        self.assertIn(hint, selected)
        self.assertLessEqual(len(selected), 8000)
        self.assertTrue(receipt['truncated'])
        self.assertTrue(receipt['exact_error_preserved'])

    def test_non_overflow_context_remains_byte_compatible(self):
        stdout = 'normal output\n'
        stderr = 'ValueError: bad input\ntrace detail\n'
        expected, _ = context._legacy_diagnostics(stdout, stderr, 'bad input', 8000)
        selected, receipt = context.bounded_diagnostics(stdout, stderr, 'bad input', 8000)
        self.assertEqual(expected, selected)
        self.assertTrue(receipt['legacy_compatible'])

    def test_oversize_hint_is_distilled_without_losing_fix_identifier(self):
        hint = ('ValueError: invalid input ' + 'x' * 12000
                + ' [AIDEAL fix:numeric_pixel_type] Use Array[Double] and call toArray.')
        selected, receipt = context.bounded_diagnostics('', hint, '', 8000)
        self.assertLessEqual(len(selected), 8000)
        self.assertIn('[AIDEAL fix:numeric_pixel_type]', selected)
        self.assertIn('Use Array[Double] and call toArray.', selected)
        self.assertTrue(receipt['legacy_overflow_fallback'])
        self.assertEqual('matched-native-repair-3', receipt['policy_version'])
        self.assertEqual('unchanged configured model cap',
                         receipt['repair_output_allowance'])

    def test_mdanalysis_style_atom_list_is_bounded_and_auditable(self):
        atoms = ', '.join(
            f'<Atom {number}: CA of type 22 of resname ALA, resid {number} and segid P>'
            for number in range(1, 2200))
        error = ('ValueError: Backbone contains atoms with connectivity degree not equal '
                 'to 1 or 2. This suggests branches or isolated atoms. Problematic atoms: '
                 + atoms + '.')
        selected, receipt = context.bounded_diagnostics('', error + '\n', error, 8000)
        self.assertLessEqual(len(selected), 8000)
        self.assertIn('connectivity degree not equal to 1 or 2', selected)
        self.assertIn('repeated items omitted', selected)
        self.assertIn('<Atom 1:', selected)
        self.assertIn('<Atom 2199:', selected)
        self.assertFalse(receipt['exact_error_preserved'])
        self.assertEqual('repeated_item_distillation', receipt['classified_error_mode'])
        self.assertEqual(context.digest(error.encode()),
                         receipt['classified_error_sha256'])
        self.assertEqual(context.digest(selected.encode()),
                         receipt['delivered_sha256'])
        self.assertGreater(
            receipt['mandatory_compaction']['classified_error']['collapsed_items'], 2000)

    def test_resume_provider_failure_at_r1_does_not_repeat_r0(self):
        with TemporaryDirectory() as tmp:
            calls, outage = [], [True]
            def execute(api, number, root, feedback):
                calls.append(number)
                if number == 1 and outage[0]:
                    outage[0] = False
                    cat, status = 'llm-error', 'fail'
                else:
                    cat, status = ('runtime', 'fail') if number == 0 else (None, 'pass')
                return {'metrics': {api: {'status': status, 'error_category': cat}}}
            make = lambda p, a, n: (f'preceding R{n-1}', {})
            one = runner.run_chain('A', Path(tmp), Engine, execute, make)
            self.assertEqual([r['outcome'] for r in one], ['fail', 'provider_pending'])
            two = runner.run_chain('A', Path(tmp), Engine, execute, make)
            self.assertEqual(calls, [0, 1, 1])
            self.assertEqual([r['outcome'] for r in two], ['fail', 'pass'])
            runner.run_chain('A', Path(tmp), Engine, execute, make)
            self.assertEqual(calls, [0, 1, 1])

    def test_two_repair_limit_and_previous_round_only(self):
        with TemporaryDirectory() as tmp:
            seen = []
            def execute(api, number, root, feedback):
                seen.append((number, feedback))
                return {'metrics': {api: {'status': 'fail', 'error_category': 'runtime', 'n': number}}}
            def make(previous, api, number):
                self.assertEqual(previous['metrics'][api]['n'], number - 1)
                return f'R{number - 1}', {}
            rows = runner.run_chain('A', Path(tmp), Engine, execute, make)
            self.assertEqual(seen, [(0, ''), (1, 'R0'), (2, 'R1')])
            self.assertEqual(len(rows), 3)

    def test_completed_result_tampering_is_rejected(self):
        with TemporaryDirectory() as tmp:
            execute = lambda a, n, r, c: {'metrics': {a: {'status': 'pass'}}}
            runner.run_chain('A', Path(tmp), Engine, execute, None)
            (Path(tmp) / 'round_00/result.json').write_text('{}')
            with self.assertRaises(ValueError):
                runner.run_chain('A', Path(tmp), Engine, execute, None)

    def test_byte_equivalent_v2_predecessor_round_is_imported(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            predecessor = base / 'v2'
            self.predecessor_round(predecessor, 'A', 0, '', 'pass')
            def should_not_execute(*args):
                self.fail('byte-equivalent predecessor must be reused')
            rows = runner.run_chain('A', base / 'v3' / 'apis' / 'A', Engine,
                                    should_not_execute, None, predecessor)
            self.assertEqual('pass', rows[-1]['outcome'])
            stable = json.loads((base / 'v3/apis/A/round_00/STABLE.json').read_text())
            self.assertTrue(stable['imported'])

    def test_v2_r0_imports_and_new_overflow_r1_runs_fresh(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            predecessor = base / 'v2'
            self.predecessor_round(predecessor, 'A', 0, '', 'fail')
            atoms = ', '.join(f'<Atom {number}: CA>' for number in range(3000))
            error = 'ValueError: Problematic atoms: ' + atoms
            compact, _ = context.bounded_diagnostics('', error, error, 8000)
            new_context = json.dumps({'ordinary_execution_feedback': compact})
            calls = []
            def execute(api, number, root, feedback_text):
                calls.append((number, feedback_text))
                return {'metrics': {api: {'status': 'pass', 'error_category': None}}}
            rows = runner.run_chain(
                'A', base / 'v3' / 'apis' / 'A', Engine, execute,
                lambda previous, api, number: (new_context, {}), predecessor)
            self.assertEqual([(1, new_context)], calls)
            self.assertEqual(['fail', 'pass'], [row['outcome'] for row in rows])
            imported = json.loads((base / 'v3/apis/A/round_00/STABLE.json').read_text())
            self.assertTrue(imported['imported'])

    def test_v3_accepts_v1_and_v2_predecessor_policies_only(self):
        self.assertEqual(
            {'matched-native-repair-1', 'matched-native-repair-2'},
            runner.PREDECESSOR_POLICY_VERSIONS)

    def test_infra_and_incomplete_generation_do_not_enter_repair(self):
        self.assertEqual(context.terminal({'error_category': 'provider-incomplete'}), 'generation_invalid')
        for cat in ('infra', 'provider-incomplete'):
            with TemporaryDirectory() as tmp:
                calls = []
                def execute(a, n, r, c):
                    calls.append(n)
                    return {'metrics': {a: {'status': 'fail', 'error_category': cat}}}
                runner.run_chain('A', Path(tmp), Engine, execute, None)
                self.assertEqual(calls, [0])

    def test_only_bound_public_feedback_not_private_or_memory(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)
            artifacts = {'request.json': json.dumps({'api': 'A'}), 'response.txt': 'a = f()\n',
                'stdout.txt': 'output', 'stderr.txt': 'ValueError: bad',
                'execution.json': json.dumps({'exit_code': 1}),
                'private_checker.json': 'SECRET_EXPECTED_123', 'error_log.jsonl': 'GENERIC_FIX_999'}
            for name, value in artifacts.items(): (p / name).write_text(value)
            result = {'metrics': {'A': {'attempt_evidence': [str(p)], 'error': 'bad'}}}
            text, receipt = context.feedback(result, 'A', 1, lambda x: x)
            self.assertIn('a = f()', text)
            self.assertNotIn('SECRET_EXPECTED', text)
            self.assertNotIn('GENERIC_FIX', text)
            self.assertEqual(len(receipt['bindings']), 5)
            with self.assertRaises(ValueError):
                context.feedback({'metrics': {'B': result['metrics']['A']}}, 'B', 1, lambda x: x)

    def test_context_hook_overrides_generic_memory_and_restores_loader(self):
        seen = []
        def load(cfg, name, **kw):
            seen.append(kw)
            return 'system', kw.get('api_body', '') + str(kw.get('known_failures'))
        fake = SimpleNamespace(load=load)
        package = SimpleNamespace(prompts=fake)
        with patch.dict(sys.modules, {'aideal': package, 'aideal.prompts': fake}):
            with runner.prompt_context('ONLY_PREVIOUS_PROGRAM', 'validated alias signature'):
                system, user = fake.load(None, 'aideal/comprehension_write_exec',
                    api_body='DOC', known_failures='GENERIC_GEOTIFF_MEMORY')
            self.assertIs(fake.load, load)
            self.assertIn('ONLY_PREVIOUS_PROGRAM', user)
            self.assertIn('validated alias signature', user)
            self.assertNotIn('GENERIC_GEOTIFF_MEMORY', user)
            self.assertIn(context.INSTRUCTION, user)

    def test_condition_labels_require_installed_treatments(self):
        base = {'schema': 1, 'condition': 'original', 'api_ids': ['A'],
            'runtime': {'status': 'verified', 'files': [{}], 'receipt': {}}}
        base['runtime']['receipt'] = {'path': 'proof'}
        self.assertEqual(runner.validate_spec(base), 'original')
        for condition in ('aliases', 'error_hints', 'combined', 'generated_readme'):
            candidate = deepcopy(base); candidate['condition'] = condition
            with self.assertRaises(ValueError): runner.validate_spec(candidate)
        base['runtime']['native_hints_installed'] = True
        with self.assertRaises(ValueError): runner.validate_spec(base)

    def test_binding_detects_runtime_or_document_change(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / 'source.py'; p.write_text('original')
            record = context.bind(p); context.verify(record)
            p.write_text('changed')
            with self.assertRaises(ValueError): context.verify(record)


if __name__ == '__main__': unittest.main()
