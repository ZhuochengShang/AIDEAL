import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from workflow.sql_aliases import (alias_authoring_request, build_alias_treatment,
                                  load_registration_origins, prepare_alias_authoring,
                                  prepare_alias_candidate, run_alias_authoring_request,
                                  validate_alias_proposals, verify_alias_authoring)


def sha(data):
    if isinstance(data, str):
        data = data.encode()
    return hashlib.sha256(data).hexdigest()


class SqlAliasTreatmentTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(); self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / 'source'; self.source.mkdir()
        self.text = '''pub fn st_area_udf() -> SedonaScalarUDF {
    SedonaScalarUDF::new("st_area", kernels(), Volatility::Immutable)
}
'''
        path = self.source / 'rust/st_area.rs'; path.parent.mkdir(); path.write_text(self.text)
        binding = {'defining_file': 'rust/st_area.rs',
                   'defining_owner': 'sedona_geo::st_area::st_area_udf', 'line': 1,
                   'start': 0, 'end': len(self.text.encode()), 'source_sha256': sha(self.text),
                   'source_span_sha256': sha(self.text),
                   'binding_kind': 'registered_owned_udf_constructor'}
        self.audit = self.root / 'registration-origin.json'
        self.audit.write_text(json.dumps({'schema': 2, 'kind': 'registered_sql_origin_audit',
            'source_commit': 'a' * 40, 'records': [{'api_id': 'sql:ST_Area', 'name': 'ST_Area',
            'signature': 'ST_Area(geometry) -> double', 'registration_kind': 'scalar',
            'selection_status': 'selected', 'origin_status': 'owned_registration_source_bound',
            'source_registration_bindings': [binding]}]}))

    def response(self, name='ST_SurfaceArea'):
        return {'schema_version': 1, 'aliases': [{'name': name,
                'target_function': 'sql:ST_Area', 'rationale': 'Makes the measure explicit.'}]}

    def test_source_bound_request_never_asks_model_for_rust(self):
        targets = load_registration_origins(self.audit, self.source, expected_revision='a' * 40)
        request = alias_authoring_request(targets)
        self.assertIn('Do not write Rust', request['system'])
        self.assertNotIn('source', json.dumps(request['user']).casefold())
        self.assertEqual(['sql:ST_Area'], [row['api_id'] for row in request['user']['apis']])

    def test_alias_metadata_is_case_insensitive_and_source_targeted(self):
        targets = load_registration_origins(self.audit, self.source)
        aliases = validate_alias_proposals(self.response(), targets, registered_names=['ST_Length'])
        self.assertEqual('st_surfacearea', aliases[0]['name'])
        with self.assertRaisesRegex(ValueError, 'collides'):
            validate_alias_proposals(self.response('st_length'), targets, registered_names=['ST_Length'])
        with self.assertRaisesRegex(ValueError, 'verified model input'):
            value = self.response(); value['aliases'][0]['target_function'] = 'sql:ST_Length'
            validate_alias_proposals(value, targets)

    def test_constructor_gets_deterministic_with_aliases_edit(self):
        treatment = build_alias_treatment(self.audit, self.source, self.response(),
                                          expected_revision='a' * 40)
        source = treatment['files']['rust/st_area.rs']['content']
        self.assertIn('SedonaScalarUDF::new("st_area", kernels(), Volatility::Immutable)'
                      '.with_aliases(vec!["st_surfacearea".to_string()])', source)
        self.assertTrue(treatment['requires_native_build_and_paired_execution_validation'])
        self.assertEqual('append_with_aliases', treatment['proofs'][0]['edit'])

    def test_existing_alias_vector_is_extended_without_rewriting_constructor(self):
        text = '''pub fn st_area_udf() -> SedonaScalarUDF {
    let udf = SedonaScalarUDF::new("st_area", kernels(), Volatility::Immutable);
    udf.with_aliases(vec!["st_oldarea".to_string()])
}
'''
        path = self.source / 'rust/st_area.rs'; path.write_text(text)
        audit = json.loads(self.audit.read_text()); binding = audit['records'][0]['source_registration_bindings'][0]
        binding.update(start=0, end=len(text.encode()), source_sha256=sha(text), source_span_sha256=sha(text))
        self.audit.write_text(json.dumps(audit))
        source = build_alias_treatment(self.audit, self.source, self.response())['files']['rust/st_area.rs']['content']
        self.assertIn('vec!["st_oldarea".to_string(), "st_surfacearea".to_string()]', source)

    def test_origin_uses_character_offsets_when_file_has_unicode(self):
        prefix = '// café\n'
        path = self.source / 'rust/st_area.rs'; path.write_text(prefix + self.text)
        audit = json.loads(self.audit.read_text()); binding = audit['records'][0]['source_registration_bindings'][0]
        binding.update(start=len(prefix), end=len(prefix) + len(self.text),
                       source_sha256=sha(path.read_bytes()), source_span_sha256=sha(self.text))
        self.audit.write_text(json.dumps(audit))
        source = build_alias_treatment(self.audit, self.source, self.response())['files']['rust/st_area.rs']['content']
        self.assertTrue(source.startswith(prefix))
        self.assertIn('with_aliases', source)

    def test_changed_source_and_unsupported_return_shape_fail_closed(self):
        path = self.source / 'rust/st_area.rs'; path.write_text(self.text + '// changed\n')
        with self.assertRaisesRegex(ValueError, 'differs'):
            load_registration_origins(self.audit, self.source)
        path.write_text('pub fn st_area_udf() -> SedonaScalarUDF { build(); }\n')
        audit = json.loads(self.audit.read_text()); text = path.read_text(); binding = audit['records'][0]['source_registration_bindings'][0]
        binding.update(start=0, end=len(text.encode()), source_sha256=sha(text), source_span_sha256=sha(text))
        self.audit.write_text(json.dumps(audit))
        with self.assertRaisesRegex(ValueError, 'returned expression'):
            build_alias_treatment(self.audit, self.source, self.response())

    def test_frozen_request_provider_result_and_local_candidate_are_auditable(self):
        readiness_root = self.root / 'readiness'
        failures = [
            {'api_id': 'sql:ST_Area', 'diagnostic': 'Unknown function st_surfacearea'}
        ]
        failure_path = self.root / 'development-failures.json'
        failure_path.write_text(json.dumps(failures))
        prepared = prepare_alias_authoring(
            self.audit, self.source, failures, readiness_root,
            expected_revision='a' * 40,
            development_failures_path=failure_path)
        readiness = verify_alias_authoring(prepared['readiness'])
        self.assertEqual(1, readiness['eligible_targets'])
        self.assertEqual(0, readiness['provider_calls'])
        self.assertEqual(failure_path.resolve(),
                         Path(readiness['development_failures']['path']))

        provider = self.root / 'provider.py'
        response = self.response()
        provider.write_text(
            'import json,sys\n'
            'request=json.load(sys.stdin)\n'
            f'code={json.dumps(json.dumps(response))}\n'
            'print(json.dumps({"code":code,"finish_reason":"STOP",'
            '"usage":{"input_tokens":17,"output_tokens":9}}))\n')
        authored = run_alias_authoring_request(
            prepared['readiness'], [sys.executable, str(provider)],
            self.root / 'authoring', timeout_s=30)
        self.assertEqual('response_validated_source_unchanged', authored['status'])
        self.assertEqual({'input_tokens': 17, 'output_tokens': 9}, authored['usage'])

        candidate = prepare_alias_candidate(
            prepared['readiness'], self.root / 'authoring/AUTHORING.json',
            self.root / 'candidate')
        self.assertEqual(1, candidate['aliases'])
        manifest = json.loads((self.root / 'candidate/CANDIDATE.json').read_text())
        self.assertEqual('unvalidated', manifest['status'])
        self.assertTrue(manifest['requires_native_build'])
        edited = self.root / 'candidate/source/rust/st_area.rs'
        self.assertIn('with_aliases', edited.read_text())
        self.assertEqual(self.text, (self.source / 'rust/st_area.rs').read_text())

    def test_failure_evidence_must_match_and_remain_unchanged(self):
        failures = [{'api_id': 'sql:ST_Area', 'diagnostic': 'failed'}]
        path = self.root / 'failures.json'
        path.write_text(json.dumps(failures))
        with self.assertRaisesRegex(ValueError, 'differs from the model request'):
            prepare_alias_authoring(
                self.audit, self.source, [], self.root / 'mismatch',
                expected_revision='a' * 40, development_failures_path=path)

        prepared = prepare_alias_authoring(
            self.audit, self.source, failures, self.root / 'bound-readiness',
            expected_revision='a' * 40, development_failures_path=path)
        path.write_text('[]\n')
        with self.assertRaisesRegex(ValueError, 'Changed or unsafe'):
            verify_alias_authoring(prepared['readiness'])

    def test_empty_alias_response_is_recorded_without_creating_a_treatment(self):
        prepared = prepare_alias_authoring(
            self.audit, self.source, [], self.root / 'readiness-empty',
            expected_revision='a' * 40)
        provider = self.root / 'provider-empty.py'
        provider.write_text(
            'import json,sys\njson.load(sys.stdin)\n'
            'print(json.dumps({"code":"{\\"schema_version\\":1,\\"aliases\\":[]}",'
            '"finish_reason":"STOP","usage":{"input_tokens":1,"output_tokens":1}}))\n')
        authored = run_alias_authoring_request(
            prepared['readiness'], [sys.executable, str(provider)],
            self.root / 'authoring-empty', timeout_s=30)
        self.assertEqual('validated_no_alias_proposed', authored['status'])
        with self.assertRaisesRegex(ValueError, 'nonempty'):
            prepare_alias_candidate(
                prepared['readiness'], self.root / 'authoring-empty/AUTHORING.json',
                self.root / 'candidate-empty')


if __name__ == '__main__':
    unittest.main()
