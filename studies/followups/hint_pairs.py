"""Prepare private matched hint requests from the frozen December 20 audit.

The sample unit is a verified delivery, not a distinct API or program. Keep
every delivery, including repeated targets and rounds. Neither the historical
next outcome nor a historical response serves as a fresh intervention arm.
Run on the study host. Only system and user text are model inputs.
"""
import argparse
from collections import Counter
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import runpy
import shlex
import subprocess
import tempfile
import textwrap


DELIVERIES = 'd308b580841b183440cca942792f936756da4c11cc0d951355efe6aab21911b2'
ATTEMPTS = '0cc60a80debfa3089f31ef69a91d13c75430911942c0e8246cdbc91dc5562a12'
CHECKER = '5ef4e8de77d1b60c40689999273132a0f3ed2226d808bcf08abbf15a1c9c7e2c'
MARKER = ' [AIDEAL fix:'
BANKS = {'mir_eval': 8, 'MDAnalysis': 4, 'RDPro Scala': 3}
CONDITIONS = {'H': 'error_hints', 'RH': 'readme_error_hints',
              'AH': 'alias_error_hints', 'RAH': 'combined'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(value):
    return hashlib.sha256(value.encode() if isinstance(value, str) else value).hexdigest()


def checked(path, expected):
    data = Path(path).read_bytes()
    require(sha(data) == expected, f'Changed source: {path}')
    return data


def read(path):
    return json.loads(Path(path).read_bytes())


def cohort(deliveries, attempts):
    """Reconcile both complete closed ledgers before opening a single prompt."""
    checked(deliveries, DELIVERIES)
    checked(attempts, ATTEMPTS)
    with deliveries.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    require(Counter(t['Bank'] for t in rows) == BANKS, 'Incomplete delivery cohort')
    lookup = {}
    with gzip.open(attempts, 'rt', encoding='utf-8', newline='') as f:
        for t in csv.DictReader(f):
            if t['closed'] != '1' or t['code'] not in CONDITIONS:
                continue
            key = t['bank'], t['code'], t['api'], int(t['n'])
            require(key not in lookup, 'Duplicate closed attempt')
            lookup[key] = t
    delivered = {k for k, v in lookup.items() if v['delivered'] == 'yes'}
    pairs = []
    for row in rows:
        key = row['Bank'], row['Code'], row['API']
        n = int(row['Received at'][1:])
        require(row['Emitted at'] == f'R{n-1}' and (*key, n) in delivered,
                'Duplicate, unmatched or nonconsecutive delivery')
        delivered.remove((*key, n))
        prior, repair = lookup[(*key, n-1)], lookup[(*key, n)]
        # The bounded catalogue excerpts can miss a long Scala stack trace.
        # Validate the actual emitted message in the full streams below.
        require(prior['outcome'] == 'fail' and prior['sha'] == repair['sha']
                and repair['path'] == row['Lab repair directory']
                and prior['diagnostic'] == row['Diagnostic'], 'Delivery ledger mismatch')
        pairs.append((prior, repair))
    require(not delivered, 'Unlisted deliveries in closed ledger')
    return pairs


def verified_round(directory, rec, ledger):
    """Check the link from the completion to the exact prompt and executed files."""
    api = ledger['api']
    root = directory.parents[2]
    metrics = rec['metrics']
    require(rec['logical_round'] == int(ledger['n']) and rec['outcome'] == ledger['outcome']
            and Path(rec['result']) == root / 'result.json'
            and Path(metrics['attempt_evidence'][-1]) == directory
            and read(root/'result.json')['metrics'][api] == metrics, 'Unmatched attempt')
    stable = read(root/'STABLE.json')
    files = {Path(b['path']): b['sha256'] for b in stable['bindings']}
    required = {root/'ROUND.json', root/'result.json'}
    required.update(directory/name for name in (
        'request.json', 'response.txt', 'execution.json', 'execution_contract.json',
        'stderr.txt', 'stdout.txt', program_name(api)))
    require(stable['outcome'] == rec['outcome'] and required <= files.keys(),
            'Missing stable evidence')
    for path in required:
        checked(path, files[path])
    request = read(directory/'request.json')
    require(request['api'] == api and
            sha(json.dumps([request['system'], request['user']])) ==
            metrics['rendered_prompt_sha256'][-1], 'Changed rendered prompt')
    return request


def program_name(api):
    return 'ApiTest.scala' if api.startswith('scala:') else 'api_test.py'


def region(program, markers):
    """Keep the bound harness and its original indentation outside the model region."""
    start, end = markers
    require(program.count(start) == program.count(end) == 1, 'Ambiguous scaffold')
    prefix, _, tail = program.partition(start)
    body, sep, suffix = tail.partition(end)
    indent = prefix.rpartition('\n')[2]
    require(sep and not indent.strip() and body.endswith('\n' + indent), 'Bad scaffold')
    return prefix + start + '\n', textwrap.dedent(body).strip(), indent + end + suffix, indent


def remove_hint(request, raw, message):
    """Delete only the installed suffix in the JSON-encoded public diagnostic.

    Several copies can occur in a single prompt (classified exception, traceback,
    stderr tail). No whitespace, prefix, stack frame or code is normalized.
    """
    context = json.loads(raw)
    feedback = context['ordinary_execution_feedback']
    base, marker, action = message.partition(MARKER)
    require(base and marker and action and message.count(MARKER) == 1, 'Missing hint suffix')
    suffix = marker + action
    copies = feedback.count(message)
    require(copies and copies == feedback.count(suffix) and request['user'].count(raw) == 1,
            'Unmatched hint or context')
    plain = feedback.replace(message, base)
    encoded = json.dumps(suffix, ensure_ascii=False)[1:-1]
    stripped = raw.replace(encoded, '')
    require(json.loads(stripped) == dict(context, ordinary_execution_feedback=plain),
            'Hint removal changed the program or another context field')
    user = request['user'].replace(raw, stripped)
    require('[AIDEAL fix:' not in request['system'] + user
            and len(request['user']) - len(user) == copies * len(encoded),
            'Residual hint or unexpected change')
    return user, copies, sha(plain)


def pair(root, prior, repair):
    api, bank, n = repair['api'], repair['bank'], int(repair['n'])
    p, q = [(root / t['path']).resolve(strict=True) for t in (prior, repair)]
    arm = q.parents[5]
    require(arm.is_relative_to(root) and p.parents[5] == arm, 'Invalid attempt location')
    completion = json.loads(checked(arm/'completion.json', repair['sha']))
    launch_sha = completion['launch']['sha256']
    launch = json.loads(checked(arm/'LAUNCH.json', launch_sha))
    require(completion['complete'] and launch['condition'] == CONDITIONS[repair['code']],
            'Mismatched source launch')
    chain = completion['rows'][api]
    verified_round(p, chain[n-1], prior)
    req = verified_round(q, chain[n], repair)
    note = read(q.parents[2]/'ROUND.json')
    raw = note['context']
    context = json.loads(raw)
    receipt = note['context_receipt']
    require(note['api'] == context['api'] == api and note['logical_round'] ==
            context['logical_round'] == n and sha(raw) == receipt['context_sha256'],
            'Invalid historical repair context')
    for ref in receipt['bindings']:
        require(Path(ref['path']).parent == p, 'Feedback from another attempt')
        checked(ref['path'], ref['sha256'])
    native = launch['native_inputs']
    cfg = native['execute_config']
    program = (p/program_name(api)).read_text()
    _, snippet, _, _ = region(program, cfg['region'])
    require(snippet == context['previous_complete_snippet'] ==
            (p/'response.txt').read_text().strip() and snippet and
            context['previous_exit_code'] == read(p/'execution.json')['exit_code'] != 0,
            'Wrong failed program')
    # Python binds fixture names in a generated function header. Verify that
    # neither that header nor any other wrapper line changed with the response.
    def harness(directory):
        saved = (directory/program_name(api)).read_text().replace(str(directory), '/work')
        before, _, after, _ = region(saved, cfg['region'])
        return before, after, read(directory/'execution_contract.json')['input_bindings']
    require(harness(p) == harness(q), 'Changed scaffold or fixtures')
    command = launch['runtime']['command'].format(
        work=str(q), scala_file=str(q/'ApiTest.scala'), test_file=str(q/'api_test.py'))
    require(command == read(q/'execution.json')['command'], 'Wrong runtime for repair')
    messages = launch['runtime']['native_hint_messages']
    if isinstance(messages, str):
        messages = [messages]
    diagnostic = prior['diagnostic']
    matches = [m for m in messages if m in context['ordinary_execution_feedback']]
    require(len(matches) == 1 and diagnostic.endswith(matches[0])
            and diagnostic in context['ordinary_execution_feedback']
            and any(diagnostic in (p/name).read_text() for name in ('stderr.txt', 'stdout.txt')),
            'Unverified diagnostic delivery')
    user, copies, control_hash = remove_hint(req, raw, matches[0])
    require(native['models']['audience'] == req['provider'] + ':' + req['model'] ==
            'google:gemini-3.1-flash-lite' and req['max_output_tokens'] ==
            native['models']['audience_max_output_tokens'] == 8192 and
            native['transport_contract']['temperature'] == 0.0, 'Model settings changed')

    # Private provenance never enters hint_request(). The pair key distinguishes
    # repeated APIs and identical programs from different deliveries.
    meta = {k: req[k] for k in ('system', 'model', 'provider', 'max_output_tokens')}
    meta.update(pair_id=sha(repair['path'])[:24], bank=bank, api=api,
                condition=repair['code'], repair_round=n, temperature=0.0,
                source_attempt=str(q), launch_sha256=launch_sha, completion_sha256=repair['sha'],
                program_sha256=sha(program), snippet_sha256=sha(snippet),
                request_sha256=sha((q/'request.json').read_bytes()),
                scaffold_sha256=sha((q/program_name(api)).read_bytes()),
                contract_sha256=sha((q/'execution_contract.json').read_bytes()),
                diagnostic_sha256=control_hash, message_sha256=sha(matches[0]),
                copies=copies)
    return [dict(meta, arm=arm_name, user=prompt) for arm_name, prompt in
            [('with_hint', req['user']), ('without_hint', user)]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('study-root', 'deliveries', 'attempts', 'output'):
        parser.add_argument('--' + option, required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    root = args.study_root.resolve(strict=True)
    rows = [row for a, b in cohort(args.deliveries, args.attempts) for row in pair(root, a, b)]
    require(len({r['pair_id'] for r in rows}) == sum(BANKS.values()), 'Repeated delivery key')
    payload = ''.join(json.dumps(r, sort_keys=True) + '\n' for r in rows).encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open('xb') as f:
        f.write(payload)
    print(json.dumps(dict(pairs=len(rows)//2, requests=len(rows), provider_calls=0,
                          banks=BANKS, unique_apis=len({r['api'] for r in rows}),
                          unique_snippets=len({r['snippet_sha256'] for r in rows}),
                          unique_messages=len({r['message_sha256'] for r in rows}),
                          removed_copies=sum(r['copies'] for r in rows[::2]),
                          sha256=sha(payload))))


def checker(launch):
    """Use the frozen native v2 witness rule, including its original limitations.

    A nonempty target witness does not independently prove a correct return value.
    Do not substitute a newer checker for one arm or silently upgrade the score.
    """
    spec = launch['bindings'][0]
    release = Path(json.loads(checked(spec['path'], spec['sha256']))['release'])
    module = release / 'vendor/aideal_engine/src/aideal/native_execution_contract.py'
    checked(module, CHECKER)
    return runpy.run_path(str(module))['native_check_passed']


def isolated_command(runtime, contract, work):
    """Expose only the launcher, runtime, fixtures and a fresh writable directory.

    Require Linux bubblewrap with a private network (local Spark uses loopback).
    There is deliberately no host-execution fallback. Never inherit an SDK
    environment or give the candidate a view of the private study directory.
    """
    args = ['/usr/bin/bwrap', '--unshare-all', '--die-with-parent', '--new-session',
            '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
            '--symlink', 'usr/bin', '/bin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64']
    files = {Path(b['path']).resolve(strict=True): b['sha256'] for b in runtime['files']}
    for path, expected in files.items():
        checked(path, expected)
    mounts = {Path('/usr'), Path('/etc/hosts'), Path('/etc/passwd'), Path('/etc/group'),
              Path('/etc/nsswitch.conf'), Path('/etc/ld.so.cache')}
    # Split the archived command into argv. Never evaluate shell syntax.
    cmd = shlex.split(runtime['command'].format(
        work='/work', test_file='/work/api_test.py', scala_file='/work/ApiTest.scala'))
    python = next(Path(t) for t in cmd if t.endswith('/bin/python'))
    if '--java' in cmd:
        # The Spark launcher needs its Python interpreter, JDK, pinned classpath
        # and the sidecar files next to its Shapefile fixture.
        jdk = Path(cmd[cmd.index('--java')+1])
        cp = Path(cmd[cmd.index('--classpath-file')+1])
        require(cp.resolve() in files and jdk.resolve() in files
                and Path(cmd[1]).resolve() in files, 'Unknown Spark runtime')
        mounts.update([Path(cmd[1]), cp, jdk.parents[1], python.parents[1],
                       python.resolve().parents[1]/'bin', python.resolve().parents[1]/'lib'])
        mounts.update(Path(jar) for jar in read(cp))
        mounts.update(Path(x.removeprefix('file://')).parent
                      for x in contract['input_bindings'].values())
    else:
        mounts.add(python.parents[1])
        mounts.update(p for p in files if p.suffix in ('.py', '.psf', '.dcd', '.pdb', '.gro',
                                                       '.xtc', '.txt', '.lab'))
        # Some historical launchers refer to a symlink of a verified file.
        for item in cmd:
            if item.startswith('/') and Path(item).resolve() in files:
                mounts.add(Path(item))
    for path in sorted(mounts):
        args.extend(['--ro-bind', str(path.resolve(strict=True)), str(path)])
    return [*args, '--bind', str(work), '/work', '--chdir', '/work', '--', *cmd]


def check(row, code, *, directory):
    """Evaluate one new response with the same bound native harness in both arms."""
    api = row['api']
    old = Path(row['source_attempt'])
    launch = json.loads(checked(old.parents[5]/'LAUNCH.json', row['launch_sha256']))
    cfg = launch['native_inputs']['execute_config']
    contract = json.loads(checked(old/'execution_contract.json', row['contract_sha256']))
    require(contract['version'] == 'native-execution-v2' and cfg['require_correctness']
            and not cfg['strip_snippet_imports'] and contract['cwd'] == str(old)
            and contract['output_root'] == str(old/'output'), 'Changed execution contract')
    verdict = checker(launch)
    name = program_name(api)
    scaffold = checked(old/name, row['scaffold_sha256']).decode()
    # Remove the historical next response entirely before inserting a fresh one.
    before, _, after, indent = region(scaffold.replace(str(old), '/work'), cfg['region'])
    program = before + textwrap.indent(code.strip(), indent) + '\n' + after
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    attempt = Path(tempfile.mkdtemp(dir=directory, prefix='check-'))
    work = attempt / 'work'
    (work/'output').mkdir(parents=True)
    (work/name).write_text(program)
    cmd = isolated_command(launch['runtime'], contract, work)
    env = dict(PATH='/usr/bin:/bin', HOME='/tmp', TMPDIR='/tmp', LANG='C.UTF-8',
               PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    if contract['jvm_assertions']:
        env['JAVA_TOOL_OPTIONS'] = '-ea'
    # Keep transcripts outside the writable mount so a candidate cannot replace
    # them with a symlink. Preserve partial output on native timeouts.
    stdout, stderr = attempt/'stdout.txt', attempt/'stderr.txt'
    with stdout.open('xb') as out, stderr.open('xb') as err:
        try:
            result = subprocess.run(cmd, env=env, cwd=work, stdin=subprocess.DEVNULL,
                                    stdout=out, stderr=err, timeout=launch['native_inputs']['timeout_s'])
            rc = result.returncode
        except subprocess.TimeoutExpired:
            rc = 124
    out, err = (p.read_text(errors='replace') for p in (stdout, stderr))
    if (rc < 0 or err.startswith('bwrap:') or 'Every pinned runtime JAR must exist' in err
            or 'Error: Could not find or load main class' in err
            or (rc and rc != 124 and 'Traceback (most recent call last)' in err and name not in err
                and '__RUN_ERR__' not in err)):
        raise RuntimeError(f'Isolated checker failed. Inspect {stderr}')
    passed = verdict(out, err, rc, api, cfg)
    return dict(passed=passed, status='pass' if passed else 'fail', exit_code=rc,
                public_feedback='', checker_sha256=CHECKER, executed_sha256=sha(program))


if __name__ == '__main__':
    main()
