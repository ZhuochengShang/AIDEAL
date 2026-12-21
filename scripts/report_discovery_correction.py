"""Reconcile the corrected JVM chains with the original 31-puzzle study offline."""
import argparse
import json
from collections import Counter
from pathlib import Path

from scripts.report_discovery_pilot import table, write
from scripts.rerun_discovery_jvm import HISTORY, affected, history, method_body, reusable
from scripts.verify_discovery_evidence import require, verify, verify_pass
from studies.discovery import jvm_trial
from studies.discovery.__main__ import load_review
from studies.discovery.bank import fingerprint
from studies.discovery.pilot import cost
from studies.discovery.pilot_plan import BANK, SETTINGS
from studies.discovery.scoring import compare, grade
from studies.followups.paired import digest, file_hash, read
from workflow.response_status import strip_code_fence

MANIFEST = '567dc32800bb7ba3b8b0cf84e94786e5d4fe0781f9621b8b5a85918dcf27ee86'
# Pin the finished correction separately from the original release. A new
# rerun needs its own report identity even if the manifest did not change.
CORRECTED = 'b89ecdd068c62801ea14f55065947cb9013183dbd28be94b0cba882911307d25'
ADDITIONAL = '89c528b7e0b5051f53cd4cceb7baefb2afe4af9f590a5333937492279b8ae89a'


def verify_closeout(run, counts, original):
    """Do not count incomplete chains or a provider dispatch with unknown cost."""
    require(history(run/'chains') == CORRECTED and history(run/'new/chains') == ADDITIONAL,
            'Changed or extra correction records')
    for pattern in ('interrupted.json', 'unresolved.json'):
        require(not any(run.rglob(pattern)), 'Unresolved correction record')
    bill = read(run/'new/billing.json')
    require(bill['reserved_usd'] == 0 and bill['limit_usd'] == 2
            and bill['requests_started'] == original['attempts'] + counts['new_calls']
            and bill['usd_estimate'] == (original['checks']['nanodollars'] + counts['nanodollars'])/1e9,
            'Changed or unresolved provider charge')


def check_worker(stage, row, case, verdict, jvm):
    """Independently match verdicts to raw compiler and per-input worker records."""
    lib, code, fields = row['library'], verdict['code'], verdict['wrapper']
    submitted = method_body(lib, code)
    require(fields['submitted'] == submitted and fields['removed'] == (code != submitted), str(stage))
    location = stage/fields['evidence']
    receipt = read(location/'private/worker-0000.json')
    require(receipt['status'] == 0, str(stage))
    worker = json.loads(receipt['stdout'])
    checks = verdict['checks']
    if worker['status'] == 'compile':
        require(worker['detail']['returncode'] == 1 and worker['diagnostic'] == verdict['public_feedback']
                and worker['diagnostic'] in worker['detail']['stderr'], str(stage))
        runs = [dict(status='compile', output='') for _ in checks]
        calls = []
    else:
        require(worker['status'] == 'checked' and len(worker['runs']) == len(checks), str(stage))
        runs = worker['runs']
        calls = jvm_trial._calls(lib, worker['sites'], case['targets'])
        if any(x['status'] == 'timeout' for x in runs):
            feedback = 'The program exceeded its execution time limit.'
        elif any(x['status'] != 'ran' for x in runs):
            feedback = 'The program failed during execution. Check the input contract and edge cases.'
        elif not calls or not all(c['matched'] for c in checks):
            feedback = 'The program failed independent checks. Check the library operation and output contract.'
        else:
            feedback = ''
        require(feedback == verdict['public_feedback'], str(stage))
    for run, check, sample in zip(runs, checks, case['fixtures']):
        ran = run['status'] == 'ran'
        require(check['runtime_sha256'] == jvm and check['status'] == run['status']
                and check['ran'] == ran and check['output'] == run['output'] and check['calls'] == calls
                and check['matched'] == (ran and jvm_trial._match(run['output'], sample['expected'])), str(stage))
    if verdict['passed']:
        verify_pass(location, lib, case, checks)


