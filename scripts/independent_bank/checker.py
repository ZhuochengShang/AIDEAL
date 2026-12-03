#!/usr/bin/env python3
"""Trusted no-provider checker for independent-bank control programs.

The framework sends one private oracle, fixture bindings, and a control
program.  This adapter executes the program with the oracle's pinned command,
compares its final JSON line with the private expected value, and separately
checks required/forbidden API evidence in the source text.  It never sends the
oracle or expected value to the program.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


def sha256(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def checked_path(ref, name):
    if not isinstance(ref, dict) or set(ref) != {'path', 'sha256', 'bytes'}:
        raise ValueError(f'{name}: invalid artifact binding')
    path = Path(ref['path']).resolve()
    if (not path.is_file() or path.stat().st_size != ref['bytes']
            or sha256(path) != ref['sha256']):
        raise ValueError(f'{name}: changed or missing artifact')
    return path


def mapping(value, name):
    if not isinstance(value, dict):
        raise ValueError(f'{name}: expected a mapping')
    return value


def string_list(value, name):
    if (not isinstance(value, list) or not value
            or any(not isinstance(item, str) or not item for item in value)):
        raise ValueError(f'{name}: expected nonempty strings')
    return value


def replace_token(value, paths):
    if value in paths:
        return str(paths[value])
    if not isinstance(value, str) or not value:
        raise ValueError('oracle command contains an invalid argument')
    return value


def safe_environment():
    env = os.environ.copy()
    sensitive = ('GOOGLE_API_KEY', 'GEMINI_API_KEY', 'OPENAI_API_KEY',
                 'ANTHROPIC_API_KEY', 'GOOGLE_APPLICATION_CREDENTIALS',
                 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY', 'AWS_SESSION_TOKEN',
                 'AZURE_OPENAI_API_KEY')
    for name in sensitive:
        env.pop(name, None)
    return env


def final_json(text):
    for line in reversed(text.splitlines()):
        line = line.strip()
        if line:
            return json.loads(line)
    raise ValueError('program produced no JSON result')


def api_reached(source, api, patterns):
    values = patterns.get(api)
    if not isinstance(values, list) or not values:
        raise ValueError(f'oracle has no source pattern for {api}')
    return any(re.search(pattern, source, re.MULTILINE) is not None for pattern in values)


def main():
    request = json.load(sys.stdin)
    if request.get('schema') != 1:
        raise ValueError('unsupported checker request schema')
    case_id = request.get('case_id')
    role = request.get('control_role')
    if role not in {'reference', 'wrong_output', 'no_target'}:
        raise ValueError('unsupported control role')
    private = mapping(request.get('private_evidence'), 'private_evidence')
    oracle_path = checked_path(private.get('oracle'), 'oracle')
    program_path = checked_path(request.get('program'), 'program')
    fixtures = {name: checked_path(ref, f'fixture {name}')
                for name, ref in mapping(private.get('fixtures'), 'fixtures').items()}
    support = {name: checked_path(ref, f'support {name}')
               for name, ref in mapping(private.get('support_artifacts'),
                                        'support_artifacts').items()}
    adapter_paths = [checked_path(ref, 'adapter artifact')
                     for ref in private.get('adapter_artifacts', [])]
    if len({path.name for path in adapter_paths}) != len(adapter_paths):
        raise ValueError('adapter artifact filenames must be unique for command substitution')
    oracle = mapping(json.loads(oracle_path.read_text(encoding='utf-8')), 'oracle')
    if oracle.get('schema') != 1 or oracle.get('comparison') != 'json_exact':
        raise ValueError('oracle must use schema 1 and json_exact comparison')
    command = string_list(oracle.get('command'), 'oracle command')
    timeout = oracle.get('timeout_seconds')
    if type(timeout) not in (int, float) or isinstance(timeout, bool) or timeout <= 0:
        raise ValueError('oracle timeout must be positive')
    paths = {'{program}': program_path}
    paths.update({f'{{fixture:{name}}}': path for name, path in fixtures.items()})
    paths.update({f'{{support:{name}}}': path for name, path in support.items()})
    paths.update({f'{{adapter:{path.name}}}': path for path in adapter_paths})
    source = program_path.read_text(encoding='utf-8')
    patterns = mapping(oracle.get('api_patterns'), 'api_patterns')
    required_patterns = mapping(patterns.get('required'), 'required patterns')
    forbidden_patterns = mapping(patterns.get('forbidden'), 'forbidden patterns')
    required = string_list(request.get('required_apis'), 'required_apis')
    forbidden = request.get('forbidden_apis')
    if not isinstance(forbidden, list) or any(not isinstance(item, str) for item in forbidden):
        raise ValueError('forbidden_apis must be a string list')
    required_pass = all(api_reached(source, api, required_patterns) for api in required)
    forbidden_pass = all(not api_reached(source, api, forbidden_patterns) for api in forbidden)

    with tempfile.TemporaryDirectory(prefix='aideal-independent-') as work:
        paths['{work}'] = Path(work)
        resolved = [replace_token(item, paths) for item in command]
        if not Path(resolved[0]).is_absolute() or not Path(resolved[0]).is_file():
            raise ValueError('program command must bind an absolute executable')
        try:
            process = subprocess.run(resolved, cwd=work, env=safe_environment(), text=True,
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     timeout=timeout, check=False)
            observed = final_json(process.stdout) if process.returncode == 0 else None
            execution_pass = process.returncode == 0 and observed is not None
        except (subprocess.TimeoutExpired, OSError, ValueError) as exc:
            process = None
            observed = None
            execution_pass = False
            error_type = type(exc).__name__
        else:
            error_type = None

    oracle_pass = bool(execution_pass and observed == oracle.get('expected'))
    execution = {
        'returncode': None if process is None else process.returncode,
        'stdout_tail': '' if process is None else process.stdout[-2000:],
        'stderr_tail': '' if process is None else process.stderr[-2000:],
        'error_type': error_type,
    }
    payload = {
        'schema': 1, 'case_id': case_id, 'control_role': role,
        'execution_pass': execution_pass, 'oracle_pass': oracle_pass,
        'required_api_pass': required_pass, 'forbidden_api_pass': forbidden_pass,
        'public_feedback': 'Program execution and independent checks completed.',
        'execution': execution,
    }
    print(json.dumps(payload, allow_nan=False))


if __name__ == '__main__':
    main()
