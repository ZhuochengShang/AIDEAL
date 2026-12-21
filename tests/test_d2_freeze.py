"""Offline tests for versioned, contamination-safe D2 freezing."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest

import yaml

from workflow.ablation import bind, load
from workflow.d2_freeze import freeze_d2, open_d2_freeze, validate_contract
from workflow.evaluation_setup import read_config


class D2FreezeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.write('source.txt', 'pinned source revision contents')
        self.d1 = self.write('D1.md', '# D1\nGenerated documentation.')
        self.d2 = self.write('candidate-D2.md', '# D2\nRevised from development evidence.')
        self.original = self.write('original.md', '# Original')
        self.dev_bank, self.dev_ids = self.make_bank('development', [('dev_case_01', 'micro')])
        self.held_bank, self.held_ids = self.make_bank(
            'held_out', [('held_micro_01', 'micro'), ('held_puzzle_01', 'puzzle')])
        self.failure = self.write('development/failure.json', '{"case":"dev_case_01","status":"fail"}')
        self.prompt = self.write('authoring/prompt.txt', 'Diagnose the supplied development failure.')
        self.request = self.write('authoring/request.json', '{"development":"dev_case_01"}')
        self.response = self.write('authoring/response.json', '{"revision":"candidate-D2.md"}')
        self.usage = self.write('authoring/usage.json', '{"input_tokens":10,"output_tokens":4}')
        self.example_check = self.write('validation/example.json', '{"status":"pass"}')
        self.build_check = self.write('validation/build.json', '{"status":"pass"}')
        self.contract = self.root / 'D2_SPLIT_CONTRACT.json'
        self.write_contract(self.contract_value())

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    def make_bank(self, split, cases):
        root = self.root / split
        records = []
        for case_id, kind in cases:
            private = root / case_id
            private.mkdir(parents=True, exist_ok=True)
            fields = {}
            for name, suffix in (('oracle', 'oracle.json'), ('reference', 'reference.txt')):
                path = private / suffix
                path.write_text(f'{split}:{case_id}:{name}', encoding='utf-8')
                fields[name] = str(path.relative_to(root))
            wrong = private / 'wrong.txt'
            wrong.write_text(f'{split}:{case_id}:wrong', encoding='utf-8')
            no_target = private / 'no-target.txt'
            no_target.write_text(f'{split}:{case_id}:no-target', encoding='utf-8')
            fixture = private / 'fixture.dat'
            fixture.write_text(f'{split}:{case_id}:fixture', encoding='utf-8')
            records.append({'id': case_id, 'kind': kind, 'split': split,
                            'target_apis': ['f'], 'prompt': f'Compute {case_id}.',
                            'oracle': fields['oracle'], 'reference': fields['reference'],
                            'negative_controls': [str(wrong.relative_to(root))],
                            'target_negative_controls': [str(no_target.relative_to(root))],
                            'fixtures': [str(fixture.relative_to(root))]})
        path = root / 'bank.json'
        path.write_text(json.dumps({'api_names': ['f'], 'cases': records}), encoding='utf-8')
        return path, [case_id for case_id, _ in cases]

    def contract_value(self):
        return {
            'schema': 1, 'status': 'ready_to_freeze', 'library': 'Synthetic',
            'source_revision': 'synthetic-revision', 'source_artifacts': [bind(self.source)],
            'd1_documents': [bind(self.d1)],
            'development': {'bank': bind(self.dev_bank), 'case_ids': self.dev_ids,
                            'failure_evidence': [bind(self.failure)],
                            'maximum_audience_repairs': 2},
            'held_out': {'bank': bind(self.held_bank), 'case_ids': self.held_ids,
                         'exposed_to_d2_author': False},
            'separation_checks': {
                'case_ids_disjoint': True, 'oracle_paths_disjoint': True,
                'fixture_roles_reviewed': True, 'held_out_failures_absent': True,
                'held_out_answers_absent': True},
            'authoring': {'prompt_artifacts': [bind(self.prompt)],
                          'model': 'synthetic:author',
                          'request_receipts': [bind(self.request)],
                          'response_receipts': [bind(self.response)],
                          'usage_receipts': [bind(self.usage)]},
            'd2_documents': [bind(self.d2)],
            'validation': {'example_checks': [bind(self.example_check)],
                           'build_checks': [bind(self.build_check)], 'status': 'passed'},
            'freeze': {'status': 'pending', 'd2_sha256': None, 'receipt': None},
        }

    def write_contract(self, value):
        self.contract.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')

    def freeze(self):
        output = self.root / 'freeze'
        result = freeze_d2(self.contract, output)
        return output, result

    def test_freeze_preserves_d1_and_verifies_all_bindings(self):
        before = self.d1.read_bytes()
        output, result = self.freeze()
        frozen = open_d2_freeze(result['frozen'])
        self.assertEqual(before, self.d1.read_bytes())
        self.assertEqual('frozen', frozen['status'])
        self.assertEqual(self.dev_ids, frozen['development']['case_ids'])
        self.assertEqual(self.held_ids, frozen['held_out']['case_ids'])
        copied = Path(frozen['d2_documents'][0]['path'])
        self.assertTrue(copied.is_relative_to(output.resolve()))
        self.assertEqual(self.d2.read_bytes(), copied.read_bytes())
        self.assertNotEqual(self.d1.resolve(), copied.resolve())

    def test_changed_source_d1_or_development_evidence_invalidates_freeze(self):
        _, result = self.freeze()
        for path in (self.source, self.d1, self.failure):
            original = path.read_bytes()
            path.write_bytes(original + b'changed')
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, 'changed|missing'):
                open_d2_freeze(result['frozen'])
            path.write_bytes(original)
        self.assertEqual('frozen', open_d2_freeze(result['frozen'])['status'])

    def test_case_id_overlap_is_rejected(self):
        value = self.contract_value()
        bank = load(self.held_bank)
        bank['cases'][0]['id'] = self.dev_ids[0]
        self.held_bank.write_text(json.dumps(bank), encoding='utf-8')
        value['held_out']['bank'] = bind(self.held_bank)
        value['held_out']['case_ids'][0] = self.dev_ids[0]
        self.write_contract(value)
        with self.assertRaisesRegex(ValueError, 'IDs overlap'):
            validate_contract(self.contract)

    def test_same_private_bytes_under_another_path_are_rejected(self):
        dev_fixture = self.root / 'development/dev_case_01/fixture.dat'
        held_fixture = self.root / 'held_out/held_micro_01/fixture.dat'
        held_fixture.write_bytes(dev_fixture.read_bytes())
        with self.assertRaisesRegex(ValueError, 'fixtures/oracles overlap'):
            validate_contract(self.contract)

    def test_authoring_receipt_cannot_name_held_out_case_or_path(self):
        value = self.contract_value()
        self.request.write_text('accidentally used held_puzzle_01', encoding='utf-8')
        value['authoring']['request_receipts'] = [bind(self.request)]
        self.write_contract(value)
        with self.assertRaisesRegex(ValueError, 'exposes held-out'):
            validate_contract(self.contract)

    def test_d2_cannot_overwrite_or_duplicate_d1(self):
        value = self.contract_value()
        value['d2_documents'] = [bind(self.d1)]
        self.write_contract(value)
        with self.assertRaisesRegex(ValueError, 'must not overwrite'):
            validate_contract(self.contract)
        candidate = self.write('copy-of-D1.md', self.d1.read_text())
        value['d2_documents'] = [bind(candidate)]
        self.write_contract(value)
        with self.assertRaisesRegex(ValueError, 'do not contain a revised'):
            validate_contract(self.contract)

    def test_existing_output_is_never_overwritten(self):
        output, result = self.freeze()
        before = Path(result['frozen']).read_bytes()
        with self.assertRaisesRegex(ValueError, 'already exists'):
            freeze_d2(self.contract, output)
        self.assertEqual(before, Path(result['frozen']).read_bytes())

    def evaluation_config(self, frozen):
        adapter = self.write('evaluation/adapter.py', 'raise SystemExit("not called")')
        model = self.write('evaluation/model.py', 'raise SystemExit("not called")')
        d2_document = load(frozen)['d2_documents'][0]['path']
        return {'readme_evaluation': {
            'design': 'd2_followup', 'd2_freeze': str(frozen),
            'development_case_ids': self.dev_ids, 'bank': str(self.held_bank),
            'documents': {'Original README': [str(self.original)],
                          'Generated README': [str(self.d1)],
                          'Repaired README': [d2_document]},
            'adapter': {'command': ['python3', str(adapter)], 'artifacts': [str(adapter)]},
            'model': {'name': 'synthetic', 'command': ['python3', str(model)],
                      'artifacts': [str(model)]},
            'source': {'revision': 'synthetic-revision', 'artifacts': [str(self.source)]},
            'common': {'temperature': 0, 'max_output_tokens': 100,
                       'provider_attempt_limit': 1, 'execution_timeout_s': 5,
                       'provider_timeout_s': 5, 'max_snippet_fixes': 2,
                       'trial_ids': ['trial_01']},
            'holdout_review': 'Synthetic disjoint development and held-out banks.'}}

    def test_fresh_evaluation_must_match_frozen_d1_d2_source_and_split(self):
        output, result = self.freeze()
        frozen = Path(result['frozen'])
        config = self.evaluation_config(frozen)
        path = self.root / 'evaluation/study.yaml'
        path.write_text(yaml.safe_dump(config), encoding='utf-8')
        payload = read_config(path)
        self.assertEqual(str(frozen), payload['config']['d2_freeze'])

        for field, replacement, message in (
                ('development_case_ids', ['different_dev'], 'development IDs'),
                ('source.revision', 'another-revision', 'source revision')):
            changed = deepcopy(config)
            target = changed['readme_evaluation']
            keys = field.split('.')
            for key in keys[:-1]:
                target = target[key]
            target[keys[-1]] = replacement
            path.write_text(yaml.safe_dump(changed), encoding='utf-8')
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, message):
                read_config(path)

        changed = deepcopy(config)
        other = self.write('evaluation/not-D2.md', 'different document')
        changed['readme_evaluation']['documents']['Repaired README'] = [str(other)]
        path.write_text(yaml.safe_dump(changed), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'frozen D2'):
            read_config(path)

    def test_d2_followup_cannot_run_without_its_freeze_receipt(self):
        _, result = self.freeze()
        config = self.evaluation_config(Path(result['frozen']))
        config['readme_evaluation'].pop('d2_freeze')
        path = self.root / 'evaluation/missing-d2.yaml'
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(yaml.safe_dump(config), encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'requires a frozen D2'):
            read_config(path)


if __name__ == '__main__':
    unittest.main()
