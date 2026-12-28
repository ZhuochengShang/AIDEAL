"""Recompute paired first-attempt results. No network, credentials or code execution."""
from pathlib import Path
from collections import Counter
from decimal import Decimal
import hashlib
import json
import csv

BASE = Path(__file__).resolve().parent
def check(ok, message):
    if not ok:
        raise ValueError(message)

def rows(name):
    with (BASE/name).open(encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))

def verify_pilot():
    base = json.loads((BASE/'pilot/totals.json').read_text())
    data = rows('pilot/summary.csv')
    pairs = rows('pilot/pairs.csv')
    models = ['gemini-3.1-flash-lite', 'gemini-3.8-flash']
    docs = ['Generated','Revised','ReadMe.LLM adaptation']
    libs = ['mdanalysis','mir_eval','rdpro','tslearn','sedonadb']
    money = Decimal(0)
    for model in models:
        by_doc = {}
        for doc in docs:
            arms = [r for r in data if r['model']==model and r['document']==doc and r['library']!='All']
            check(len(arms)==5 and {r['library'] for r in arms}==set(libs), 'Repeated task missing')
            for r in arms:
                check(int(r['n'])==3==sum(int(r[x]) for x in ['passes','wrong_output','runtime','compile','target_missing','invalid']), 'Invalid trial counts')
            by_doc[doc] = sum(int(r['passes']) for r in arms)
            factor = (1,6) if 'lite' in model else (3,15)
            money += Decimal(sum(int(r['input_tokens'])*factor[0]+int(r['output_tokens'])*factor[1] for r in arms))/4000000
        check(list(by_doc.values())==([6,9,9] if 'lite' in model else [11,11,15]), 'Wrong pilot totals')
        print(model, 'of 15 each', by_doc)
        sensitivity = [r for r in rows("pilot/fit-audit.csv") if r["model"] == model]
        check([r['document'] for r in sensitivity] == docs, "Missing procedural audit")
        stricter = []
        for r in sensitivity:
            passes = by_doc[r["document"]]
            withheld = int(r["wrong_training_series"])
            check(int(r["original_passes"]) == passes and 0 <= withheld <= 3,
                  "Procedural audit inconsistent")
            stricter.append(passes-withheld)
        check(stricter == ([6,6,6] if 'lite' in model else [11,11,15]), 'Unexpected fit audit')
        print('Requiring the assigned training data', stricter)
        orders = [r for r in pairs if r['model']==model and r['library']=='All']
        check(len(orders)==3, 'Missing pilot pairs')
        for r in orders:
            check(sum(int(r[x]) for x in ['both','neither','only_left','only_right'])==15,'Lost a pair')
            for side in ['left','right']:
                check(int(r['both'])+int(r['only_'+side])==by_doc[r[side]],'Invalid pairing')
    check(money==Decimal(str(base['usd'])) and money<2, 'Pilot accounting')
    print('90 first attempts, estimated USD',money)

def summarize(rows):
    result = Counter((int(r['generated']),int(r['revised'])) for r in rows)
    g = result[1,1]+result[1,0]
    r = result[1,1]+result[0,1]
    return len(rows), g, r, result[1,1], result[0,1], result[1,0], result[0,0]

def verify_extension():
    raw = rows('transfer.csv')
    check(len(raw)==62 and Counter(r['library'] for r in raw)==Counter(
        mdanalysis=35,mir_eval=9,rdpro_scala=1,sedonadb=6,tslearn=11), 'Incomplete panel')
    check(Counter(int(r['prior_change']) for r in raw)==Counter({1:40,0:18,-1:4}),'Earlier comparison changed')
    for r in raw:
        for arm in ['generated','revised']:
            check(r[arm] in ['0','1'] and (r[arm]=='1')==(r[arm+'_status']=='pass'), 'Contradictory row')
    print('Group, tasks, Generated, Revised, both, gain, loss, neither')
    for col in ['library','prior_change']:
        for name in sorted(set(r[col] for r in raw)):
            print(name,*summarize([r for r in raw if r[col]==name]))
    check(summarize(raw)==(62,26,44,24,20,2,16), "Paired result changed")
    check(summarize([r for r in raw if r["prior_change"]=="1"])==(40,16,32,15,17,1,7), "Prior gains differ")
    check(sum(r["generated_status"]=="execution" and r["revised"]=="1" for r in raw)==18, "Check failure classes")
    print('All',*summarize(raw))
    inp=sum(int(r[a+'_input']) for a in ['generated','revised'] for r in raw)
    out=sum(int(r[a+'_output']) for a in ['generated','revised'] for r in raw)
    money=Decimal(inp+6*out)/4000000
    check((inp,out)==(119803,26520) and money<2,'Extension accounting')
    print('124 first attempts, estimated USD',money)

if __name__=='__main__':
    for line in (BASE/'SHA256SUMS').read_text().splitlines():
        digest,name=line.split(None,1)
        check(hashlib.sha256((BASE/name).read_bytes()).hexdigest()==digest,'Changed file '+name)
    verify_pilot()
    verify_extension()
