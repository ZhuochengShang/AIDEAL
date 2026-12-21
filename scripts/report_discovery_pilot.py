"""Read saved trials. Never import the lab key, run generated code or call a model."""
from __future__ import annotations

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import os

from studies.discovery.__main__ import load_review
from studies.discovery.bank import LIBRARIES, fingerprint
from studies.discovery.pilot import DESIGN, cost
from studies.discovery.pilot_plan import BANK, CLOSE, SETTINGS
from studies.discovery.scoring import compare, grade
from studies.followups.paired import digest, read
from workflow.response_status import strip_code_fence


def write(path, text):
    tmp=path.with_suffix(path.suffix+'.part')
    tmp.write_text(text,encoding='utf-8')
    os.replace(tmp,path)


def table(path, data):
    import io
    s=io.StringIO()
    out=csv.DictWriter(s, fieldnames=list(data[0]))
    out.writeheader()
    out.writerows(data)
    write(path,'\ufeff'+s.getvalue())


def audit(row,case,folder):
    """Rebind raw model replies to the reviewed request and each checked revision."""
    base = row['request']
    request=base
    chain=read(folder/'result.json')
    if (chain['task'],chain['aliases'],chain['bank_sha256'],chain['trial'],chain['document']) != (
            row['task'],row['aliases'],BANK,'1','original'):
        raise ValueError('Trial binding mismatch')
    for n,a in enumerate(chain['attempts']):
        stage=folder/f'R{n}'
        raw=read(stage/'response.json')
        record=read(stage/'verdict.json')
        v,reply=record['body'],raw['body']
        if (read(stage/'request.json')!=request or not (stage/'dispatched').is_file()
                or raw['checksum']!=digest([request,reply]) or reply['model_version']!=SETTINGS['model']
                or record['checksum']!=digest([raw['checksum'],v]) or not v['checked']
                or v['code']!=strip_code_fence(reply['code']) or v['usage']!=reply['usage']
                or grade(row['library'],case,v['checks'],row['aliases'])!=v['grade']
                or v['grade']['pass']!=v['passed'] or a['round']!=n
                or any(v[k]!=a[k] for k in ('checks','usage','grade','passed','model_seconds','check_seconds'))):
            raise ValueError('Evidence mismatch at '+str(stage))
        request=dict(base,prompt=base['prompt']+'\n\nCOMPLETE PREVIOUS SOLUTION\n'+v['code']+
                     '\n\nEXECUTION FEEDBACK\n'+v['public_feedback'])
    return chain


