"""Author, control-check, review, and freeze independent evaluation banks.

The public task contract and the private correctness evidence are deliberately
stored in different files.  Audience requests may read only the public file.
This module makes no provider calls: it runs trusted checker adapters against
reference, wrong-output, and no-target programs, then records hash-bound
evidence for human review.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .ablation import bind, digest, file_hash, load, verify_artifact
from .execution import atomic_json, invoke


SCHEMA = 1
DIFFICULTIES = {'easy', 'medium', 'hard'}
KINDS = {'micro', 'puzzle'}
REVIEW_CHECKS = (
    'task_contract_clear',
    'oracle_independent',
    'fixture_roles_correct',
    'required_forbidden_apis_correct',
    'private_answers_absent_from_public_contract',
)
CONTROL_EXPECTATIONS = {
    'reference': {'execution_pass': True, 'oracle_pass': True,
                  'required_api_pass': True, 'forbidden_api_pass': True},
    'wrong_output': {'execution_pass': True, 'oracle_pass': False,
                     'required_api_pass': True, 'forbidden_api_pass': True},
    'no_target': {'execution_pass': True, 'oracle_pass': True,
                  'required_api_pass': False, 'forbidden_api_pass': True},
}


def _mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f'{name}: expected a mapping')
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name}: expected a nonempty string')
    return value


def _strings(value, name, *, allow_empty=False):
    if (not isinstance(value, list) or (not value and not allow_empty)
            or any(not isinstance(item, str) or not item.strip() for item in value)):
        raise ValueError(f'{name}: expected a list of nonempty strings')
    if len(value) != len(set(value)):
        raise ValueError(f'{name}: duplicate values')
    return list(value)


def _safe_id(value, name):
    value = _text(value, name)
    if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', value) is None:
        raise ValueError(f'{name}: unsafe identifier {value!r}')
    return value


def _resolved_file(base, value, name, *, contained=False):
    raw = Path(_text(value, name)).expanduser()
    path = (base / raw).resolve() if not raw.is_absolute() else raw.resolve()
    if not path.is_file():
        raise ValueError(f'{name}: missing file {path}')
    if contained and not path.is_relative_to(base):
        raise ValueError(f'{name}: file must remain inside candidate directory')
    return path


def _bound_files(base, values, name, *, contained=False, allow_empty=False):
    paths = _strings(values, name, allow_empty=allow_empty)
    refs = [bind(_resolved_file(base, value, f'{name}[{index}]', contained=contained))
            for index, value in enumerate(paths)]
    resolved = [ref['path'] for ref in refs]
    if len(resolved) != len(set(resolved)):
        raise ValueError(f'{name}: duplicate files')
    return refs


def _fixture_roles(value, case_id):
    if not isinstance(value, list) or not value:
        raise ValueError(f'{case_id}: fixture_roles must be nonempty')
    roles = []
    for index, item in enumerate(value):
        item = _mapping(item, f'{case_id}: fixture role {index}')
        if set(item) != {'role', 'description'}:
            raise ValueError(f'{case_id}: fixture role needs exactly role and description')
        role = _safe_id(item['role'], f'{case_id}: fixture role')
        roles.append({'role': role,
                      'description': _text(item['description'], f'{case_id}: fixture description')})
    if len(roles) != len({item['role'] for item in roles}):
        raise ValueError(f'{case_id}: duplicate fixture roles')
    return roles


def _public_bank(path, library, source_revision):
    bank = _mapping(load(path), 'public bank')
    if bank.get('schema') != SCHEMA or bank.get('visibility') != 'public':
        raise ValueError('public bank must use schema 1 and visibility=public')
    if bank.get('library') != library or bank.get('source_revision') != source_revision:
        raise ValueError('public bank identity differs from manifest')
    cases = bank.get('cases')
    if not isinstance(cases, list) or not cases:
        raise ValueError('public bank must contain cases')
    normalized, ids = [], []
    for index, raw in enumerate(cases):
        raw = _mapping(raw, f'public case {index}')
        if set(raw) != {'id', 'kind', 'difficulty', 'task', 'fixture_roles',
                       'required_apis', 'forbidden_apis'}:
            raise ValueError(f'public case {index}: unexpected or missing fields')
        case_id = _safe_id(raw['id'], 'public case ID')
        ids.append(case_id)
        kind = raw.get('kind')
        if kind not in KINDS:
            raise ValueError(f'{case_id}: kind must be micro or puzzle')
        difficulty = raw.get('difficulty')
        if difficulty not in DIFFICULTIES:
            raise ValueError(f'{case_id}: invalid difficulty')
        task = _mapping(raw.get('task'), f'{case_id}: task')
        if set(task) != {'goal', 'input_contract', 'output_contract'}:
            raise ValueError(f'{case_id}: task needs goal, input_contract, output_contract')
        task = {name: _text(task[name], f'{case_id}: {name}') for name in task}
        required = _strings(raw.get('required_apis'), f'{case_id}: required_apis')
        forbidden = _strings(raw.get('forbidden_apis'), f'{case_id}: forbidden_apis',
                             allow_empty=True)
        if set(required) & set(forbidden):
            raise ValueError(f'{case_id}: API cannot be both required and forbidden')
        if kind == 'micro' and len(required) != 1:
            raise ValueError(f'{case_id}: a microtask must require exactly one API')
        normalized.append({**raw, 'task': task,
                           'fixture_roles': _fixture_roles(raw['fixture_roles'], case_id),
                           'required_apis': required, 'forbidden_apis': forbidden})
    if len(ids) != len(set(ids)):
        raise ValueError('public bank has duplicate case IDs')
    return {'schema': SCHEMA, 'visibility': 'public', 'library': library,
            'source_revision': source_revision, 'cases': normalized}


def _private_case(base, raw, public_case):
    case_id = public_case['id']
    raw = _mapping(raw, f'private case {case_id}')
    if set(raw) != {'id', 'oracle', 'fixtures', 'support_artifacts', 'reference_program',
                   'wrong_output_programs', 'no_target_programs'}:
        raise ValueError(f'{case_id}: unexpected or missing private fields')
    if raw.get('id') != case_id:
        raise ValueError(f'{case_id}: public/private case order or ID differs')
    fixtures = _mapping(raw.get('fixtures'), f'{case_id}: fixtures')
    expected_roles = {item['role'] for item in public_case['fixture_roles']}
    if set(fixtures) != expected_roles:
        raise ValueError(f'{case_id}: fixture bindings do not match public roles')
    fixture_refs = {role: bind(_resolved_file(base, value, f'{case_id}: fixture {role}',
                                              contained=True))
                    for role, value in fixtures.items()}
    support = _mapping(raw.get('support_artifacts'), f'{case_id}: support_artifacts')
    support_refs = {}
    for name, value in support.items():
        name = _safe_id(name, f'{case_id}: support artifact name')
        support_refs[name] = bind(_resolved_file(
            base, value, f'{case_id}: support artifact {name}', contained=True))
    return {
        'id': case_id,
        'oracle': bind(_resolved_file(base, raw['oracle'], f'{case_id}: oracle', contained=True)),
        'fixtures': fixture_refs,
        'support_artifacts': support_refs,
        'reference_program': bind(_resolved_file(
            base, raw['reference_program'], f'{case_id}: reference', contained=True)),
        'wrong_output_programs': _bound_files(
            base, raw['wrong_output_programs'], f'{case_id}: wrong outputs', contained=True),
        'no_target_programs': _bound_files(
            base, raw['no_target_programs'], f'{case_id}: no-target controls', contained=True),
    }


def _private_bank(path, public):
    base = path.parent.resolve()
    bank = _mapping(load(path), 'private bank')
    if bank.get('schema') != SCHEMA or bank.get('visibility') != 'private':
        raise ValueError('private bank must use schema 1 and visibility=private')
    if (bank.get('library') != public['library']
            or bank.get('source_revision') != public['source_revision']):
        raise ValueError('private bank identity differs from public bank')
    cases = bank.get('cases')
    if not isinstance(cases, list) or len(cases) != len(public['cases']):
        raise ValueError('private bank must match every public case exactly')
    return {'schema': SCHEMA, 'visibility': 'private', 'library': public['library'],
            'source_revision': public['source_revision'],
            'cases': [_private_case(base, raw, public_case)
                      for raw, public_case in zip(cases, public['cases'])]}


def _command(base, adapter):
    adapter = _mapping(adapter, 'adapter')
    if set(adapter) != {'command', 'artifacts', 'timeout_seconds'}:
        raise ValueError('adapter needs exactly command, artifacts, and timeout_seconds')
    command = _strings(adapter['command'], 'adapter command')
    artifacts = _bound_files(base, adapter['artifacts'], 'adapter artifacts')
    allowed_artifacts = {item['path'] for item in artifacts}
    executable = Path(command[0]).expanduser().resolve()
    if not executable.is_file():
        raise ValueError('adapter executable must be an absolute existing file')
    resolved = [str(executable)]
    for index, item in enumerate(command[1:], 1):
        candidate = Path(item).expanduser()
        if item.startswith('-'):
            resolved.append(item)
        elif candidate.is_absolute() or '/' in item or (base / candidate).is_file():
            path = _resolved_file(base, item, f'adapter command[{index}]')
            if str(path) not in allowed_artifacts:
                raise ValueError('every adapter command file must be a bound adapter artifact')
            resolved.append(str(path))
        else:
            resolved.append(item)
    timeout = adapter['timeout_seconds']
    if type(timeout) not in (int, float) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError('adapter timeout_seconds must be positive')
    return {'command': resolved,
            'artifacts': artifacts,
            'timeout_seconds': timeout}


def load_candidate(manifest_path):
    """Validate and bind one candidate without executing a checker."""
    manifest_path = Path(manifest_path).resolve()
    base = manifest_path.parent
    raw = _mapping(load(manifest_path), 'candidate manifest')
    if raw.get('schema') != SCHEMA or raw.get('status') != 'candidate':
        raise ValueError('manifest must have schema 1 and status=candidate')
    library = _text(raw.get('library'), 'library')
    revision = _text(raw.get('source_revision'), 'source_revision')
    expected = {'schema', 'status', 'library', 'source_revision', 'source_artifacts',
                'public_bank', 'private_bank', 'adapter'}
    if set(raw) != expected:
        raise ValueError('candidate manifest has unexpected or missing fields')
    public_path = _resolved_file(base, raw['public_bank'], 'public_bank', contained=True)
    private_path = _resolved_file(base, raw['private_bank'], 'private_bank', contained=True)
    if public_path == private_path:
        raise ValueError('public and private banks must be separate files')
    public = _public_bank(public_path, library, revision)
    private = _private_bank(private_path, public)
    source = _bound_files(base, raw['source_artifacts'], 'source_artifacts')
    adapter = _command(base, raw['adapter'])
    candidate = {
        'schema': SCHEMA, 'library': library, 'source_revision': revision,
        'manifest': bind(manifest_path), 'public_bank': bind(public_path),
        'private_bank': bind(private_path), 'source_artifacts': source,
        'adapter': adapter, 'public': public, 'private': private,
    }
    candidate['private_artifacts'] = _private_refs(candidate)
    _assert_no_public_leak(public_path, candidate)
    candidate['candidate_sha256'] = _candidate_digest(candidate)
    return candidate


def _candidate_digest(candidate):
    """Logical input fingerprint shared by repeated clean validations."""
    value = {key: candidate[key] for key in ('library', 'source_revision', 'manifest',
                                             'public_bank', 'private_bank',
                                             'source_artifacts', 'private_artifacts')}
    value['adapter'] = candidate['adapter']
    return digest(value)


def _private_refs(candidate):
    refs = []
    for case in candidate['private']['cases']:
        refs.extend([case['oracle'], case['reference_program']])
        refs.extend(case['fixtures'].values())
        refs.extend(case['support_artifacts'].values())
        refs.extend(case['wrong_output_programs'])
        refs.extend(case['no_target_programs'])
    return refs


def _assert_no_public_leak(public_path, candidate):
    """Reject literal private paths or distinctive private filenames in public JSON."""
    text = public_path.read_text(encoding='utf-8')
    for ref in _private_refs(candidate):
        path = Path(ref['path'])
        tokens = {str(path), path.name}
        for token in tokens:
            if token and token in text:
                raise ValueError('public bank exposes a private evidence path or filename')


def audience_case(public_bank_path, case_id):
    """Return only public fields for an audience request; never open the private bank."""
    bank = _mapping(load(public_bank_path), 'public bank')
    if bank.get('visibility') != 'public':
        raise ValueError('audience_case accepts only a public bank')
    public = _public_bank(Path(public_bank_path), bank.get('library'),
                          bank.get('source_revision'))
    matches = [case for case in public['cases'] if case.get('id') == case_id]
    if len(matches) != 1:
        raise ValueError('unknown or duplicate public case ID')
    return matches[0]


def _unchanged(candidate):
    refs = [candidate['manifest'], candidate['public_bank'], candidate['private_bank'],
            *candidate['source_artifacts'], *candidate['adapter']['artifacts'],
            *_private_refs(candidate)]
    return all(verify_artifact(ref) for ref in refs)


def _control_request(candidate, public_case, private_case, role, program):
    return {
        'schema': SCHEMA,
        'case_id': public_case['id'],
        'control_role': role,
        'public_contract': public_case,
        'private_evidence': {
            'oracle': private_case['oracle'],
            'fixtures': private_case['fixtures'],
            'support_artifacts': private_case['support_artifacts'],
            'adapter_artifacts': candidate['adapter']['artifacts'],
        },
        'program': program,
        'required_apis': public_case['required_apis'],
        'forbidden_apis': public_case['forbidden_apis'],
        'source_revision': candidate['source_revision'],
    }


def _check_payload(process, case_id, role, expected):
    if process.get('status') != 'ok' or process.get('cleanup_error'):
        raise ValueError(f'{case_id} {role}: checker infrastructure did not complete cleanly')
    payload = process.get('payload')
    if not isinstance(payload, dict) or payload.get('schema') != SCHEMA:
        raise ValueError(f'{case_id} {role}: checker returned an invalid payload')
    if payload.get('case_id') != case_id or payload.get('control_role') != role:
        raise ValueError(f'{case_id} {role}: checker identity mismatch')
    allowed = {'schema', 'case_id', 'control_role', *expected,
               'public_feedback', 'execution'}
    if set(payload) - allowed:
        raise ValueError(f'{case_id} {role}: checker returned unsupported verdict fields')
    for key, value in expected.items():
        if payload.get(key) is not value:
            raise ValueError(f'{case_id} {role}: expected {key}={value}')
    if not isinstance(payload.get('public_feedback'), str):
        raise ValueError(f'{case_id} {role}: checker must provide public feedback')
    return payload


def validate_independent_bank(manifest_path, output):
    """Run every no-provider control and write a hash-bound validation receipt."""
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('validation output already exists')
    candidate = load_candidate(manifest_path)
    output.mkdir(parents=True)
    results = []
    try:
        for public_case, private_case in zip(candidate['public']['cases'],
                                             candidate['private']['cases']):
            controls = [('reference', private_case['reference_program'])]
            controls += [('wrong_output', item) for item in private_case['wrong_output_programs']]
            controls += [('no_target', item) for item in private_case['no_target_programs']]
            for number, (role, program) in enumerate(controls, 1):
                request = _control_request(candidate, public_case, private_case, role, program)
                attempt = output / public_case['id'] / f'{number:02d}_{role}'
                process = invoke(candidate['adapter']['command'], request, attempt,
                                 candidate['adapter']['timeout_seconds'], checker=True)
                payload = _check_payload(process, public_case['id'], role,
                                         CONTROL_EXPECTATIONS[role])
                results.append({'case_id': public_case['id'], 'control_role': role,
                                'program': program, 'process': bind(attempt / 'process.json'),
                                'request': bind(attempt / 'request.json'), 'verdict': payload})
        if not _unchanged(candidate):
            raise ValueError('candidate inputs changed while controls were running')
        receipt = {
            'schema': SCHEMA, 'status': 'controls_passed_pending_human_review',
            'library': candidate['library'],
            'source_revision': candidate['source_revision'],
            'candidate_sha256': candidate['candidate_sha256'],
            'candidate_bindings': {
                key: candidate[key] for key in ('manifest', 'public_bank', 'private_bank',
                                                'source_artifacts', 'private_artifacts',
                                                'adapter')
            },
            'case_count': len(candidate['public']['cases']),
            'control_count': len(results), 'controls': results,
            'provider_calls': 0,
            'limitation': 'No-provider control validation; this is not an audience result or a full bank.',
        }
        receipt['receipt_sha256'] = digest(receipt)
        atomic_json(output / 'VALIDATION.json', receipt)
        return receipt
    except BaseException:
        # Preserve all completed control evidence, but never publish a pass receipt.
        raise


def open_validation(path):
    path = Path(path).resolve()
    value = _mapping(load(path), 'validation receipt')
    saved = value.pop('receipt_sha256', None)
    if saved != digest(value):
        raise ValueError('validation receipt hash mismatch')
    value['receipt_sha256'] = saved
    if value.get('schema') != SCHEMA or value.get('status') != 'controls_passed_pending_human_review':
        raise ValueError('validation receipt is not a passed schema-1 control run')
    bindings = _mapping(value.get('candidate_bindings'), 'candidate bindings')
    refs = [bindings['manifest'], bindings['public_bank'], bindings['private_bank'],
            *bindings['source_artifacts'], *bindings['private_artifacts'],
            *bindings['adapter']['artifacts']]
    refs.extend(item[field] for item in value.get('controls', [])
                for field in ('program', 'process', 'request'))
    if not all(verify_artifact(ref) for ref in refs):
        raise ValueError('validation input or evidence changed')
    logical = {
        'library': value.get('library'), 'source_revision': value.get('source_revision'),
        'manifest': bindings['manifest'], 'public_bank': bindings['public_bank'],
        'private_bank': bindings['private_bank'],
        'source_artifacts': bindings['source_artifacts'],
        'private_artifacts': bindings['private_artifacts'], 'adapter': bindings['adapter'],
    }
    if digest(logical) != value.get('candidate_sha256'):
        raise ValueError('validation candidate fingerprint is inconsistent')
    public = _mapping(load(bindings['public_bank']['path']), 'validated public bank')
    case_ids = [case.get('id') for case in public.get('cases', [])]
    controls = value.get('controls')
    if (not case_ids or len(case_ids) != len(set(case_ids))
            or value.get('case_count') != len(case_ids)
            or not isinstance(controls, list) or value.get('control_count') != len(controls)
            or value.get('provider_calls') != 0):
        raise ValueError('validation counts or provider-call declaration are inconsistent')
    observed, keys = {case_id: set() for case_id in case_ids}, set()
    for item in controls:
        item = _mapping(item, 'control record')
        case_id, role = item.get('case_id'), item.get('control_role')
        if case_id not in observed or role not in CONTROL_EXPECTATIONS:
            raise ValueError('validation contains an unknown case or control role')
        key = (case_id, role, item['program']['path'])
        if key in keys:
            raise ValueError('validation contains a duplicate control record')
        keys.add(key)
        request = _mapping(load(item['request']['path']), 'saved control request')
        if (request.get('case_id') != case_id or request.get('control_role') != role
                or request.get('program') != item['program']
                or request.get('source_revision') != value.get('source_revision')):
            raise ValueError('saved control request differs from its validation record')
        replayed = _check_payload(load(item['process']['path']), case_id, role,
                                  CONTROL_EXPECTATIONS[role])
        if replayed != item.get('verdict'):
            raise ValueError('saved checker verdict differs from validation record')
        observed[case_id].add(role)
    if any(roles != set(CONTROL_EXPECTATIONS) for roles in observed.values()):
        raise ValueError('every case needs reference, wrong-output, and no-target controls')
    return value


def freeze_independent_bank(manifest_path, validation_paths, review_path, output):
    """Freeze only after two matching control runs and an exact human review receipt."""
    output = Path(output).resolve()
    if output.exists():
        raise ValueError('freeze output already exists')
    candidate = load_candidate(manifest_path)
    validations = [open_validation(path) for path in validation_paths]
    if len(validations) < 2:
        raise ValueError('freeze requires two clean no-provider validations')
    if any(item['candidate_sha256'] != candidate['candidate_sha256'] for item in validations):
        raise ValueError('validation does not bind the current candidate')
    review_path = Path(review_path).resolve()
    review = _mapping(load(review_path), 'review receipt')
    if review.get('schema') != SCHEMA or review.get('decision') != 'approve':
        raise ValueError('human review must explicitly approve the candidate')
    if review.get('candidate_sha256') != candidate['candidate_sha256']:
        raise ValueError('review does not bind the current candidate')
    if review.get('validation_receipt_sha256s') != [item['receipt_sha256'] for item in validations]:
        raise ValueError('review does not bind the supplied validation receipts in order')
    if not _text(review.get('human_decision_reference'), 'human_decision_reference'):
        raise ValueError('human_decision_reference is required')
    checks = _mapping(review.get('checks'), 'review checks')
    if set(checks) != set(REVIEW_CHECKS) or any(checks[name] is not True for name in REVIEW_CHECKS):
        raise ValueError('every independent-bank review check must be true')
    if not _unchanged(candidate):
        raise ValueError('candidate changed before freeze')
    output.mkdir(parents=True)
    public_copy = output / 'public_bank.json'
    shutil.copyfile(candidate['public_bank']['path'], public_copy)
    frozen = {
        'schema': SCHEMA, 'status': 'frozen', 'library': candidate['library'],
        'source_revision': candidate['source_revision'],
        'candidate_sha256': candidate['candidate_sha256'],
        'public_bank': bind(public_copy),
        'private_bank': candidate['private_bank'],
        'private_artifacts': candidate['private_artifacts'],
        'source_artifacts': candidate['source_artifacts'],
        'adapter': candidate['adapter'],
        'validation_receipts': [bind(Path(path).resolve()) for path in validation_paths],
        'review_receipt': bind(review_path),
        'provider_calls': 0,
    }
    frozen['freeze_sha256'] = digest(frozen)
    atomic_json(output / 'frozen.json', frozen)
    return frozen


def open_independent_freeze(path):
    value = _mapping(load(path), 'independent-bank freeze')
    saved = value.pop('freeze_sha256', None)
    if saved != digest(value):
        raise ValueError('independent-bank freeze hash mismatch')
    value['freeze_sha256'] = saved
    if value.get('schema') != SCHEMA or value.get('status') != 'frozen':
        raise ValueError('not a frozen independent bank')
    refs = [value['public_bank'], value['private_bank'], value['review_receipt'],
            *value['source_artifacts'], *value['private_artifacts'],
            *value['adapter']['artifacts'],
            *value['validation_receipts']]
    if not all(verify_artifact(ref) for ref in refs):
        raise ValueError('frozen independent-bank input changed or is missing')
    return value
