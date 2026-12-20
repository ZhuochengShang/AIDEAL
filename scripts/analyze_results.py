"""Recompute results from saved evidence. This command never launches an agent or a checker."""
import argparse
import csv
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
LABELS = {'O': 'Original', 'R': 'Generated', 'A': 'Aliases', 'H': 'Hints',
          'RA': 'Generated + aliases', 'RH': 'Generated + hints',
          'AH': 'Aliases + hints', 'RAH': 'Generated + aliases + hints'}
ROUNDS = ('Initial attempt', 'First repair', 'Second repair')


def check(flag, message):
    if not flag:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def rows(path):
    with path.open(newline='', encoding='utf-8-sig') as stream:
        yield from csv.DictReader(stream)


def comparison(group, base, arm, left, right, selected):
    """Only use pairs with an observed final outcome on both sides."""
    paired = left.keys() & right.keys()
    gain = sum(not left[k] and right[k] for k in paired)
    loss = sum(left[k] and not right[k] for k in paired)
    return dict(group=group, baseline=base, condition=arm, scheduled=selected,
                matched=len(paired), gained=gain, lost=loss,
                final_change_pp=round(100*(gain-loss)/selected, 3) if len(paired)==selected and selected else None)


def total(group, label, n, done, passed, calls, inputs, outputs, seconds, missing=0):
    check(0 <= sum(passed) <= done <= n and n>0, 'Inconsistent counts')
    check(all(x>=0 for x in [*passed,calls,inputs,outputs,missing,seconds]) and math.isfinite(seconds),
          'Inconsistent resources')
    return dict(group=group, condition=label, selected=n, completed=done, unresolved=n-done,
                **{'new_r'+str(i):v for i,v in enumerate(passed)}, accepted=sum(passed),
                final_percent=round(sum(passed)*100/n, 3) if n==done else None,
                calls=calls, input_tokens=inputs, output_tokens=outputs, missing_usage_calls=missing,
                recorded_seconds=round(seconds,3))


def native(root):
    """Match every API chain to a closed cell of the native source manifest."""
    manifest = list(rows(root/'CURRENT_RESULT_SOURCES.csv'))
    index = {(m['bank'],m['condition']):m for m in manifest}
    check(index and len(index)==len(manifest), 'Missing or duplicate manifest entry')
    chains = defaultdict(lambda: defaultdict(dict))
    for path in sorted((root/'library-results/attempts').glob('*.csv')):
        for row in rows(path):
            doc = {'Original documentation':'','Generated README':'R'}[row['Documentation']]
            code = (doc + {'Yes':'A','No':''}[row['Aliases']] + {'Yes':'H','No':''}[row['Embedded hints']]) or 'O'
            key = row['Bank'], code
            m = index[key]
            check(row['Completion SHA256']==m['completion_sha256'], 'Completion fingerprint differs')
            i = ROUNDS.index(row['Attempt'])
            target = chains[key][row['API']]
            check(i not in target and row['Outcome'] in ('pass','fail','generation_invalid'), 'Duplicate or unknown attempt')
            target[i] = row
    check(chains.keys()==index.keys(), 'Missing condition attempts')
    summary, pairs, failures = [], [], []
    for bank in dict.fromkeys(m['bank'] for m in manifest):
        baseline = chains.get((bank,'O'))
        check(baseline, 'Bank has no Original')
        outcomes = {}
        for code,label in LABELS.items():
            key = bank,code
            if key not in index:
                continue
            m = index[key]
            group = chains[key]
            n = int(m['targets'])
            check(len(group)==n and group.keys()==baseline.keys(), 'Different target sets')
            check(int(m['infrastructure'])==int(m['provider_pending'])==0, 'Open native condition')
            new = [0]*3
            usage = Counter()
            failure = Counter()
            results = {}
            for api,chain in group.items():
                last = len(chain)-1
                check(sorted(chain)==list(range(last+1)) and last<3, 'Missing round')
                for i,attempt in chain.items():
                    state = attempt['Outcome']
                    check(state=='fail' if i<last else (state!='fail' or i==2), 'Invalid terminal round')
                    new[i] += state=='pass'
                    if state!='pass':
                        failure[i,attempt['Failure category'] or 'unknown'] += 1
                    for name in ['Model calls','Input tokens','Output tokens','Recorded seconds']:
                        amount=(float if name=='Recorded seconds' else int)(attempt[name])
                        check(amount>=0 and math.isfinite(amount),'Invalid usage')
                        usage[name]+=amount
                results[api] = chain[last]['Outcome']=='pass'
            for i,field in enumerate(('accepted_r0','accepted_by_r1','accepted_by_r2')):
                check(sum(new[:i+1])==int(m[field]), 'Inconsistent '+field)
            outcomes[code] = results
            summary.append(total(bank,label,n,n,new,usage['Model calls'],usage['Input tokens'],
                                 usage['Output tokens'],usage['Recorded seconds']))
            failures.extend(dict(group=bank,condition=label,round=i,category=cat,count=count)
                            for (i,cat),count in sorted(failure.items()))
            for ref in ('O','R'):
                if ref in outcomes and ref!=code:
                    pairs.append(comparison(bank,LABELS[ref],label,outcomes[ref],results,n))
    return dict(mode='native', title='Native API acceptance', rows=summary, comparisons=pairs, failures=failures,
                scope='Gemini 3.1 Flash Lite · one trial per selected target · up to two repairs',
                note='The agent writes its own checks. Only completed configurations are shown. '
                     'Invalid output counts as a nonpass. Time includes attributed attempt work, including reused rounds. '
                     'It does not measure elapsed study time or billing.')


