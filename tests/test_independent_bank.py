"""Tests for independent public/private bank controls and freezing."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import tempfile
import unittest

from workflow.ablation import load
from workflow.independent_bank import (
    REVIEW_CHECKS,
    audience_case,
    freeze_independent_bank,
    load_candidate,
    open_independent_freeze,
    open_validation,
    validate_independent_bank,
)


ADAPTER = r'''import json
from pathlib import Path
import sys

request = json.load(sys.stdin)
text = Path(request["program"]["path"]).read_text(encoding="utf-8")
role = request["control_role"]
target = request["required_apis"][0]
execution = "EXECUTION_FAIL" not in text
target_used = target in text
forbidden_ok = all(item not in text for item in request["forbidden_apis"])
if "RESULT=correct" in text:
    oracle = True
elif "RESULT=wrong" in text:
    oracle = False
else:
    oracle = None
payload = {
    "schema": 1,
    "case_id": request["case_id"],
    "control_role": role,
    "execution_pass": execution,
    "oracle_pass": oracle,
    "required_api_pass": target_used,
    "forbidden_api_pass": forbidden_ok,
    "public_feedback": "synthetic checker result",
    "execution": {"returncode": 0 if execution else 1},
}
print(json.dumps(payload))
'''


class IndependentBankTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.write('pinned/source.py', 'SOURCE_REVISION = "rev-1"\n')
        self.adapter = self.write('checker.py', ADAPTER)
        self.oracle = self.write('private/case-1/oracle.json', '{"rule":"private"}\n')
        self.fixture = self.write('private/case-1/input.txt', 'public input value\n')
        self.reference = self.write(
            'private/case-1/reference.py', 'Synthetic.owner.target\nRESULT=correct\n')
        self.wrong = self.write(
            'private/case-1/wrong.py', 'Synthetic.owner.target\nRESULT=wrong\n')
        self.no_target = self.write(
            'private/case-1/no-target.py', 'RESULT=correct\n')
        self.public = self.root / 'public_bank.json'
        self.private = self.root / 'private_bank.json'
        self.manifest = self.root / 'manifest.json'
        self.write_json(self.public, self.public_value())
        self.write_json(self.private, self.private_value())
        self.write_json(self.manifest, self.manifest_value())

    def write(self, relative, text):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')
        return path

    @staticmethod
    def write_json(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf-8')

    def public_value(self):
        return {
            'schema': 1, 'visibility': 'public', 'library': 'Synthetic',
            'source_revision': 'rev-1',
            'cases': [{
                'id': 'case-1', 'kind': 'micro', 'difficulty': 'easy',
                'task': {
                    'goal': 'Compute the transformed value.',
                    'input_contract': 'Use the provided scalar input fixture.',
                    'output_contract': 'Print one integer result.',
                },
                'fixture_roles': [{'role': 'input', 'description': 'One public scalar.'}],
                'required_apis': ['Synthetic.owner.target'],
                'forbidden_apis': ['Synthetic.forbidden'],
            }],
        }

    def private_value(self):
        return {
            'schema': 1, 'visibility': 'private', 'library': 'Synthetic',
            'source_revision': 'rev-1',
            'cases': [{
                'id': 'case-1', 'oracle': 'private/case-1/oracle.json',
                'fixtures': {'input': 'private/case-1/input.txt'},
                'support_artifacts': {},
                'reference_program': 'private/case-1/reference.py',
                'wrong_output_programs': ['private/case-1/wrong.py'],
                'no_target_programs': ['private/case-1/no-target.py'],
            }],
        }

    def manifest_value(self):
        return {
            'schema': 1, 'status': 'candidate', 'library': 'Synthetic',
            'source_revision': 'rev-1',
            'source_artifacts': ['pinned/source.py'],
            'public_bank': 'public_bank.json', 'private_bank': 'private_bank.json',
            'adapter': {'command': [sys.executable, 'checker.py'],
                        'artifacts': ['checker.py'], 'timeout_seconds': 5},
        }

    def validate(self, name):
        output = self.root / name
        result = validate_independent_bank(self.manifest, output)
        return output / 'VALIDATION.json', result

    def test_public_projection_never_opens_or_returns_private_evidence(self):
        case = audience_case(self.public, 'case-1')
        rendered = json.dumps(case)
        self.assertNotIn('oracle', rendered)
        self.assertNotIn(str(self.reference), rendered)
        self.private.unlink()
        self.assertEqual('case-1', audience_case(self.public, 'case-1')['id'])

    def test_public_projection_rejects_extra_private_style_fields(self):
        value = self.public_value()
        value['cases'][0]['oracle'] = 'should-never-be-delivered'
        self.write_json(self.public, value)
        with self.assertRaisesRegex(ValueError, 'unexpected or missing fields'):
            audience_case(self.public, 'case-1')

    def test_three_control_roles_pass_without_provider_calls(self):
        receipt_path, receipt = self.validate('validation-1')
        self.assertEqual('controls_passed_pending_human_review', receipt['status'])
        self.assertEqual(0, receipt['provider_calls'])
        self.assertEqual(3, receipt['control_count'])
        self.assertEqual({'reference', 'wrong_output', 'no_target'},
                         {item['control_role'] for item in receipt['controls']})
        self.assertEqual(receipt['receipt_sha256'], open_validation(receipt_path)['receipt_sha256'])

    def test_wrong_output_must_fail_oracle(self):
        self.wrong.write_text('Synthetic.owner.target\nRESULT=correct\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'expected oracle_pass=False'):
            validate_independent_bank(self.manifest, self.root / 'bad-wrong')
        self.assertFalse((self.root / 'bad-wrong/VALIDATION.json').exists())

    def test_no_target_control_must_not_reach_required_api(self):
        self.no_target.write_text('Synthetic.owner.target\nRESULT=correct\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'expected required_api_pass=False'):
            validate_independent_bank(self.manifest, self.root / 'bad-target')

    def test_public_contract_cannot_name_private_artifact(self):
        value = self.public_value()
        value['cases'][0]['task']['output_contract'] = 'Compare against oracle.json.'
        self.write_json(self.public, value)
        with self.assertRaisesRegex(ValueError, 'public bank exposes'):
            load_candidate(self.manifest)

    def test_fixture_roles_and_public_private_ids_must_match(self):
        value = self.private_value()
        value['cases'][0]['fixtures'] = {'different_role': 'private/case-1/input.txt'}
        self.write_json(self.private, value)
        with self.assertRaisesRegex(ValueError, 'fixture bindings'):
            load_candidate(self.manifest)

    def test_freeze_requires_two_validations_and_exact_human_review(self):
        first_path, first = self.validate('validation-1')
        second_path, second = self.validate('validation-2')
        candidate = load_candidate(self.manifest)
        review = self.root / 'REVIEW.json'
        self.write_json(review, {
            'schema': 1, 'decision': 'approve',
            'candidate_sha256': candidate['candidate_sha256'],
            'validation_receipt_sha256s': [first['receipt_sha256'], second['receipt_sha256']],
            'human_decision_reference': 'review-log-entry-001',
            'checks': {name: True for name in REVIEW_CHECKS},
        })
        output = self.root / 'freeze'
        frozen = freeze_independent_bank(
            self.manifest, [first_path, second_path], review, output)
        verified = open_independent_freeze(output / 'frozen.json')
        self.assertEqual(frozen['freeze_sha256'], verified['freeze_sha256'])
        self.assertEqual(0, verified['provider_calls'])
        self.assertNotEqual(self.public.resolve(), Path(verified['public_bank']['path']))

    def test_freeze_rejects_one_validation_or_stale_candidate(self):
        first_path, first = self.validate('validation-1')
        candidate = load_candidate(self.manifest)
        review = self.root / 'REVIEW.json'
        self.write_json(review, {
            'schema': 1, 'decision': 'approve',
            'candidate_sha256': candidate['candidate_sha256'],
            'validation_receipt_sha256s': [first['receipt_sha256']],
            'human_decision_reference': 'review-log-entry-001',
            'checks': {name: True for name in REVIEW_CHECKS},
        })
        with self.assertRaisesRegex(ValueError, 'two clean'):
            freeze_independent_bank(
                self.manifest, [first_path], review, self.root / 'freeze-one')
        self.source.write_text('changed\n', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'validation input|changed'):
            open_validation(first_path)

    def test_changed_private_oracle_or_fixture_invalidates_validation(self):
        receipt, _ = self.validate('validation-1')
        for path in (self.oracle, self.fixture):
            original = path.read_bytes()
            path.write_bytes(original + b'changed')
            with self.subTest(path=path), self.assertRaisesRegex(
                    ValueError, 'validation input or evidence changed'):
                open_validation(receipt)
            path.write_bytes(original)
        self.assertEqual('controls_passed_pending_human_review',
                         open_validation(receipt)['status'])


if __name__ == '__main__':
    unittest.main()
