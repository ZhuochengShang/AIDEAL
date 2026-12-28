"""Check the counts in AIDEAL using the released, deidentified paired outcomes.

Usage: python3 verify.py
Optional: python3 verify.py --intervals   (NumPy required for intervals only)
This script does not call a model, execute generated programs or require the original study folders.
"""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import csv
import hashlib
import math
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ARMS = 'O R A H RAH RA RH AH'.split()
PAIRS = {
    'Generated across settings': [('O','R'), ('A','RA'), ('H','RH'), ('AH','RAH')],
    'Aliases across settings': [('O','A'), ('R','RA'), ('H','AH'), ('RH','RAH')],
    'Hints across settings': [('O','H'), ('R','RH'), ('A','AH'), ('RA','RAH')],
}
def check(test, reason):
    if not test:
        raise ValueError(reason)

def rows(path):
    with (HERE / path).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def passed(row, arm):
    return int(row[arm] != '-')

def screen(rows_in, include):
    for old in rows_in:
        row = old.copy()
        for arm in ARMS:
            flag = row['withheld_'+arm]
            check(flag in ('','mR0','mR1','mR2','eR0','eR1','eR2'), 'Unrecognized audit code')
            if flag and flag[0] in include:
                check(row[arm]=='-', 'Withheld credit already counted')
                row[arm] = flag[1:]
        yield row

def verify_table(data, file):
    table = rows(file)
    libs = set(r['library'] for r in data)
    check(len(table)==56 and len({(r['library'],r['condition']) for r in table})==56, file)
    for raw in table:
        bank,arm = raw['library'],raw['condition']
        subset = data if bank=='All six' else [r for r in data if r['library']==bank]
        check(bank in libs or bank=='All six', 'Unknown library')
        n = Counter(r[arm] for r in subset)
        delta = Counter(passed(r,arm)-passed(r,'O') for r in subset)
        expected = [int(raw[k]) for k in ['apis','R0','added_R1','added_R2','passes','gains','losses']]
        values = [len(subset),n['R0'],n['R1'],n['R2'],len(subset)-n['-'],delta[1],delta[-1]]
        check(values==expected and abs(100*values[4]/values[0]-float(raw['percent']))<0.000051, (file,bank,arm,values))
    print(file, 'verified all 48 cells plus 8 totals.')

def effects(data,with_intervals):
    results = rows('corrected-effects.csv')
    pairs = {arm:[('O',arm)] for arm in ARMS[1:]}
    pairs.update(PAIRS)
    by_lib = defaultdict(list)
    for i, r in enumerate(data):
        by_lib[r['library']].append(i)
    vectors = []
    for recorded in results:
        label = recorded['contrast']
        contrasts = pairs[label]
        changes = [[passed(r,b)-passed(r,a) for a,b in contrasts] for r in data]
        totals = Counter(x for row in changes for x in row)
        n = sum(totals.values())
        net = totals[1]-totals[-1]
        check((n,totals[1],totals[-1],net)==tuple(int(recorded[k]) for k in ('pairs','gained','lost','net')), label)
        v = [sum(row)/len(row) for row in changes]
        macro = 100*sum(sum(v[i] for i in ix)/len(ix) for ix in by_lib.values())/len(by_lib)
        check(abs(macro-float(recorded['equal_library_pp']))<0.000051, label)
        check(abs(100*net/n-float(recorded['change_pp']))<0.000051, label)
        vectors.append(v)
    print('Verified all ten paired contrasts and equal library averages.')
    if with_intervals:
        import numpy as np
        rng=np.random.default_rng(20261221)
        mat=np.array(vectors).T
        boot=np.zeros((2000,len(results)))
        # Keep the entire vector together. No independence assumption between arms.
        for indices in by_lib.values():
            v=mat[indices]
            ix=rng.integers(0,len(v),size=(2000,len(v)))
            for j in range(mat.shape[1]):
                boot[:,j]+=v[:,j][ix].sum(axis=1)
        intervals=np.percentile(100*boot/len(data), [2.5,97.5],axis=0)
        for r,limits in zip(results,intervals.T):
            check(all(abs(float(r[k])-x)<0.000051 for k,x in zip(['lower95','upper95'],limits)),r['contrast'])
        print('Verified the 95% intervals for all contrasts with 2,000 paired bootstrap samples.')

