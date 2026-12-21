"""Read closed studies, reconcile each call and export aggregates and paired outcomes."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path

from .paired import MODEL, digest, file_hash, read


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def one(folder, query, saved):
    """Check the exact request, model version, usage, answer and verdict binding."""
    response = read(folder/'response.json')
    result = read(folder/'verdict.json')
    body = response['body']
    require(read(folder/'request.json') == query and body['model_version'] == query['model'] == MODEL,
            'Request or version drift')
    require(response['checksum'] == digest([query, body]) and
            result['checksum'] == digest([response['checksum'], saved]) and result['body'] == saved,
            'Response or outcome mismatch')
    require(saved['usage'] == body['usage'] and all(
        type(saved['usage'].get(k)) is int and saved['usage'][k] >= 0
        for k in ('input_tokens','output_tokens')), 'Cannot reconcile token use')
    return saved


def costs(trials):
    return dict(calls=len(trials),
                input_tokens=sum(t['usage']['input_tokens'] for t in trials),
                output_tokens=sum(t['usage']['output_tokens'] for t in trials),
                model_seconds=round(sum(t['model_seconds'] for t in trials),2),
                check_seconds=round(sum(t['check_seconds'] for t in trials),2))


def wins(left, right):
    return dict(both=sum(a and b for a,b in zip(left,right)),
                left_only=sum(a and not b for a,b in zip(left,right)),
                right_only=sum(b and not a for a,b in zip(left,right)),
                neither=sum(not a and not b for a,b in zip(left,right)))


def audit(root, sql_python=None):
    root = Path(root)
    plan, complete, data, preview = [read(root/f'{key}.json') for key in
                                     ('plan','complete','results','preview')]
    stage = plan['study']
    require(complete == dict(manifest=digest(plan), cases=len(data), results=digest(data)),
            'Missing or mismatched closeout')
    require(len(data) == {'sql':32, 'hints':15, 'rdpro':13}[stage], 'Unexpected cohort size')
    require(len(preview)==(2 if stage=='hints' else 1)*len(data), 'Incomplete request preview')
    require(not list(root.rglob('interrupted.json')), 'Provider interruption requires separate audit')
    arms = {'sql':['Original','Generated'], 'hints':['without_hint','with_hint'],
            'rdpro':['repair','regenerate']}[stage]
    table = {}
    extra = {}
    n = 0
    if stage == 'sql':
        from . import sql_bank
        require(read(root/'controls.json')['passed'] and file_hash(sql_bank.BANK)==plan['bank']
                and file_hash(Path(sql_bank.__file__))==plan['code']['sql_bank.py'],'SQL inputs changed')
        tasks = {t['id']:t for t in sql_bank.tasks()}
        extra['replayed'] = bool(sql_python)
    for i, item in enumerate(data):
        case = root/f'case-{i+1:03d}'
        if stage=='sql':
            doc, task = item['document'], item['task']
            require(doc in arms and not item['branches'], 'Nonempty SQL feedback arm needs reporting')
            initial = one(case/'initial-0', preview[i], item['initial'])
            require(doc not in table.setdefault(task,{}), 'Repeated SQL case')
            table[task][doc] = [initial]
            require(tasks[task]['kind'] == item['kind'], 'Task labeling changed')
            if sql_python:
                actual = sql_bank.check(tasks[task],initial['code'],python=sql_python)
                require(all(initial[k]==v for k,v in actual.items()), 'SQL replay mismatch')
            n += 1
        elif stage=='hints':
            key = item['pair_id']
            require(key not in table, 'Repeated hint delivery')
            table[key] = {}
            pair = preview[2*i:2*i+2]
            require(pair[0]['system']==pair[1]['system'], 'Hint system message changed')
            for arm in arms:
                req, = [q for q in pair if ('[AIDEAL fix:' in q['prompt']) == (arm=='with_hint')]
                table[key][arm] = [one(case/arm, req, item[arm])]
                n += 1
        else:
            key = item['task']
            require(key not in table and item['initial']['checked'] and
                    not item['initial']['passed'], 'Wrong RDPro selection')
            table[key] = {}
            for arm in arms:
                attempts = item['branches'][arm]
                require(len(attempts) in (1,2) and
                        (len(attempts)==2) != attempts[0]['passed'], 'Broken stop rule')
                if arm=='regenerate':
                    for j, a in enumerate(attempts,1):
                        one(case/f'regenerate-{j}', preview[i], a)
                        n += 1
                table[key][arm] = attempts
    require(n == len(list(root.glob('case-*/*/dispatched'))) ==
            len(list(root.glob('case-*/*/response.json'))), 'Unaccounted dispatch or response')
    require(all(set(x)==set(arms) for x in table.values()),'Missing condition')
    per_case = {x['pair_id'] if stage=='hints' else x['task']:x for x in data}
    out = []
    for key, grp in table.items():
        item = per_case[key]
        label = item['bank'] if stage=='hints' else item['kind']
        row = dict(case=key, group=label, api=item.get('api',''))
        for arm in arms:
            a = grp[arm]
            row.update({arm+'_calls':len(a),arm+'_first':int(a[0]['passed']),
                        arm+'_pass':int(a[-1]['passed']),arm+'_status':a[-1]['status']})
        row['identical_first'] = int(grp[arms[0]][0]['code']==grp[arms[1]][0]['code'])
        out.append(row)
    summaries = {}
    for subset in ['all', *sorted(set(r['group'] for r in out))]:
        chosen = [r for r in out if subset=='all' or r['group']==subset]
        s = dict(cases=len(chosen),identical_first=sum(r['identical_first'] for r in chosen))
        for arm in arms:
            attempts = [a for r in chosen for a in table[r['case']][arm]]
            s[arm] = dict(costs(attempts), first=sum(r[arm+'_first'] for r in chosen),
                          passed=sum(r[arm+'_pass'] for r in chosen),
                          statuses=dict(Counter(a['status'] for a in attempts)))
        s.update(wins(*[[r[arm+'_pass'] for r in chosen] for arm in arms]))
        summaries[subset] = s
    return dict(manifest=complete['manifest'],stage=stage,fresh_calls=n,
                left=arms[0],right=arms[1],groups=summaries,**extra),out


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    p.add_argument('output',type=Path)
    p.add_argument('--sql-python',help='Recheck all SQL responses offline')
    args=p.parse_args()
    summary, rows = audit(args.run,args.sql_python)
    args.output.mkdir(parents=True,exist_ok=True)
    dest=args.output / summary['stage']
    with dest.with_suffix('.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    dest.with_suffix('.json').write_text(json.dumps(summary,indent=2)+'\n')
    print(json.dumps(summary['groups']['all']))