def audit_chain(row, case, old, run, counts, jvm):
    """Rebuild every request. Separate reused answers from chargeable dispatches."""
    key = row['key']
    folder = run/'chains'/key
    chain = read(folder/'result.json')
    request = row['request']
    require(chain['task'] == row['task'] and chain['aliases'] == row['aliases']
            and 1 <= len(chain['attempts']) <= 3, key)
    expected = {folder/f'R{i}' for i in range(len(chain['attempts']))}
    require(set(folder.glob('R*')) == expected, 'Extra or missing rounds at '+key)
    for i, attempt in enumerate(chain['attempts']):
        stage = folder/f'R{i}'
        prior = old/key/stage.name
        paid = run/'new/chains'/key/stage.name
        response, verdict = read(stage/'response.json'), read(stage/'verdict.json')
        body, v = response['body'], verdict['body']
        require(body['finish_reason'] == 'STOP' and not body['truncated'] and not body['prompt_block_reason']
                and body['solution_state']['status'] == 'complete' and body['solution_state']['executable']
                and read(stage/'request.json') == request and response['checksum'] == digest([request, body])
                and verdict['checksum'] == digest([response['checksum'], v])
                and body['model_version'] == SETTINGS['model'] and v['code'] == strip_code_fence(body['code'])
                and v['checked'] and v['usage'] == body['usage'] and v['model_seconds'] == body['model_seconds']
                and v['passed'] == v['grade']['pass'] and v['grade'] == grade(
                    row['library'], case, v['checks'], row['aliases'])
                and attempt == dict(round=i, **{k:v[k] for k in
                    ('checks', 'usage', 'model_seconds', 'check_seconds', 'passed', 'grade')}), str(stage))
        if reusable(prior, stage, request):
            require(response == read(prior/'response.json') and not paid.exists()
                    and read(stage/'reuse.json') == dict(source=str(stage.relative_to(run)),
                                                          checksum=response['checksum']), str(stage))
            counts['reused'] += 1
        else:
            require(i in (1, 2) and (paid/'dispatched').exists() and not (stage/'reuse.json').exists()
                    and read(paid/'response.json') == response and read(paid/'request.json') == request, str(stage))
            counts['new_calls'] += 1
            counts[f'fresh_R{i}'] += 1
            counts.update(body['usage'])
            counts['nanodollars'] += cost(body['usage'])
        check_worker(stage, row, case, v, jvm)
        counts['rechecked'] += 1
        counts['headers_removed'] += v['wrapper']['removed']
        counts['accepted_inputs'] += len(v['checks']) if v['passed'] else 0
        request = dict(row['request'], prompt=row['request']['prompt'] +
                       '\n\nCOMPLETE PREVIOUS SOLUTION\n' + v['code'] +
                       '\n\nEXECUTION FEEDBACK\n' + v['public_feedback'])
    return chain


def first_pass(chain):
    return next(('R'+str(a['round']) for a in chain['attempts'] if a['passed']), 'Failed')