def verify_recovery(data):
    for record in rows('initial-symptoms.csv'):
        name = record['symptom']
        counts=Counter(r[a] for r in data for a in ['O','R'] if r[a+'_failure'] and
                       (name=='Total' or r[a+'_failure']==name))
        check((sum(counts.values()),counts['R1'],counts['R2'],counts['-'])==
              tuple(int(record[k]) for k in ('n','R1','R2','unresolved')),name)
    print('Verified the 16 diagnostic classes and the 3,124 original repair opportunities.')

def verify_pairs(data):
    total=lambda key: sum(int(r[key]) for r in data)
    check(len(data)==2711 and total('alias')==15 and total('reference')==1884,'API cohort')
    check(all(r[a] in ('R0','R1','R2','-') for r in data for a in ARMS),'Round code')
    totals=[sum(passed(r,k) for r in data) for k in ARMS]
    check(totals==[1685,1689,1687,1659,1704,1679,1700,1671],'Study 1 totals')
    check(sum(totals)==13474,'Credited histories')
    held=Counter(r['withheld_'+a][:1] for r in data for a in ARMS)
    check((held['e'],held['m'])==(16,45),'Review decisions')
    check(sum(any(passed(r,k) for k in ARMS) for r in data)==2134,'Pass in any condition')
    check(sum(all(passed(r,k) for k in ARMS) for r in data)==1235,'Pass in every condition')
    for flag,expected in [('loader',[13,35]), ('reference',[1311,1313]), ('raster',[23,46]), ('alias',[12,10])]:
        keys = ('O','A') if flag=='alias' else ('O','R')
        check([sum(passed(r,k) for r in data if r[flag]=='1') for k in keys]==expected,flag)
    exposures=Counter((passed(r,a),passed(r,b)) for r in data for a,b in PAIRS['Hints across settings'] if int(r[b+'_seen']))
    check(exposures==Counter({(1,1):6,(0,1):3,(1,0):2,(0,0):9}),'Exposed outcomes')
    check(sum(total(b+'_seen') for a,b in PAIRS['Hints across settings'])==23,'Hint exposure')
    check((total('S2_generated'),total('S2_revised'),total('edited'))==(1117,1156,85),'Study 2 totals')
    check(all((r['R']=='R0')!=(r['S2_generated']=='1') if r['cross_study_change'] else (r['R']=='R0')==(r['S2_generated']=='1') for r in data),'Matched first attempts')
    check(Counter(r['cross_study_change'] for r in data if r['cross_study_change'])==
          Counter({'Masked paths':48,'Execution environment':7,'Different responses':5}),'Change groups')
    print('Verified resource exposure, screening decisions and the 60 differences between studies.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--intervals',action='store_true')
    opt=parser.parse_args()
    for line in (HERE/'SHA256SUMS').read_text().splitlines():
        sha,p=line.split(None,1)
        check(hashlib.sha256((HERE/p).read_bytes()).hexdigest()==sha,p)
    data=rows('paired-apis.csv')
    scope=rows('edited-checks.csv')
    check(len(scope)==85,'Edited sample')
    exact=Counter((r['generated']=='specific',r['revised']=='specific') for r in scope)
    check(exact==Counter({(True,True):1,(False,True):34,(True,False):2,(False,False):48}),'Specific test sensitivity')
    print('Verified the 85 edited pairs and the subset with specific checks.')
    path = rows('path-display.csv')
    check(len(path)==217,'SedonaDB follow-up size')
    passes=Counter((r['masked'],r['absolute']) for r in path)
    check(all(k in ('0','1') for r in path for k in r.values()),'Path data codes')
    check(sum(int(x['s1_g']) for x in path)==101 and sum(int(x['s2_g']) for x in path)==95,'Historical SedonaDB totals')
    check(sum(x['s1_g']!=x['s2_g'] for x in path)==48,'Historical changes')
    check(sum(int(x['loader']) for x in path)==38 and sum(int(x['raster']) for x in path)==68,'SedonaDB subsets')
    print('SedonaDB masked vs absolute:',dict(passes),'repeated-mask changes:',sum(r['masked']!=r['s2_g'] for r in path))
    verify_pairs(data)
    verify_table(list(screen(data, 'em')), 'before-conditions.csv')
    verify_table(data, 'corrected-conditions.csv')
    effects(data,opt.intervals)
    verify_recovery(data)
    subprocess.run([sys.executable,'-B',str(HERE/'Study2/verify_study2.py')],check=True)
    print('Done. These checks verify the published arithmetic, not the generated programs.')

if __name__=='__main__':
    main()
