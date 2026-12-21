"""Build the default, offline AIDEAL dashboard from a reviewed native catalogue.

Run python3 scripts/dashboard.py --open. Add --lab for read-only progress.
Add --include-archive to write a separate DASHBOARD-ARCHIVE.html with the
original interfaces. The default report uses Scala for RDPro in the December study.
Only completed catalogue cells contribute to scores, even when a lab worker
has moved ahead. This script needs only Python's standard library.
"""
import argparse
import base64
import csv
import datetime as dt
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.parse import quote
import webbrowser

ROOT = Path(__file__).resolve().parents[1]
CODES = ('O', 'R', 'A', 'H', 'RA', 'RH', 'AH', 'RAH')


# This presentation change applies only to the reviewed December study.
# Do not drop Java from another project or from the Thumbnailator bank.
ARCHIVED = 'RDPro Java'
DECEMBER_TARGETS = {ARCHIVED: 69, 'RDPro Scala': 261, 'SedonaDB': 217,
                    'MDAnalysis': 1514, 'tslearn': 354, 'Thumbnailator': 221, 'mir_eval': 178}


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as source:
        yield from csv.DictReader(source)


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, content):
    """Do not leave a half-written report if a refresh is interrupted."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile('w', dir=path.parent, encoding='utf-8', delete=False) as tmp:
        tmp.write(content)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def read_catalogue(folder):
    """Check all API pairings and keep the original and audited verdicts side by side."""
    audit = load(folder / 'Audit.json')
    banks, cells, results = {}, {}, {}
    for r in rows(folder / 'Conditions.csv'):
        bank, code, n = r['Bank'], r['Code'], int(r['Targets'])
        b = banks.setdefault(bank, dict(name=bank, n=n, states={}, usage={}, errors={}, hints={},
                                        missing=[0, 0, 0], missingTrials=0))
        check(n > 0 and n == b['n'] and code in CODES and code not in b['states'],
              f'Invalid or duplicate condition {bank} {code}')
        b['states'][code] = r['Status']
        if r['Status'] == 'Verified':
            cells[bank, code] = r
            b['usage'][code] = dict(calls=0, inputs=0, outputs=0, seconds=0, third=0, thirdPass=0)
            results[bank, code] = {}
    check(len(cells) == audit['cells'], 'Inconsistent number of reviewed conditions')
    attempts = 0
    for r in rows(folder / 'Trials.csv'):
        bank, code, key = r['Bank'], r['Code'], r['API']
        cell = results[bank, code]
        check(key and key not in cell, f'Duplicate or empty target in {bank} {code}')
        passed = [i for i in range(3) if r[f'R{i}'] == 'Passed']
        end = r['Outcome by R2']
        check((len(passed) == 1 and end == f'Passed R{passed[0]}') or
              (not passed and end in ('Failed R2', 'Stopped R1', 'Stopped R2')), 'Invalid trial verdict')
        check([i for i in range(3) if r[f'R{i}']] == list(range(int(end[-1])+1)),
              'Gap or extra repair in saved trial')
        attempts += int(end[-1]) + 1
        missing = [r[f'R{i}'] in ('FileNotFoundError', 'FileNotFoundException') for i in range(3)]
        if any(missing):
            banks[bank]['missingTrials'] += 1
            for i in range(3):
                banks[bank]['missing'][i] += int(missing[i])
        # Store the first accepted round. 3 means no acceptance through R2.
        cell[key] = passed[0] if passed else 3
        stats = banks[bank]['usage'][code]
        stats['calls'] += int(r['Model calls'])
        stats['inputs'] += int(r['Input tokens'])
        stats['outputs'] += int(r['Output tokens'])
        stats['seconds'] += float(r['Recorded seconds'])
        if r['Separate R3']:
            check(end == 'Failed R2' and code in ('O', 'R'), 'Ineligible third repair')
            stats['third'] += 1
            stats['thirdPass'] += int(r['Separate R3'] == 'pass')
    check(attempts == audit['native_attempts'] and sum(map(len, results.values())) == audit['native_trials'],
          'Attempt or trial totals differ from catalogue')
    for (bank, code), verdicts in results.items():
        b, meta = banks[bank], cells[bank, code]
        check(len(verdicts) == b['n'] and verdicts.keys() == results[bank, 'O'].keys(),
              f'Unmatched APIs in {bank} {code}')
        check(all(list(verdicts.values()).count(i) == int(meta[f'R{i} new passes']) for i in range(3))
              and sum(v < 3 for v in verdicts.values()) == int(meta['Passed by R2']),
              f'Inconsistent acceptance counts for {bank} {code}')
        b['usage'][code]['seconds'] = round(b['usage'][code]['seconds'], 2)
    flags = set()
    for r in rows(folder / 'passes/verified.csv'):
        bank, code, key = t = r['bank'], r['condition'], r['api']
        check(t not in flags and r['round'] in ('R0','R1','R2')
              and results[bank, code][key] == int(r['round'][1]), 'Flag mismatch or repeated exclusion')
        flags.add(t)
    for bank, b in banks.items():
        check(set(b['states']) == set(CODES), f'Missing scheduled condition in {bank}')
        b['apis'] = [dict(name=key, first={c: results[bank, c][key] for c in b['usage']},
                          exclude=[c for c in b['usage'] if (bank, c, key) in flags])
                     for key in results[bank, 'O']]
    # Error charts describe what actually ran. A withheld pass is not another execution.
    total = 0
    for r in rows(folder / 'Error-types.csv'):
        dest = banks[r['Bank']]['errors'].setdefault(r['Group'], [0, 0, 0])
        for i in range(3):
            dest[i] += int(r[f'R{i}'])
            total += int(r[f'R{i}'])
    check(total == audit['native_nonpasses'], 'Inconsistent diagnostic total')
    for r in rows(folder / 'Hint-reach.csv'):
        banks[r['Bank']]['hints'][r['Code']] = [int(r[k]) for k in ('Repair requests','Exact deliveries','Next passed')]
    deliveries = []
    for r in rows(folder / 'Hint-deliveries.csv'):
        bank, code, api = r['Bank'], r['Code'], r['API']
        control = code.replace('H','') or 'O'
        reference = results[bank, control][api]
        check(r['Next attempt'] in ('pass','fail','generation_invalid'), 'Invalid repair status')
        deliveries.append(dict(bank=bank, code=code, api=api, received=r['Received at'], message=r['Diagnostic'],
                               passed=r['Next attempt']=='pass', control=reference,
                               flagged=(bank,control,api) in flags, excluded=(bank,code,api) in flags))
    for bank, b in banks.items():
        check(set(b['hints']) == {k for k in b['usage'] if 'H' in k}, 'Missing hint delivery audit')
        for code, (requests, emitted, success) in b['hints'].items():
            observed = [d for d in deliveries if d['bank']==bank and d['code']==code]
            check(requests >= emitted == len(observed) and sum(x['passed'] for x in observed)==success,
                  'Inconsistent delivery or repair count')
    check(len(deliveries)==audit['exact_hint_deliveries'] and
          sum(v[0] for b in banks.values() for v in b['hints'].values())==audit['hint_repair_requests'],
          'Missing hint requests')
    return dict(banks=list(banks.values()), deliveries=deliveries, flags=len(flags),
                trials=audit['native_trials'], attempts=attempts, failures=total, cells=len(cells))


def attach_screening(folder, data, links):
    """Apply one reviewed list to every score, leaving the historical ledger intact."""
    review = folder.with_name(folder.name.replace('failure-catalogue-', 'selection-audit-'))
    if not (review/'screened-ids.json').exists():
        return
    digests = load(review/'source-hashes.json')
    for ledger in ('Trials.csv', 'passes/verified.csv'):
        check(digests.get(f'{folder.name}/{ledger}') == sha256((folder/ledger).read_bytes()).hexdigest(),
              'Recompute the selection audit for this version of the trial ledger')
    chosen = load(review/'screened-ids.json')['banks']
    check(set(chosen) == {b['name'] for b in data['banks']}, 'Screened bank mismatch')
    decisions = {}
    for r in rows(review/'decisions.csv'):
        key = (r['Bank'], r['API'])
        check(key not in decisions, 'Duplicate screening decision')
        decisions[key] = r['Decision']
    removed = {}
    for bank in data['banks']:
        name = bank['name']
        keep = []
        held = []
        for api in bank['apis']:
            decision = decisions.pop((name, api['name']), None)
            check(decision in ('Retain in sensitivity analysis', 'Exclude from public selection',
                               'Hold for environment checks'), 'Missing or unknown screening decision')
            (keep if decision.startswith('Retain') else held).append(api['name'])
        check(keep and keep == chosen[name], f'Screened API list mismatch for {name}')
        removed[name] = held
    check(not decisions, 'Extraneous screening decisions')
    data['held'] = removed
    links.update({'Screened comparison': review/'README.md', 'Selection decisions': review/'set-aside.csv',
                  'Setup receipts': review/'worker-preparation.md'})


def tracker_status(review, lab=False, override=None):
    """Progress never changes the score ledger. Keep the latest local observation."""
    study = review.parent.name
    check(re.fullmatch(r'[a-zA-Z0-9_-]+', study), 'Invalid study identifier')
    versions = sorted(review.glob('study-progress-????-??-??/STATUS.json'))
    memo = ROOT / '.local' / 'dashboard' / (study+'.json')
    def summary(record):
        hints = record.get('hints', {})
        comparisons = record['verified_comparisons']

        def conditions(name, key, labels):
            """Progress and preparation are separate from reviewed outcomes."""
            bank = comparisons.get(name, {})
            info = hints.get(key, {}).get('progress', {})
            progress = {}
            for code, folder in labels.items():
                if folder not in info:
                    continue
                item = info[folder]
                n, done = item['selected'], item['resolved']
                check(0 <= done <= n and n > 0 and (not item['completed'] or done == n),
                      f'Invalid {name} progress')
                progress[code] = dict(selected=n, resolved=done, completed=item['completed'])
                if code in bank.get('cells', {}):
                    passed = bank['cells'][code]
                    check(item['completed'] and done == n == bank['targets'] and 0 <= passed <= n,
                          f'Inconsistent {name} completion record')
                    progress[code]['reviewed'] = passed
            return progress

        scala = {'AH': 'alias_error_hints', 'RAH': 'combined'}
        ts = hints.get('tslearn', {})
        prepared = ts.get('validation') == 'automatic_hint_validated_offline'
        if prepared:
            check(ts.get('checks') is True and ts.get('author_receipt') is True
                  and not ts.get('progress'), 'Inconsistent tslearn preparation record')
        counts = {name: len(v['cells']) for name, v in comparisons.items()}
        return dict(at=record['at'], verified=sum(counts.values()), verifiedByBank=counts,
                    progress=conditions('RDPro Scala', 'rdpro', scala), tsPrepared=prepared,
                    tsProgress=conditions('tslearn', 'tslearn',
                                          dict(scala, H='error_hints', RH='readme_error_hints')))
    choices = [summary(load(p)) for p in versions[-1:]]
    if memo.exists() and not override:
        cached = load(memo)
        # Older cached totals lack the per-interface counts needed to change scope.
        if 'verifiedByBank' in cached:
            choices.append(cached)
    if lab:
        check(versions, 'The study has no lab status reader')
        stamp = versions[-1].parent.name
        check(re.fullmatch(r'study-progress-\d{4}-\d{2}-\d{2}', stamp), 'Unexpected tracker version')
        # The existing lab observer reads progress only. No model or evaluation is started.
        remote = f'"$HOME/apps/aideal/venv/bin/python" -IB "$HOME/apps/aideal/studies/{study}/review_snapshot/operator/{stamp}/status.py" --json'
        res = subprocess.run(['ssh','-o','BatchMode=yes','-o','ClearAllForwardings=yes','lab',remote],
                             stdout=subprocess.PIPE, check=True, timeout=200)
        choices.append(summary(json.loads(res.stdout)))
    elif override:
        choices = [summary(load(override))]
    if not choices:
        return {}
    latest = max(choices, key=lambda s: dt.datetime.fromisoformat(s['at']))
    if lab:
        write(memo, json.dumps(latest, indent=2))
    return latest


def attach_errors(folder, data, exclude=None):
    """Attach only reviewed attempts. Refuse a stale detail export after a refresh."""
    ledger = folder/'Failures.csv'
    detail = folder/'error-examples'
    if not ledger.is_file():
        return {}
    links = {'Recorded failures':ledger}
    source = ledger
    if (detail/'Index.json').is_file():
        receipt = load(detail/'Index.json')
        check(receipt['catalogue_sha256'] == sha256(ledger.read_bytes()).hexdigest(),
              'Error examples belong to a different snapshot')
        for key, name in [('All error examples','All-errors'), ('Assertion examples','Assertions'),
                          ('Missing files','Missing-files')]:
            path = detail/(name+'.csv')
            if path.name in receipt['csv_sha256']:
                check(sha256(path.read_bytes()).hexdigest() == receipt['csv_sha256'][path.name],
                      f'Error example file has changed: {path.name}')
                links[key] = path
        source = links.get('All error examples', ledger)
    # Decompress only on the errors tab. This keeps the overview quick offline.
    report = list(rows(source))
    check(len(report)==data['failures'], 'Error detail does not match the reviewed total')
    if report:
        # A bare failure ledger records the original verdict only. A failed
        # attempt remains in the log even if we later withhold its repair.
        expected = {(r['Bank'], r['Code'], r['API'], f'R{i}'):r['Outcome by R2']
                    for r in rows(folder/'Trials.csv') for i in range(3)
                    if r[f'R{i}'] and r[f'R{i}'] != 'Passed'}
        excluded = {(b['name'], c, a['name']) for b in data['banks']
                    for a in b['apis'] for c in a['exclude']}
        for r in report:
            key = r['Bank'], r['Code'], r['API'], r['Round']
            recorded = expected.pop(key, None)
            check(recorded and r.get('Recorded by R2', r.get('Outcome by R2')) == recorded,
                  'Duplicate or inconsistent failure record')
            audited = 'Withheld in skip audit' if key[:3] in excluded else recorded
            check(r.get('After skip audit', audited) == audited, 'Failure audit mismatch')
            r.update({'Recorded by R2':recorded, 'After skip audit':audited})
        check(not expected, 'Missing failed attempt')
        # Validate archived rows too. Filter before compression so the browser
        # and its CSV downloads never receive excluded examples.
        if exclude:
            report = [r for r in report if r['Bank'] != exclude]
            if not report:
                return links
        payload = [list(report[0])] + [list(r.values()) for r in report]
        blob = json.dumps(payload, ensure_ascii=False, separators=(',',':')).encode()
        data['errorsGz'] = base64.b64encode(gzip.compress(blob, compresslevel=4, mtime=0)).decode()
    return links


def independent_tasks(summary, attempts):
    """Reconstruct the first passing round for each of the three README versions."""
    if not summary.is_file():
        return []
    tasks = list(rows(summary))
    names = {t['Task'] for t in tasks}
    check(tasks and len(names) == len(tasks) and all(name and name.strip() for name in names),
          'Invalid or duplicate task')
    check(attempts.is_file(), 'Missing independent attempts')
    documents = {'Original':'Original', 'Generated':'Generated', 'Repaired':'Revised'}
    rounds = ('Initial', 'Repair 1', 'Repair 2')
    chains = {}
    for row in rows(attempts):
        key = row['case_id'], row['condition']
        check(key[0] in names and key[1] in documents and row['round'] in ('R0','R1','R2'),
              'Unknown independent attempt')
        checks = [row[k] for k in ('execution_pass','oracle_pass','target_reached')]
        passed = checks == ['1', '1', '1']
        check(row['trial'] and set(checks) <= {'0','1'} and row['provider_status'] == row['checker_status'] == 'ok'
              and row['verdict'] == ('pass' if passed else 'fail'), 'Unverified independent verdict')
        chain = chains.setdefault(key, {})
        i = int(row['round'][1])
        check(i not in chain, 'Repeated independent round')
        chain[i] = row
    for t in tasks:
        for name, column in documents.items():
            chain = chains.get((t['Task'],name), {})
            first = min((i for i,r in chain.items() if r['verdict']=='pass'), default=None)
            end = 2 if first is None else first
            check(set(chain)==set(range(end+1)) and len({r['trial'] for r in chain.values()})==1,
                  'Missing or extra independent attempt')
            check(t[column] == ('Failed' if first is None else rounds[first]),
                  'Independent trial status mismatch')
            if column == 'Revised':
                t['Revised failure'] = chain[end]['category'] if first is None else ''
    return tasks


def scope_dashboard(data, links):
    """Derive the six-library view only after checking the entire archived ledger."""
    banks = [b for b in data['banks'] if b['name'] != ARCHIVED]
    data['banks'] = banks
    data['scalaOnly'] = True
    data['deliveries'] = [d for d in data['deliveries'] if d['bank'] != ARCHIVED]
    if 'held' in data:
        data['held'].pop(ARCHIVED)
    data['cells'] = sum(len(b['usage']) for b in banks)
    data['trials'] = sum(b['n'] * len(b['usage']) for b in banks)
    data['flags'] = sum(len(a['exclude']) for b in banks for a in b['apis'])
    data['failures'] = sum(sum(v) for b in banks for v in b['errors'].values())
    # A trial can stop early. Count its actual failed attempts and its one
    # recorded pass (if any), independent of the retrospective skip audit.
    passes = sum(r < 3 for b in banks for api in b['apis'] for r in api['first'].values())
    data['attempts'] = data['failures'] + passes
    tracker = data['tracker']
    if tracker:
        counts = tracker.pop('verifiedByBank')
        check(set(counts) == {b['name'] for b in banks} or set(counts) == DECEMBER_TARGETS.keys(),
              'Tracker and reviewed library sets differ')
        tracker['verified'] = sum(counts[b['name']] for b in banks)
    # The full native downloads and old reports are available only through
    # --include-archive. The in-page exports use the scoped records above.
    for key in ('Audit', 'Failure catalogue', 'Trial ledger', 'Matched results', 'API bank',
                'Study design', 'Study tracker', 'Screened comparison', 'Recorded failures',
                'All error examples', 'Assertion examples', 'Missing files'):
        links.pop(key, None)


def build(folder, dest, lab=False, status=None, include_archive=False):
    data = read_catalogue(folder)
    review = folder.parents[1]
    data.update(snapshot=folder.name.removeprefix('failure-catalogue-'), tracker=tracker_status(review,lab,status))
    latest = sorted(review.glob('study-progress-????-??-??/PROGRESS.md'))
    replication = folder.parent/('results-'+data['snapshot'])/'rdpro-tasks.csv'
    data['tasks'] = independent_tasks(replication, folder/'task-bank/rdpro_attempts.csv')
    alias = review/'paper-results-2026-12-16/MDANALYSIS_ALIAS_EXPOSURE.json'
    example = folder.parent/'analysis/transform_RtoS.json'
    replay = folder.parent/'analysis/transform_RtoS_replay.json'
    if example.exists() and data['snapshot']=='2026-12-20':
        data['example'] = load(example)
        if replay.exists():
            evidence = load(replay)
            expected = {r['round']:r for r in data['example'] if r['arm']=='RA' and r['round'] in (1,2)}
            check(len(evidence['attempts'])==2 and {r['round'] for r in evidence['attempts']}==set(expected)=={1,2},
                  'Incomplete missing-file replay')
            for r in evidence['attempts']:
                before = expected[r['round']]
                after = r['without_filename_override']
                check(before['response_sha256']==r['response_sha256'] and before['code'].splitlines().count(r['removed_code'])==1
                      and r['isolated_replay']['exit']!=0 and after['exit']==0 and '(10, 3)' in after['stdout']
                      and after['same_runtime_receipt'] and r['isolated_replay']['same_runtime_receipt'],
                      'Unmatched replay evidence')
            data['replay'] = evidence
    if alias.exists() and data['snapshot']=='2026-12-20':
        groups=load(alias)['groups']
        data['alias'] = [groups['alias_description_configured']['targets'], groups['no_alias_description_configured']['same_recorded_initial_prompt']]
    links = {'Audit':folder.parent/'analysis/native-check-v4.md', 'Failure catalogue':folder/'Open.html',
             'Trial ledger':folder/'Trials.csv','Matched results':folder/'Same-targets.csv',
             'Hint log':folder/'Hint-deliveries.csv','API bank':folder/'task-bank/README.md',
             'Alias audit':alias,'Task outcomes':replication,'Study design':folder/'README.md',
             'Case study':example, 'Isolated replay':replay,
             'Environment audit':folder/'dependencies/MDAnalysis_dependency_audit.md'}
    if latest:
        links['Study tracker'] = latest[-1]
    discovery = folder.parent / 'discovery-corrected-31'
    if (discovery/'verification.json').is_file() and (discovery/'outcomes.csv').is_file():
        links['Discovery pilot'] = discovery/'README.md'
    # Follow-ups use different denominators. Link the audited report without
    # adding any of its programs to the eight-condition acceptance counters.
    follow = folder.parent / ('feedback-experiment-' + data['snapshot'])
    if (follow/'RESULTS.html').is_file() and all(
            (follow/'reports'/f'{name}.json').is_file() for name in ('sql','hints','rdpro')):
        links['Controlled comparisons'] = follow/'RESULTS.html'
    attach_screening(folder, data, links)
    matched = (data['snapshot'] == '2026-12-20' and
               {b['name']: b['n'] for b in data['banks']} == DECEMBER_TARGETS)
    scoped = matched and not include_archive
    links.update(attach_errors(folder, data, ARCHIVED if scoped else None))
    if scoped:
        scope_dashboard(data, links)
    elif matched:
        data['archive'] = True
    links['Fix checklist'] = ROOT/'docs/ERROR_REVIEW.md'
    data['links'] = {k:quote(os.path.relpath(path, dest.parent),safe='/.-_') for k,path in links.items() if path.is_file()}
    encoded = json.dumps(data, ensure_ascii=False, separators=(',',':'),allow_nan=False).replace('<',r'\u003c')
    template = (ROOT/'templates/dashboard.html').read_text(encoding='utf-8')
    check(dest.suffix.lower()=='.html' and (not dest.exists() or 'name="aideal-dashboard"' in dest.read_text(encoding='utf-8')[:512]),
          'Use a new HTML path or a previously generated dashboard')
    write(dest, template.replace('/*DATA*/', encoded))
    return data


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalogue',type=Path,help='Reviewed failure-catalogue directory')
    parser.add_argument('--output',type=Path,help='HTML path (default DASHBOARD.html or DASHBOARD-ARCHIVE.html)')
    parser.add_argument('--include-archive',action='store_true',help='Include the historical RDPro Java interface')
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--lab',action='store_true',help='Read progress from the configured lab SSH host')
    group.add_argument('--status-json',type=Path,help='Read a specific study tracker export')
    parser.add_argument('--open',action='store_true',help='Open the dashboard in your default browser')
    args=parser.parse_args()
    folder=args.catalogue
    try:
        if not folder:
            study=load(ROOT/'CURRENT_STUDY.json')['study']
            review=ROOT.parent/'AIDEAL_WORKSPACE'/'03_Experiments'/study/'review'
            candidates=sorted(review.glob('vldb-*/failure-catalogue-????-??-??/Audit.json'))
            check(candidates, 'No reviewed catalogue found. Specify --catalogue PATH to a failure-catalogue directory.')
            folder=max(candidates,key=lambda p:p.parent.name).parent
        default = 'DASHBOARD-ARCHIVE.html' if args.include_archive else 'DASHBOARD.html'
        dest=(args.output or ROOT/default).resolve()
        data=build(folder.resolve(),dest,args.lab,args.status_json,args.include_archive)
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
        parser.error(str(error))
    lab_count = data['tracker'].get('verified', 0)
    if lab_count > data['cells']:
        print(f"Lab review covers {lab_count} configurations. New results appear separately in Tracker.")
    print(f"Detailed catalogue covers {data['cells']} configurations and {data['trials']:,} trials. Open {dest}")
    if args.open:
        webbrowser.open(dest.as_uri())


if __name__=='__main__':
    main()
