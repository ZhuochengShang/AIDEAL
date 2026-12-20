#!/usr/bin/env python3
"""Read-only native-run audit; usable locally or via `ssh lab python3 -`.

No model calls, library imports, generated-code execution, or experiment writes.
The JSON is a timestamped observation, not an independently correct-output score.
"""
from __future__ import annotations
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

BANKS = ('rdpro_scala', 'rdpro_java', 'mdanalysis', 'tslearn', 'mir_eval', 'thumbnailator', 'sedonadb')
NAMESPACE = 'evaluator-correction-2026-11-18/explicit-inputs-r0'
RECOVERY = 'review/followthrough-2026-11-19/replay-output-recovery'


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def binding(path):
    p = Path(path)
    return {'path': str(p), 'sha256': sha(p), 'bytes': p.stat().st_size}


def verify(ref):
    p = Path(ref['path'])
    return p.is_file() and sha(p) == ref['sha256'] and ('bytes' not in ref or p.stat().st_size == ref['bytes'])


def inspect_arm(root, bank, arm, samples=True):
    result_path = root / 'result.json'
    if not result_path.exists():
        return {'bank': bank, 'arm': arm, 'available': False, 'path': str(root)}
    result, complete = read(result_path), read(root / 'completion.json')
    rows = result.get('details', {})
    issues, targets, examples = [], [], []
    def issue(api, reason):
        issues.append({'api': api, 'reason': reason})
    if not verify(complete['result']) or Path(complete['result']['path']).resolve() != result_path.resolve():
        issue(None, 'completion_result_binding_mismatch')
    selected = result.get('run', {}).get('selected_api_count')
    if selected != len(rows) or selected != complete.get('selected_api_count'):
        issue(None, 'selected_count_mismatch')
    if result.get('passes') != sum(r.get('status') == 'pass' for r in rows.values()):
        issue(None, 'pass_count_mismatch')
    if not (result.get('run', {}).get('complete') and complete.get('complete')):
        issue(None, 'incomplete')
    categories, seen_attempts = Counter(), set()
    contracts = Counter()
    for api, row in rows.items():
        target = {'api': api, 'status': row.get('status'), 'category': row.get('error_category'),
                  'pass_round': row.get('pass_round'), 'attempts': len(row.get('attempt_evidence', []))}
        targets.append(target)
        categories[str(row.get('error_category'))] += 1
        directories = row.get('attempt_evidence', [])
        if not directories:
            issue(api, 'missing_attempt_evidence')
        hashes = []
        for directory in directories:
            p = Path(directory)
            if not p.resolve().is_relative_to((root / 'execution').resolve()):
                issue(api, 'attempt_outside_run'); continue
            if directory in seen_attempts:
                issue(api, 'attempt_shared_by_targets')
            seen_attempts.add(directory)
            try:
                req, provider = read(p / 'request.json'), read(p / 'provider.json')
                hashes.append(hashlib.sha256(json.dumps([req['system'], req['user']]).encode()).hexdigest())
                if req['api'] != api or req.get('round') != 0:
                    issue(api, 'request_target_or_round_mismatch')
                contracts[req.get('execution_contract', {}).get('version', 'missing')] += 1
                if provider.get('status') == 'returned':
                    for filename in ['response.txt', 'execution.json', 'stdout.txt', 'stderr.txt', 'execution_contract.json']:
                        if not (p / filename).is_file(): issue(api, 'missing_' + filename)
                    if (p / 'execution.json').exists():
                        execution = read(p / 'execution.json')
                        if Path(execution['cwd']).resolve() != p.resolve(): issue(api, 'cwd_not_per_attempt')
                        if row.get('status') == 'pass' and execution.get('exit_code') != 0:
                            issue(api, 'pass_with_nonzero_exit')
                elif row.get('status') == 'pass':
                    issue(api, 'pass_with_provider_error')
            except (OSError, ValueError, KeyError, TypeError) as exc:
                issue(api, type(exc).__name__ + ': ' + str(exc))
        if hashes != row.get('rendered_prompt_sha256', []):
            issue(api, 'rendered_prompt_hash_mismatch')
        program = Path(row.get('scala_file', '/nonexistent'))
        if not program.is_file(): issue(api, 'missing_program')
        # One pass and one failure per bank/arm, kept verbatim for human inspection.
        if samples and directories and row.get('status') in ('pass', 'fail') and not any(e['status'] == row['status'] for e in examples):
            p = Path(directories[-1])
            names = ['request.json', 'provider.json', 'response.txt', 'execution_contract.json',
                     'execution.json', 'stdout.txt', 'stderr.txt']
            if program.is_file() and program.parent.resolve() == p.resolve(): names.append(program.name)
            artifacts = {}
            for name in names:
                q = p / name
                if q.is_file():
                    artifacts[name] = {'text': q.read_text(encoding='utf-8', errors='backslashreplace'), **binding(q)}
            examples.append({'api': api, 'status': row['status'], 'category': row.get('error_category'),
                             'directory': str(p), 'artifacts': artifacts})
    providers = Counter(); usage = {'input_tokens': 0, 'output_tokens': 0, 'unknown_usage': 0, 'attempts': 0}
    # Include abandoned provider attempts as well as terminal result rows.
    for p in sorted((root / 'execution').glob('run_*/attempt_*/provider.json')):
        rec = read(p); u = rec.get('usage') or {}
        providers[rec.get('status', 'missing')] += 1; usage['attempts'] += 1
        if not u.get('usage_complete', False) or not u.get('calls'):
            usage['unknown_usage'] += 1
        for k in ('input_tokens', 'output_tokens'): usage[k] += u.get(k, 0) or 0
    return {'bank': bank, 'arm': arm, 'available': True, 'complete': bool(complete.get('complete')),
            'selected': selected, 'recorded': len(rows), 'passes': result.get('passes'),
            'mode': result.get('mode'), 'max_fix_rounds': result.get('run', {}).get('max_fix_rounds'),
            'result': binding(result_path), 'completion': binding(root / 'completion.json'),
            'issues': issues, 'categories': dict(categories), 'contracts': dict(contracts),
            'provider_status': dict(providers), 'usage': usage, 'targets': targets, 'examples': examples}


