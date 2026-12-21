"""Read-only check of the completed 31-puzzle pilot. No provider or program execution.

Run from the project root with python -m scripts.verify_discovery_evidence PILOT BANK.
Use report_discovery_pilot for partial progress. This check requires final receipts.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from scripts.report_discovery_pilot import audit
from studies.discovery import jvm_trial, python_trial, sedonadb
from studies.discovery.__main__ import load_review
from studies.discovery.bank import CATALOG, SYSTEM, fingerprint
from studies.discovery.pilot import DESIGN, cost
from studies.discovery.pilot_plan import BANK, CLOSE, SETTINGS, public_contract, signatures
from studies.followups.paired import file_hash, read

# The approved pilot's recorded freeze binds the
# runtime, source tree, controls and budget in addition to the public prompts.
FREEZE = '49823f6452fe849e5cd02f0df3acb29cd9e53afd00b15b9c40ad3dbe9a5d228d'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def verify_pair(rows, public, case):
    """Reconstruct the only permitted prompt differences for one puzzle."""
    arms = {(mode, enabled) for mode in ('guided', 'discovery') for enabled in (False, True)}
    first = rows[0]
    pair, lib = first['pair'], first['library']
    require(len(rows) == 4 and {(r['mode'], r['aliases']) for r in rows} == arms, pair)
    docs = first['request']['prompt'].split('\n\nDOCUMENTATION\n', 1)[1]
    base = public_contract(public[pair + '_discovery'], pair, lib)
    require(not base['named_apis'] and docs.strip(), pair)
    common = base['library'] + '\n' + base['goal']
    shared = '\n\nSHARED CONTRACT\nInput: ' + base['input_contract'] + '\nOutput: ' + base['output_contract']
    for row in rows:
        mode, enabled = row['mode'], row['aliases']
        key = pair + '_' + mode + ('_on' if enabled else '_off')
        require(row['key'] == key and row['library'] == lib and row['close_variant'] == (pair in CLOSE), key)
        hint = '\nAPI guidance: ' + ', '.join(public[pair + '_guided']['named_apis']) + '.' if mode == 'guided' else ''
        card = '\n\nADDITIONAL ALIAS INTERFACE\n' + signatures(lib) if enabled else ''
        prompt = 'TASK\n' + common + hint + shared + card + '\n\nDOCUMENTATION\n' + docs
        require(row['request'] == dict(system=SYSTEM, prompt=prompt, **SETTINGS), key)
    targets = set(case['targets']).intersection(CATALOG[lib]['routes'])
    require(targets, 'No applicable alias for ' + pair)
    # A documentation mention is possible even with no explicit recommendation.
    names = [t.split(':')[-1].split('.')[-1] for t in targets]
    mentions = re.compile(r'\b(?:' + '|'.join(map(re.escape, names)) + r')\b', re.I)
    require(not mentions.search(common + shared + '\n' + signatures(lib)), 'Name exposed in ' + pair)
    return targets, bool(mentions.search(docs))


def verify_pass(stage, lib, case, checks):
    """Check accepted outputs directly against the worker logs before aggregation."""
    files = sorted((stage / 'private').glob('worker-*.json'))
    records = [read(path) for path in files]
    samples = case['fixtures']
    require(len(samples) == len(checks) and any(c['library_used'] for c in checks), str(stage))
    require(records and all(w['status'] == 0 for w in records), str(stage))
    if lib in ('rdpro', 'thumbnailator'):
        worker = json.loads(records[0]['stdout'])
        runs = worker['runs']
        calls = jvm_trial._calls(lib, worker['sites'], case['targets'])
        require(len(records) == 1 and worker['status'] == 'checked' and len(runs) == len(samples), str(stage))
        for sample, result, check in zip(samples, runs, checks):
            require(result['status'] == 'ran' and result['output'] == check['output']
                    and calls == check['calls'] and jvm_trial._match(result['output'], sample['expected']), str(stage))
    elif lib == 'sedonadb':
        runs = json.loads(records[0]['stdout'])
        require(len(records) == 1 and len(runs) == len(samples), str(stage))
        for sample, result, check in zip(samples, runs, checks):
            require(result['status'] == 'ran' and result['output'] == check['output']
                    and sedonadb._matches(result['output'], sample['expected'],
                                          case['output_contract'].split()[2]), str(stage))
    else:
        require(len(records) == len(samples), str(stage))
        for sample, worker, check in zip(samples, records, checks):
            traces = [json.loads(line[len(python_trial._MARK):]) for line in worker['stderr'].splitlines()
                      if line.startswith(python_trial._MARK)]
            require(traces == [['ok', check['calls']]] and
                    python_trial.matches(json.loads(worker['stdout']), sample['expected']), str(stage))
    return len(samples)


def verify(root, bank, source=None):
    run = root / 'run'
    frozen = read(run / 'freeze.json')
    require(fingerprint(frozen) == FREEZE, 'Changed experiment freeze')
    local = Path(__file__).resolve().parents[1]
    src = source or local
    for name, digest in frozen['code'].items():
        require(file_hash(src / name) == digest, 'Need the frozen source for ' + name)
    # A local editor checkout can differ from the execution release. Check all
    # loaded audit dependencies as well, without running code from the archive.
    if src.resolve() != local:
        import sys
        for module in list(sys.modules.values()):
            path = getattr(module, '__file__', None)
            if path and Path(path).resolve().is_relative_to(local):
                relative = str(Path(path).resolve().relative_to(local))
                if relative in frozen['code']:
                    require(file_hash(local / relative) == frozen['code'][relative],
                            'Wrong local audit dependency ' + relative)
    public, private, index, checksum = load_review(bank)
    design, rows = read(root / 'design.json'), read(root / 'previews.json')
    require(checksum == BANK and fingerprint(design) == DESIGN == frozen['design']
            and fingerprint(rows) == design['requests'], 'Wrong task bank or schedule')
    groups = defaultdict(list)
    for row in rows:
        groups[row['pair']].append(row)
    eligible = {r['pair'] for r in index if r['mode'] != 'micro' and r['alias_eligible']}
    require(set(groups) == eligible and len(groups) == 31, 'Pilot membership changed')
    chains = run / 'chains'
    keys = {row['key'] for row in rows}
    require(len(keys) == 124 and {p.name for p in chains.iterdir() if p.is_dir()} == keys,
            'Incomplete or extra trial folder')
    targets, inputs, mentions = set(), set(), Counter()
    counts, stats, formats = Counter(), defaultdict(Counter), Counter()
    contrasts = defaultdict(Counter)
    stages = set()
    for pair, quartet in groups.items():
        case = private[pair]
        ids, mentioned = verify_pair(quartet, public, case)
        targets.update(ids)
        inputs.update(fingerprint(f['input']) for f in case['fixtures'])
        counts['fixtures'] += len(case['fixtures'])
        if mentioned:
            mentions[quartet[0]['library']] += 1
        results = {}
        for row in quartet:
            folder = chains / row['key']
            arm = row['key'][len(pair) + 1:]
            attempts = audit(row, case, folder)['attempts']
            require(1 <= len(attempts) <= 3 and not any(a['passed'] for a in attempts[:-1])
                    and (attempts[-1]['passed'] or len(attempts) == 3), str(folder))
            definitions = 0
            for a in attempts:
                stage = folder / f"R{a['round']}"
                stages.add(stage)
                counts['nanodollars'] += cost(a['usage'])
                if row['library'] == 'rdpro':
                    code = read(stage / 'verdict.json')['body']['code']
                    if re.search(r'\bdef\s+solve\s*\(', code) and a['checks'][0]['status'] == 'compile':
                        definitions += 1
            if definitions == 3:
                formats[arm] += 1
            last = attempts[-1]
            results[arm] = last
            stats[arm]['trials'] += 1
            stats[arm]['alias_any_round'] += any(a['grade']['target_alias'] for a in attempts)
            if last['passed']:
                counts['accepted_inputs'] += verify_pass(stage, row['library'], case, last['checks'])
                stats[arm]['passed'] += 1
                stats[arm]['alias_on_pass'] += last['grade']['target_alias']
        for mode in ('guided', 'discovery'):
            off, on = results[mode + '_off'], results[mode + '_on']
            if on['passed'] and not off['passed']:
                contrasts[mode]['gained'] += 1
                contrasts[mode]['gains_with_target_alias'] += on['grade']['target_alias']
            contrasts[mode]['lost'] += off['passed'] and not on['passed']
    for name in ('request.json', 'dispatched', 'response.json', 'verdict.json'):
        require({p.parent for p in chains.rglob(name)} == stages, 'Unexpected or missing ' + name)
    require(not any(chains.rglob('interrupted.json')) and not any(chains.rglob('unresolved.json')),
            'Provider follow-up required')
    bill = read(run / 'billing.json')
    require(len(stages) == bill['requests_started'] <= 372 and bill['reserved_usd'] == 0
            and counts['nanodollars'] / 1e9 == bill['usd_estimate'] <= 2, 'Check final usage ledger')
    require(read(run / 'summary.json') == dict(scheduled=len(rows), completed=len(keys),
            status='finished', cost=bill['usd_estimate']), 'Missing or inconsistent completion receipt')
    return dict(frozen_sources=len(frozen['code']), puzzles=len(groups), trials=len(keys),
                alias_targets=len(targets), distinct_inputs=len(inputs), documentation_mentions=mentions,
                checks=counts, attempts=len(stages), arms=stats, changes=contrasts,
                scala_repeated_method_definitions=formats)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('pilot', type=Path)
    parser.add_argument('bank', type=Path)
    parser.add_argument('--source', type=Path, help='Original frozen checkout to hash if different')
    args = parser.parse_args()
    print(json.dumps(verify(args.pilot, args.bank, args.source), indent=2))