def independent(root, study):
    """Check the study identity and reproduce the saved report without running configured commands."""
    from workflow import ablation, evaluation_readme, evaluation_report
    frozen = read(study or root.parent/'freeze/frozen.json')
    fingerprint = frozen['study_sha256']
    check(ablation.digest({k:v for k,v in frozen.items() if k!='study_sha256'})==fingerprint,
          'Frozen study fingerprint changed')
    unit = evaluation_readme._load_completed_rows(root)
    report_fn = evaluation_report.report_conditions if 'backends' in frozen else evaluation_report.report
    report = read(root/'report.json')
    recomputed = report_fn(frozen, list(unit.values()))
    check(report.keys()==recomputed.keys(), 'Unexpected report format')
    # Floating-point elapsed times can differ by a few ulps with directory order.
    for arm,usage in recomputed['resources'].items():
        for key in ['provider_seconds','execution_seconds']:
            check(math.isclose(report['resources'][arm][key],usage[key]), 'Resource time changed')
            usage[key]=report['resources'][arm][key]
    check(report==recomputed, 'Report differs from the saved unit outcomes')
    kinds = {c['id']:c['kind'] for c in frozen['bank']['cases']}
    limit = frozen['config']['common']['max_snippet_fixes']
    summary, pairs = [], []
    for kind,label in [('micro','Microbenchmarks'),('puzzle','Puzzles')]:
        for arm,by_kind in report['metrics'].items():
            metrics=by_kind[kind]
            if not metrics['selected']:
                continue
            chosen=[row for (a,c,t),row in unit.items() if a==arm and kinds[c]==kind]
            new=Counter(r['first_pass_round'] for r in chosen if r['status']=='pass')
            use=Counter()
            for row in chosen:
                use.update(row['resources'])
            summary.append(total(label,arm,metrics['selected'],metrics['completed'],
                                 [new[i] for i in range(limit+1)],use['provider_calls'],
                                 use['reported_input_tokens'],use['reported_output_tokens'],
                                 use['execution_seconds']+use['provider_seconds'],use['calls_without_usage']))
        for p in report['paired_comparisons']:
            if p['kind']==kind and p['selected']:
                pairs.append(dict(group=label,baseline=p['baseline'],condition=p['treatment'],
                                  scheduled=p['selected'],matched=p['paired_completed'],
                                  gained=p['recoveries'],lost=p['regressions'],
                                  final_change_pp=p['final_lift_percentage_points']))
    scope = report.get('scope','')
    demo = 'synthetic' in scope.lower() or 'synthetic_grid' in kinds
    return dict(mode='demo' if demo else 'independent', title='Synthetic demonstration' if demo else 'Independent task checks',
                rows=summary, comparisons=pairs, failures=[], study_sha256=fingerprint, scope=scope,
                note='The checker requires execution, correct output and the required API. '
                     'Unresolved trials stay in the denominator. Final rates and differences require complete outcomes. '
                     'Recorded time sums model adapter and checker elapsed time, including any queue wait.')


def write_csv(path, records):
    with path.open('w',newline='',encoding='utf-8-sig') as stream:
        writer=csv.DictWriter(stream,fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def save_report(data, dest):
    from results_chart import render
    dest.mkdir(exist_ok=True,parents=True)
    if any(dest.iterdir()):
        marker=dest/'analysis.json'
        check(marker.is_file(), 'Choose a new output directory for analysis')
        previous=read(marker)
        check(previous['mode']==data['mode'] and previous.get('study_sha256')==data.get('study_sha256'),
              'Output belongs to a different study')
    for field,filename in [('rows','rounds'),('comparisons','pairs'),('failures','failures')]:
        if data[field]:
            write_csv(dest/(filename+'.csv'),data[field])
    (dest/'analysis.json').write_text(json.dumps(data,indent=2,allow_nan=False)+'\n', encoding='utf-8')
    (dest/'index.html').write_text(render(data), encoding='utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    src=p.add_mutually_exclusive_group(required=True)
    src.add_argument('--native',type=Path,help='Manifest directory containing library-results/attempts')
    src.add_argument('--results',type=Path,help='Shared runner output directory')
    p.add_argument('--study',type=Path,help='Frozen JSON, defaults to the sibling freeze/frozen.json')
    p.add_argument('--output',required=True,type=Path)
    args=p.parse_args()
    if args.native and args.study:
        p.error('--study applies only to --results')
    try:
        result=native(args.native) if args.native else independent(args.results,args.study)
        save_report(result,args.output)
    except (OSError,KeyError,ValueError,TypeError) as exc:
        p.error(str(exc))
    print(result['title'],len(result['rows']),'rows')
    print((args.output/'index.html').resolve())


if __name__=='__main__':
    main()