def inspect_recovery(study):
    root = study / RECOVERY
    if not (root / 'operator/STATE.json').exists(): return {'available': False}
    state = read(root / 'operator/STATE.json')
    answer = {'state': state, 'progress': read(root / 'full-original/progress.json')}
    p = root / 'full-original/completion.json'
    if p.exists():
        receipt = read(p)
        answer['completion'] = binding(p)
        answer['completion_bindings_valid'] = all(verify(receipt[k]) for k in ('result', 'launch'))
        result = read(receipt['result']['path'])
        answer['result_mode'] = result.get('mode')
        answer['recorded_targets'] = len(result.get('details', {}))
        answer['passes'] = sum(r.get('status') == 'pass' for r in result.get('details', {}).values())
        answer['evidence_checked'] = 0; answer['evidence_issues'] = []
        for api, row in result.get('details', {}).items():
            for ref in row.get('evidence_bindings', []):
                answer['evidence_checked'] += 1
                if not verify(ref): answer['evidence_issues'].append({'api': api, 'path': ref['path']})
    return answer


def release_inventory(root):
    root = Path(root)
    files = {}
    for folder in ('workflow', 'scripts', 'vendor/aideal_engine/src/aideal'):
        for p in sorted((root / folder).glob('*.py')):
            files[str(p.relative_to(root))] = sha(p)
    return {'root': str(root), 'resolved': str(root.resolve()), 'files': files}


def collect(study, repo=None, app=None):
    study = Path(study)
    snapshot = {'schema': 'aideal.inspection/v1', 'started_at': datetime.now(timezone.utc).isoformat(),
                'host': platform.node(), 'study': str(study), 'new_model_calls': 0,
                'interpretation': 'Native acceptance, not independent task accuracy.',
                'arms': [], 'processes': []}
    for bank in BANKS:
        for arm in ('original', 'generated_d1'):
            snapshot['arms'].append(inspect_arm(study / NAMESPACE / 'continuation' / bank / arm, bank, arm))
    snapshot['recovery'] = inspect_recovery(study)
    if repo: snapshot['source'] = release_inventory(repo)
    if app:
        app = Path(app)
        snapshot['current_symlink'] = str((app / 'current').resolve())
        snapshot['releases'] = {name: release_inventory(app / 'releases' / name) for name in (
            '2026-11-18-corrected-r0-d8ba3815cf95', '2026-11-19-output-decoding-7a215d86ab63')}
    try:
        # Do not print command lines, which can contain credential-file arguments.
        output = subprocess.check_output(['ps', '-u', str(os.getuid()), '-o', 'pid,ppid,etime,comm'], text=True, timeout=10)
        snapshot['processes'] = output.splitlines()
    except (OSError, subprocess.SubprocessError) as exc: snapshot['process_error'] = str(exc)
    snapshot['finished_at'] = datetime.now(timezone.utc).isoformat()
    return snapshot


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--study', required=True); p.add_argument('--repo'); p.add_argument('--app')
    args = p.parse_args()
    print(json.dumps(collect(args.study, args.repo, args.app), ensure_ascii=False, indent=2))


if __name__ == '__main__': main()