def report(root,bank,preview=None):
    preview=preview or root
    design=read(preview/'design.json')
    rows=read(preview/'previews.json')
    _,private,index,checksum=load_review(bank)
    if (checksum!=BANK or fingerprint(design)!=DESIGN or fingerprint(rows)!=design['requests']):
        raise ValueError('Changed bank or preview')
    run=root/'run'
    if read(run/'freeze.json')['design']!=DESIGN:
        raise ValueError('Wrong study folder')
    paths=run/'chains'
    completed=[]
    details=[]
    for r in rows:
        folder=paths/r['key']
        result=(folder/'result.json').is_file()
        attempts=[]
        if result:
            chain=audit(r,private[r['pair']],folder)
            completed.append(chain)
            attempts=chain['attempts']
        solved=bool(attempts and attempts[-1]['passed'])
        details.append(dict(library=r['library'],pair=r['pair'],difficulty=r['difficulty'],
            prompt=r['mode'],aliases=r['aliases'],close_variant=r['pair'] in CLOSE,
            state=('pass' if solved else 'failed') if result else 'pending',
            first_success=attempts[-1]['round'] if solved else None,
            checked_attempts=len(attempts),target_alias_evidence=any(a['grade']['target_alias'] for a in attempts)
                if attempts else None,
            input_tokens=sum(a['usage']['input_tokens'] for a in attempts) if attempts else None,
            output_tokens=sum(a['usage']['output_tokens'] for a in attempts) if attempts else None,
            model_seconds=round(sum(a['model_seconds'] for a in attempts),3) if attempts else None,
            checker_seconds=round(sum(a['check_seconds'] for a in attempts),3) if attempts else None,
            evidence='run/chains/'+r['key']))
    table(root/'chains.csv',details)
    effects=[]
    for exclude in (False, True):
        selected=[s for s in index if s['mode']!='micro' and s['alias_eligible']
                  and not (exclude and s['pair'] in CLOSE)]
        allowed={s['task'] for s in selected}
        trials=[c for c in completed if c['task'] in allowed]
        args=dict(bank_digest=BANK,trials=['1'],documents=['original'])
        if not exclude:
            table(root/'by-round.csv',list(compare(selected,private,trials,**args)))
        for s in compare(selected,private,trials,contrast=True,**args):
            effects.append(dict(sample='excluding_three' if exclude else 'full',**s))
    table(root/'comparison.csv',effects)
    total=next(x for x in effects if x['sample']=='full' and x['library']=='all'
               and x['difficulty']=='all' and x['through_round']==2)
    usage=[read(p)['body']['usage'] for p in paths.glob('*/R*/response.json')]
    unsettled=len(list(paths.glob('*/R*/interrupted.json')))
    unfinished=len(list(paths.glob('*/R*/unresolved.json')))
    stamp=datetime.now(timezone.utc).astimezone().isoformat(timespec='seconds')
    lines=['# Alias discovery pilot', '', 'Snapshot at '+stamp+'.', '',
           f"**{len(completed)}/124** chains verified. **{total['complete']}/31** puzzles have all four outcomes.",
           '',f"{len(usage)} saved model replies. Input tokens {sum(u['input_tokens'] for u in usage):,}. "
           f"Output tokens {sum(u['output_tokens'] for u in usage):,}. "
           f"Estimated cost ${sum(cost(u) for u in usage)/1e9:.4f} of $2.00.",
           f"Recorded provider interruptions {unsettled}. Unresolved generations {unfinished}.",
           '', '| Library | Verified chains | Complete comparisons |','|---|---:|---:|']
    for lib,name in LIBRARIES.items():
        group=[x for x in details if x['library']==lib]
        done=sum(x['state']!='pending' for x in group)
        count=next(x['complete'] for x in effects if x['sample']=='full' and x['library']==lib
                   and x['difficulty']=='all' and x['through_round']==2)
        lines.append(f'| {name} | {done}/{len(group)} | {count}/{len(group)//4} |')
    if total['complete']==31:
        lines += ['', '## Cumulative successes', '',
                  '| Sample | Through | Guided off | Guided on | Discovery off | Discovery on | Extra gain in discovery (pp) |',
                  '|---|---|---:|---:|---:|---:|---:|']
        for row in effects:
            if row['library']==row['difficulty']=='all':
                vals=[row[k] for k in ('guided_off','guided_on','discovery_off','discovery_on','extra_gain_in_discovery_pp')]
                lines.append(f"| {row['scheduled']} | R{row['through_round']} | "+' | '.join(map(str,vals))+' |')
        lines+=['','Off and on refer to aliases. The 28-puzzle comparison excludes three close variants of prior RDPro tasks.']
    else:
        lines+=['','Overall gains stay blank until every puzzle has all four outcomes.']
    lines+=['','[Design](README.md) · [Trial list](chains.csv) · [Results by round](by-round.csv) · [Matched comparison](comparison.csv)',
            '', 'The 31 problems cover 12 alias targets. JVM evidence records compiled calls. SQL checks input-dependent expressions. Python records observed calls.']
    write(root/'Progress.md','\n'.join(lines)+'\n')
    print('\n'.join(lines[:16]))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('root',type=Path)
    p.add_argument('bank',type=Path)
    p.add_argument('--preview',type=Path,help='Use the reviewed preview directory on the lab.')
    args=p.parse_args()
    os.umask(0o077)
    report(args.root,args.bank,args.preview)
