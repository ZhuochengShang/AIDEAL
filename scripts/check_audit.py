"""Verify existing input receipts for the indexed file failures. No model calls.

Supply Missing-files.csv and the matching study root. Add --lab to read the
study on the configured lab SSH alias. The study interpreter needs PyYAML.
Only aggregate counts leave the machine that holds execution evidence.
"""
import argparse
import ast
from collections import Counter
import csv
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import textwrap
from urllib.parse import urlparse, unquote


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def verified(root, item):
    path = root / item['path']
    path.relative_to(root)
    if '..' in path.parts:
        raise ValueError('Unexpected traversal in recorded binding')
    content = path.read_bytes()
    if sha256(content).hexdigest() != item['sha256']:
        raise ValueError('Frozen binding changed')
    return content


def launch_inputs(root, run):
    import yaml
    launch = load(run/'LAUNCH.json')
    config, = [item for item in launch['bindings'] if Path(item['path']).name == 'aideal.yaml']
    data = yaml.safe_load(verified(root, config))['comprehension']['execute']['sample_data']
    if data != launch['native_inputs']['execute_config']['sample_data']:
        raise ValueError('YAML differs from effective sample_data')
    verified(root, launch['runtime']['receipt'])
    if launch['runtime']['status'] != 'verified':
        raise ValueError('Unverified runtime')
    return {name: Path(value) for name, value in data.items()}


def overwritten(code, error, bindings):
    """Conservative static screen. No generated program is evaluated."""
    code = re.sub(r'^```(?:python|py)?\s*|\s*```$', '', code.strip())
    tree = ast.parse(textwrap.dedent(code))
    assigned = False
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
        elif isinstance(node, ast.AnnAssign):
            target = node.target
        else:
            continue
        if not isinstance(target, ast.Name) or target.id not in bindings:
            continue
        assigned = True
        v = node.value
        if isinstance(v, ast.Constant) and isinstance(v.value, str):
            chosen = v.value
        elif (isinstance(v, ast.Call) and ast.unparse(v.func) == 'os.path.join'
              and len(v.args) == 2 and not v.keywords and isinstance(v.args[0], ast.Name)
              and v.args[0].id in bindings and isinstance(v.args[1], ast.Constant)
              and isinstance(v.args[1].value, str)):
            chosen = os.path.join(bindings[v.args[0].id], v.args[1].value)
        else:
            continue
        original = bindings[target.id]
        needle = 'FileNotFoundError: .*No such file or directory: ' + re.escape(repr(chosen))
        if chosen and chosen != original and Path(original).is_file() and re.search(needle, error):
            return True, True
    return assigned, False


def audit(root, rows):
    root = Path(root).resolve(strict=True)
    counts, cache = {}, {}
    for bank, relative, digest in rows:
        path = root/relative
        if path.resolve(strict=True) != path:
            raise ValueError('Unexpected symbolic link')
        launch = path.parents[5]
        if launch not in cache:
            cache[launch] = launch_inputs(root, launch)
        contract = load(path/'execution_contract.json')
        bindings = contract['input_bindings']
        normalized = {name: Path(unquote(urlparse(v).path)) for name, v in bindings.items()}
        if normalized != cache[launch]:
            raise ValueError('Input receipt differs from effective sample_data')
        stderr = (path/'stderr.txt').read_bytes()
        if sha256(stderr).hexdigest() != digest:
            raise ValueError('Mismatched stderr digest')
        request = load(path/'request.json')
        system, user = request['system'], request['user']
        message = system+'\n'+user
        c = counts.setdefault(bank, Counter())
        c['attempts'] += 1
        c['declared_paths_exist_now'] += all(v.exists() for v in normalized.values())
        c['all_input_names_in_request'] += all(k in message for k in bindings)
        c['keep_supplied_rule'] += 'Keep the supplied inputs' in message
        c['no_redeclaration_rule'] += 'redeclare provided variables' in system
        c['preloaded_input_list'] += '(raw input path strings also in scope if needed:' in message
        c['receipt_reports_inputs_unchanged'] += contract.get('source_inputs_unchanged') is True
        if bank == 'MDAnalysis':
            c['periodic_box_warning'] += 'The PSF/DCD pair has no periodic box' in message
            c['configured_gro_basename_visible'] += normalized['gro_path'].name in message
            assigned, matched = overwritten((path/'response.txt').read_text(), stderr.decode(errors='replace'), bindings)
            c['top_level_input_assignment'] += assigned
            c['replacement_matches_error_path'] += matched
        if bank == 'Thumbnailator':
            c['output_path_typed_as_path'] += '- outputPath: Path' in message
        if bank == 'mir_eval':
            c['pattern_or_interval_named_binding'] += any('pattern' in k or 'interval' in k for k in bindings)
            c['configured_files_rule'] += 'use only the configured files' in message
    summary = {
        'scope': 'Reviewed native file-not-found attempts from the supplied index, R0 through R2',
        'unit': 'One failed program attempt. Different rounds and conditions can repeat an API.',
        'attempts': len(rows), 'verified_launches': len(cache), 'by_bank': counts,
        'method': [
            'Verify YAML, runtime receipt and stderr hashes. Compare declared paths with the launch sample_data and normalized execution bindings.',
            'Check path existence at audit time. Search saved requests for variable names and input instructions.',
            'Statically examine direct top-level Python assignments in MDAnalysis. Count a match only if a literal or os.path.join replacement equals the failing path and the supplied file exists.'
        ],
        'limits': [
            'Name presence does not establish correct use or that every required file or external tool was supplied.',
            'A verified runtime receipt does not test every API. The unchanged-input flag records harness behavior, not enforcement of variable immutability.',
            'The assignment screen misses dynamic or nested paths. A path match does not establish successful repair. No programs were rerun and no scores changed.'
        ]
    }
    print(json.dumps(summary, indent=2, sort_keys=True))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('index', type=Path)
    parser.add_argument('study')
    parser.add_argument('--lab', action='store_true')
    parser.add_argument('--python', default='python3', help='Lab interpreter with PyYAML')
    args = parser.parse_args()
    with args.index.open(encoding='utf-8-sig', newline='') as f:
        rows = [(r['Bank'], r['Lab attempt directory'], r['Stderr SHA256']) for r in csv.DictReader(f)]
    if not rows or len(rows) != len({row[1] for row in rows}):
        raise ValueError('Index empty or duplicated')
    if not all(re.fullmatch(r'(?:[A-Za-z0-9_.-]+/)+apis/[0-9a-f]{20}/round_0[012]/execution/run_[A-Za-z0-9_.-]+/attempt_\d{4}', path)
               and not {'.', '..'}.intersection(path.split('/')) for _, path, _ in rows):
        raise ValueError('Unexpected attempt path')
    if args.lab:
        import shlex
        reader = Path(__file__).read_text().split('\ndef main():', 1)[0]
        reader += f'\naudit({args.study!r}, {rows!r})\n'
        subprocess.run(['ssh', '-o', 'ClearAllForwardings=yes', 'lab',
                        shlex.join([args.python, '-B', '-'])], input=reader.encode(), check=True)
    else:
        audit(args.study, rows)


if __name__ == '__main__':
    main()
