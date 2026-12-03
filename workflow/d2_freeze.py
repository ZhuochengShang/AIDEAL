"""Offline, contamination-safe development and freezing for revised D2 docs.

This module never calls a model or a library checker.  It accepts a completed
development contract, verifies that its evidence is still byte-identical and
separate from the held-out evaluation bank, and copies candidate D2 documents
into a new immutable namespace.  Fresh evaluation can then bind the resulting
``frozen.json`` instead of reading a mutable authoring file.
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path

from .ablation import bind, digest, file_hash, load, verify_artifact
from .execution import atomic_json


SCHEMA = 1
KIND = 'aideal_d2_freeze'
CONTROLLER_MODULES = ('d2_freeze.py', 'ablation.py', 'execution.py')
PRIVATE_CASE_FIELDS = ('oracle', 'reference', 'fixtures',
                       'negative_controls', 'target_negative_controls')
SEPARATION_FLAGS = ('case_ids_disjoint', 'oracle_paths_disjoint',
                    'fixture_roles_reviewed', 'held_out_failures_absent',
                    'held_out_answers_absent')


def _controller_hashes():
    return {name: file_hash(Path(__file__).with_name(name)) for name in CONTROLLER_MODULES}


def _mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f'{name}: expected a mapping')
    return value


def _text(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f'{name}: expected a nonempty string')
    return value


def _strings(value, name, *, allow_empty=False):
    if (not isinstance(value, list) or (not allow_empty and not value)
            or any(not isinstance(item, str) or not item.strip() for item in value)):
        raise ValueError(f'{name}: expected a list of nonempty strings')
    if len(set(value)) != len(value):
        raise ValueError(f'{name}: duplicate values')
    return list(value)


def _artifact(value, name):
    """Validate one existing hash-bound artifact without silently rebinding it."""
    value = _mapping(value, name)
    if set(value) != {'path', 'sha256', 'bytes'}:
        raise ValueError(f'{name}: expected exactly path, sha256, and bytes')
    path = Path(_text(value['path'], name + ' path'))
    if not path.is_absolute() or path.resolve() != path:
        raise ValueError(f'{name}: artifact path must be absolute and resolved')
    if (not isinstance(value['sha256'], str)
            or re.fullmatch(r'[0-9a-f]{64}', value['sha256']) is None):
        raise ValueError(f'{name}: invalid SHA-256')
    if type(value['bytes']) is not int or value['bytes'] < 0:
        raise ValueError(f'{name}: invalid byte count')
    if not verify_artifact(value) or path.stat().st_size != value['bytes']:
        raise ValueError(f'{name}: artifact changed or is missing')
    return {'path': str(path), 'sha256': value['sha256'], 'bytes': value['bytes']}


def _artifacts(value, name, *, allow_empty=False):
    if not isinstance(value, list) or (not allow_empty and not value):
        raise ValueError(f'{name}: expected a nonempty artifact list')
    refs = [_artifact(item, f'{name}[{index}]') for index, item in enumerate(value)]
    paths = [ref['path'] for ref in refs]
    if len(set(paths)) != len(paths):
        raise ValueError(f'{name}: duplicate artifact paths')
    return refs


def _case_artifacts(value, base, name):
    """Resolve one bank's private path/list/ref field into immutable bindings."""
    refs, raw_tokens = [], []

    def visit(item, label):
        if isinstance(item, str):
            raw_tokens.append(item)
            path = Path(item).expanduser()
            path = (base / path).resolve() if not path.is_absolute() else path.resolve()
            refs.append(bind(path))
        elif isinstance(item, list):
            for index, child in enumerate(item):
                visit(child, f'{label}[{index}]')
        elif isinstance(item, dict) and set(item) == {'path', 'sha256', 'bytes'}:
            ref = _artifact(item, label)
            refs.append(ref)
            raw_tokens.append(ref['path'])
        elif isinstance(item, dict):
            if not item:
                raise ValueError(f'{label}: empty private artifact mapping')
            for key, child in item.items():
                visit(child, f'{label}.{key}')
        else:
            raise ValueError(f'{label}: private evidence must be file paths or bindings')

    visit(value, name)
    unique = {ref['path']: ref for ref in refs}
    return list(unique.values()), raw_tokens