def report(pilot, bank, output, source=None):
    original = verify(pilot, bank, source)
    run, old = output/'run', pilot/'run/chains'
    manifest = read(run/'manifest.json')
    rows = read(pilot/'previews.json')
    keys = [row['key'] for row in rows if affected(row, old)]
    require(fingerprint(manifest) == MANIFEST and history(old) == HISTORY and keys == manifest['keys']
            and {p.name for p in (run/'chains').iterdir()} == set(keys), 'Incorrect correction scope')
    for name, sha in manifest['scripts'].items():
        require(file_hash(Path(__file__).with_name(name)) == sha, 'Changed script ' + name)
    public, cases, index, _ = load_review(bank)
    jvm = read(pilot/'run/freeze.json')['jvm']
    counts, details, completed, anonymous = Counter(), [], [], []
    identifiers = {pair: i for i, pair in enumerate(sorted({r['pair'] for r in rows}), 1)}
    for r in rows:
        key = r['key']
        before = read(old/key/'result.json')
        result = audit_chain(r, cases[r['pair']], old, run, counts, jvm) if key in keys else before
        completed.append(result)
        last = result['attempts'][-1]
        # A correct array alone does not prove the requested library was used.
        # Keep output-only matches even when the checker requested another repair.
        outputs = next((f"R{a['round']}" for a in result['attempts'] if a['grade']['output']), 'Failed')
        used = any(x['library_used'] for x in last['checks'])
        counts['effective_attempts'] += len(result['attempts'])
        counts['all_accepted_inputs'] += len(last['checks']) if last['passed'] else 0
        anonymous.append(dict(puzzle=identifiers[r['pair']], library=r['library'], level=r['difficulty'],
                    prompt=r['mode'], aliases=int(r['aliases']), rechecked=int(key in keys),
                    before=first_pass(before), outputs=outputs, accepted=first_pass(result),
                    strict=int(last['grade']['strict']), target_alias=int(last['passed'] and last['grade']['target_alias'])))
        details.append(dict(library=r['library'], task=public[r['task']]['goal'], level=r['difficulty'],
                            prompt=r['mode'], aliases=r['aliases'], rechecked=key in keys,
                            original=first_pass(before), corrected=first_pass(result),
                            outputs_first_match=outputs, final_library_evidence=used,
                            target_confirmed=last['grade']['strict'],
                            target_alias_on_pass=last['passed'] and last['grade']['target_alias'],
                            diagnostic=read((run/'chains' if key in keys else old)/key/
                                            f"R{last['round']}/verdict.json")['body']['public_feedback'],
                            key=key, close_variant=r['close_variant']))
    verify_closeout(run, counts, original)
    progress = read(run/'progress.json')
    require(progress['completed'] == len(keys) and not progress['pending']
            and counts['reused'] == progress['reused']
            and counts['new_calls'] == progress['new_calls'] == len(list((run/'new').rglob('dispatched')))
            and counts['nanodollars']/1e9 == progress['new_usd']
            and counts['new_calls'] + original['attempts'] <= 372
            and (counts['nanodollars'] + original['checks']['nanodollars'])/1e9 == progress['total_usd'] <= 2,
            'Incomplete study or unexpected charges')
    effects = []
    for exclude in (False, True):
        tasks = {r['task'] for r in rows if not (exclude and r['close_variant'])}
        selected = [r for r in index if r['task'] in tasks]
        trials = [c for c in completed if c['task'] in tasks]
        for item in compare(selected, cases, trials, bank_digest=BANK, trials=['1'],
                            documents=['original'], contrast=True):
            require(item['complete'] == item['scheduled'], 'Missing comparison')
            effects.append(dict(sample=28 if exclude else 31, **item))
    table(output/'trials.csv', details)
    table(output/'outcomes.csv', anonymous)
    table(output/'by-round.csv', effects)
    # Display transitions on the same puzzle. Two equal totals can conceal
    # solutions that changed in opposite directions.
    paired = []
    groups = {}
    for trial in details:
        pair = trial['key'].rsplit('_', 2)[0]
        groups.setdefault(pair, {})[trial['prompt'], trial['aliases']] = trial
    for pair, group in groups.items():
        first = group['discovery', False]
        record = dict(library=first['library'], level=first['level'], goal=first['task'])
        for prompt in ['guided', 'discovery']:
            off, on = group[prompt, False], group[prompt, True]
            old_ok, new_ok = off['corrected'] != 'Failed', on['corrected'] != 'Failed'
            change = ('both pass' if old_ok else 'both fail') if old_ok == new_ok else (
                'gained' if new_ok else 'lost')
            record.update({prompt+'_off': off['corrected'], prompt+'_on': on['corrected'],
                           prompt+'_change': change, prompt+'_target_alias_on_pass': on['target_alias_on_pass']})
        paired.append(dict(record, pair=pair, close_variant=first['close_variant']))
    table(output/'paired-puzzles.csv', paired)
    summary = []
    for version in ['original', 'corrected']:
        for prompt in ['guided', 'discovery']:
            for enabled in (False, True):
                group = [d for d in details if d['prompt'] == prompt and d['aliases'] == enabled]
                passed = Counter(d[version] for d in group)
                require(len(group) == 31, 'Unmatched comparison')
                summary.append(dict(version=version, prompt=prompt, aliases=enabled,
                    tasks=len(group), initial=passed['R0'], first_repair_only=passed['R1'],
                    second_repair_only=passed['R2'], solved=len(group)-passed['Failed'],
                    percent=round(100*(len(group)-passed['Failed'])/len(group), 2),
                    still_failed=passed['Failed']))
    table(output/'summary.csv', summary)
    write(output/'verification.json', json.dumps(dict(manifest=MANIFEST, counts=counts,
          original=original['trials'], carried_forward=len(rows)-len(keys), corrected=len(keys)), indent=2))
    print(dict(counts))
    for item in effects:
        if item['library'] == 'all' and item['difficulty'] == 'all':
            print(item)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('pilot', 'bank', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--source', type=Path, help='Root of the unmodified release')
    report(**vars(parser.parse_args()))