def _bank(ref, declared_ids, split, name):
    bank = _mapping(load(ref['path']), name)
    cases = bank.get('cases')
    if not isinstance(cases, list) or not cases:
        raise ValueError(f'{name}: expected nonempty cases')
    ids, private, raw_tokens = [], [], []
    for index, case in enumerate(cases):
        case = _mapping(case, f'{name} case {index}')
        case_id = _text(case.get('id'), f'{name} case ID')
        if re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*', case_id) is None:
            raise ValueError(f'{name}: unsafe case ID {case_id!r}')
        ids.append(case_id)
        if case.get('split') != split:
            raise ValueError(f'{name}: {case_id} must have split={split}')
        _text(case.get('prompt'), f'{name}: {case_id} prompt')
        for field in ('oracle', 'reference', 'negative_controls', 'target_negative_controls'):
            if field not in case or case[field] in (None, [], {}):
                raise ValueError(f'{name}: {case_id} requires {field}')
        for field in PRIVATE_CASE_FIELDS:
            if field not in case:
                continue
            refs, tokens = _case_artifacts(case[field], Path(ref['path']).parent,
                                           f'{name}: {case_id}.{field}')
            private.extend(refs)
            raw_tokens.extend(tokens)
    if len(set(ids)) != len(ids):
        raise ValueError(f'{name}: duplicate case IDs')
    if set(ids) != set(declared_ids):
        raise ValueError(f'{name}: declared IDs do not match bank cases')
    unique = {item['path']: item for item in private}
    return {'bank': ref, 'case_ids': list(declared_ids),
            'private_artifacts': list(unique.values()), 'raw_private_paths': raw_tokens}


def _same_bindings(left, right):
    return [(item['sha256'], item['bytes']) for item in left] == [
        (item['sha256'], item['bytes']) for item in right]


def _scan_no_holdout_leak(refs, forbidden, name):
    tokens = sorted({token for token in forbidden if isinstance(token, str) and token.strip()},
                    key=len, reverse=True)
    for index, ref in enumerate(refs):
        try:
            text = Path(ref['path']).read_text(encoding='utf-8')
        except (UnicodeError, OSError) as exc:
            raise ValueError(f'{name}[{index}] must be readable UTF-8 audit evidence') from exc
        found = next((token for token in tokens if token in text), None)
        if found is not None:
            raise ValueError(f'{name}[{index}] exposes held-out identifier or private path')


def validate_contract(path):
    """Return normalized bindings after proving the D2 split is still intact."""
    path = Path(path).resolve()
    contract = _mapping(load(path), 'D2 contract')
    if contract.get('schema') != SCHEMA or contract.get('status') != 'ready_to_freeze':
        raise ValueError('D2 contract must have schema 1 and status ready_to_freeze')
    library = _text(contract.get('library'), 'library')
    source_revision = _text(contract.get('source_revision'), 'source_revision')
    source_artifacts = _artifacts(contract.get('source_artifacts'), 'source_artifacts')
    d1_documents = _artifacts(contract.get('d1_documents'), 'd1_documents')

    development = _mapping(contract.get('development'), 'development')
    development_ref = _artifact(development.get('bank'), 'development bank')
    development_ids = _strings(development.get('case_ids'), 'development case IDs')
    failure_evidence = _artifacts(development.get('failure_evidence'), 'development failure evidence')
    if type(development.get('maximum_audience_repairs')) is not int or development['maximum_audience_repairs'] < 0:
        raise ValueError('maximum_audience_repairs must be a nonnegative integer')

    held_out = _mapping(contract.get('held_out'), 'held_out')
    held_out_ref = _artifact(held_out.get('bank'), 'held-out bank')
    held_out_ids = _strings(held_out.get('case_ids'), 'held-out case IDs')
    if held_out.get('exposed_to_d2_author') is not False:
        raise ValueError('held-out evidence must not be exposed to the D2 author')
    if set(development_ids) & set(held_out_ids):
        raise ValueError('Development and held-out case IDs overlap')

    development_bank = _bank(development_ref, development_ids, 'development', 'development bank')
    held_out_bank = _bank(held_out_ref, held_out_ids, 'held_out', 'held-out bank')
    dev_paths = {ref['path'] for ref in development_bank['private_artifacts']}
    held_paths = {ref['path'] for ref in held_out_bank['private_artifacts']}
    dev_hashes = {ref['sha256'] for ref in development_bank['private_artifacts']}
    held_hashes = {ref['sha256'] for ref in held_out_bank['private_artifacts']}
    if dev_paths & held_paths or dev_hashes & held_hashes:
        raise ValueError('Development and held-out fixtures/oracles overlap')

    flags = _mapping(contract.get('separation_checks'), 'separation_checks')
    if set(flags) != set(SEPARATION_FLAGS) or any(flags[name] is not True for name in SEPARATION_FLAGS):
        raise ValueError('Every declared separation check must be true')

    authoring = _mapping(contract.get('authoring'), 'authoring')
    model = _text(authoring.get('model'), 'authoring model')
    prompt_artifacts = _artifacts(authoring.get('prompt_artifacts'), 'authoring prompt artifacts')
    request_receipts = _artifacts(authoring.get('request_receipts'), 'authoring request receipts')
    response_receipts = _artifacts(authoring.get('response_receipts'), 'authoring response receipts')
    usage_receipts = _artifacts(authoring.get('usage_receipts'), 'authoring usage receipts')
    candidate_d2 = _artifacts(contract.get('d2_documents'), 'd2_documents')
    d1_paths = {ref['path'] for ref in d1_documents}
    if d1_paths & {ref['path'] for ref in candidate_d2}:
        raise ValueError('D2 candidates must not overwrite D1 documents')
    if all(ref['sha256'] in {item['sha256'] for item in d1_documents} for ref in candidate_d2):
        raise ValueError('D2 candidates do not contain a revised document')

    validation = _mapping(contract.get('validation'), 'validation')
    if validation.get('status') != 'passed':
        raise ValueError('D2 validation status must be passed')
    example_checks = _artifacts(validation.get('example_checks'), 'validation example checks')
    build_checks = _artifacts(validation.get('build_checks'), 'validation build checks')
    freeze = _mapping(contract.get('freeze'), 'freeze')
    if (freeze.get('status') != 'pending' or freeze.get('d2_sha256') is not None
            or freeze.get('receipt') is not None):
        raise ValueError('Input contract freeze state must be pending and empty')

    author_inputs = (failure_evidence + prompt_artifacts + request_receipts
                     + response_receipts + usage_receipts + candidate_d2)
    forbidden = (held_out_ids + held_out_bank['raw_private_paths']
                 + [held_out_ref['path']]
                 + [ref['path'] for ref in held_out_bank['private_artifacts']])
    _scan_no_holdout_leak(author_inputs, forbidden, 'D2 authoring artifact')

    normalized = {
        'schema': SCHEMA,
        'library': library,
        'source_revision': source_revision,
        'source_artifacts': source_artifacts,
        'd1_documents': d1_documents,
        'development': {**development_bank, 'failure_evidence': failure_evidence,
                        'maximum_audience_repairs': development['maximum_audience_repairs']},
        'held_out': held_out_bank,
        'authoring': {'model': model, 'prompt_artifacts': prompt_artifacts,
                      'request_receipts': request_receipts,
                      'response_receipts': response_receipts,
                      'usage_receipts': usage_receipts},
        'candidate_d2_documents': candidate_d2,
        'validation': {'status': 'passed', 'example_checks': example_checks,
                       'build_checks': build_checks},
        'separation': {'case_ids_disjoint': True, 'private_paths_disjoint': True,
                       'private_hashes_disjoint': True, 'authoring_leak_scan_passed': True},
    }
    normalized['contract_fingerprint'] = digest(normalized)
    return normalized


def freeze_d2(contract_path, output):
    """Copy a validated D2 candidate into a new immutable freeze directory."""
    contract_path = Path(contract_path).resolve()
    output = Path(output).resolve()
    normalized = validate_contract(contract_path)
    if output.exists():
        raise ValueError('D2 freeze output already exists; choose a new versioned namespace')
    candidates = normalized['candidate_d2_documents']
    if any(output == Path(ref['path']) or output in Path(ref['path']).parents for ref in candidates):
        raise ValueError('D2 candidate documents cannot live inside the freeze output')

    output.mkdir(parents=True, exist_ok=False)
    documents = output / 'documents'
    documents.mkdir()
    frozen_documents = []
    for index, ref in enumerate(candidates):
        name = re.sub(r'[^A-Za-z0-9_.-]+', '_', Path(ref['path']).name) or 'document'
        destination = documents / f'{index:03d}-{name}'
        shutil.copyfile(ref['path'], destination)
        copied = bind(destination)
        if (copied['sha256'], copied['bytes']) != (ref['sha256'], ref['bytes']):
            raise ValueError('D2 candidate changed while it was copied')
        frozen_documents.append(copied)

    # Revalidate every input after copying. A concurrent edit must not be hidden
    # behind the initial bindings or produce a mixed-version D2 freeze.
    after = validate_contract(contract_path)
    if after['contract_fingerprint'] != normalized['contract_fingerprint']:
        raise ValueError('D2 inputs changed during freeze; use a new namespace')
    frozen = {
        'schema': SCHEMA,
        'kind': KIND,
        'status': 'frozen',
        'controller_sha256': _controller_hashes(),
        'contract': bind(contract_path),
        **normalized,
        'd2_documents': frozen_documents,
    }
    frozen['freeze_sha256'] = digest(frozen)
    atomic_json(output / 'frozen.json', frozen)
    return {'frozen': str(output / 'frozen.json'), 'freeze_sha256': frozen['freeze_sha256'],
            'library': frozen['library'], 'd2_documents': frozen_documents,
            'development_cases': len(frozen['development']['case_ids']),
            'held_out_cases': len(frozen['held_out']['case_ids'])}


def open_d2_freeze(path):
    """Verify a D2 freeze and every bound input before fresh evaluation."""
    path = Path(path).resolve()
    frozen = _mapping(load(path), 'D2 freeze')
    if (frozen.get('schema') != SCHEMA or frozen.get('kind') != KIND
            or frozen.get('status') != 'frozen'):
        raise ValueError('Not a frozen D2 receipt')
    saved_hash = frozen.get('freeze_sha256')
    if saved_hash != digest({key: value for key, value in frozen.items()
                             if key != 'freeze_sha256'}):
        raise ValueError('D2 freeze receipt was edited')
    if frozen.get('controller_sha256') != _controller_hashes():
        raise ValueError('D2 freeze controller changed; create a new freeze')
    _artifact(frozen.get('contract'), 'frozen contract')
    normalized = validate_contract(frozen['contract']['path'])
    if normalized['contract_fingerprint'] != frozen.get('contract_fingerprint'):
        raise ValueError('D2 contract inputs changed')
    for key in ('source_artifacts', 'd1_documents', 'candidate_d2_documents', 'd2_documents'):
        _artifacts(frozen.get(key), f'frozen {key}')
    if not _same_bindings(frozen['candidate_d2_documents'], frozen['d2_documents']):
        raise ValueError('Frozen D2 documents differ from the validated candidates')
    for group, fields in ((frozen['development'], ('bank',)), (frozen['held_out'], ('bank',))):
        for field in fields:
            _artifact(group[field], f'frozen {field}')
    return frozen


def verify_evaluation_link(frozen_path, cfg, bank_path, bank_case_ids, source_refs):
    """Require a fresh README evaluation to use this exact D1, D2 and split."""
    frozen = open_d2_freeze(frozen_path)
    if cfg.get('design') != 'd2_followup':
        raise ValueError('D2 evaluation requires the d2_followup design')
    docs = cfg.get('documents', {})
    d1 = [bind(path) for path in docs.get('Generated README', [])]
    d2 = [bind(path) for path in docs.get('Repaired README', [])]
    if not _same_bindings(d1, frozen['d1_documents']):
        raise ValueError('Generated README does not match the D1 used to develop D2')
    if not _same_bindings(d2, frozen['d2_documents']):
        raise ValueError('Repaired README does not match the frozen D2 documents')
    if bind(bank_path)['sha256'] != frozen['held_out']['bank']['sha256']:
        raise ValueError('Evaluation bank does not match the D2 held-out bank')
    if set(bank_case_ids) != set(frozen['held_out']['case_ids']):
        raise ValueError('Evaluation cases do not match the D2 held-out split')
    if set(cfg.get('development_case_ids', [])) != set(frozen['development']['case_ids']):
        raise ValueError('Evaluation development IDs do not match the D2 split')
    if cfg.get('source', {}).get('revision') != frozen['source_revision']:
        raise ValueError('Evaluation source revision does not match D2 development')
    if not _same_bindings(source_refs, frozen['source_artifacts']):
        raise ValueError('Evaluation source artifacts do not match D2 development')
    return frozen
