"""Analyze separately exported third repairs and RDPro independent task results."""
import argparse
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from analyze_results import check, rows, total, comparison, native, save_report


def third(file):
    """Each new pass is conditional on a checked failure after two repairs."""
    values=[]
    done=set()
    for row in rows(file):
        bank, arm=row['bank'],row['documentation']
        check((bank,arm) not in done,'Duplicate third-repair group')
        done.add((bank,arm))
        check(row['status']=='complete','Remove partial third repairs before exporting')
        n=int(row['eligible_for_third_repair'])
        reached=int(row['new_passes_observed'])
        scheduled=int(row['scheduled_baseline_trials'])
        check(n==int(row['resolved_third_repairs']) and 0<n<=scheduled-int(row['passes_by_second_repair']),
              'Invalid third-repair cohort')
        check(round(100*reached/scheduled,2)==float(row['final_gain_percentage_points']),
              'Inconsistent third-repair gain')
        values.append(total(bank,arm,n,n,[reached],int(row['attributed_model_calls']),
                            int(row['input_tokens']),int(row['output_tokens']),float(row['attributed_seconds'])))
        values[-1]['new_r3']=values[-1].pop('new_r0')
        values[-1].update(baseline_trials=scheduled,gain_over_all_pp=round(100*reached/scheduled,3))
    check(values,'No third-repair results')
    return dict(mode='third', title='Recovery on the third repair', rows=values, comparisons=[], failures=[],
        scope='Only checked failures remaining after two repairs are eligible. Bars show the share recovered.',
        note='One further repair per eligible program. The gain in the full baseline uses all original trials as the denominator. See gain_over_all_pp in rounds.csv.')


def replication(file):
    records=defaultdict(dict)
    for r in rows(file):
        group=r['group']
        arm=r['condition']
        key=r['case']
        check(group in ('Microbenchmarks','Guided puzzles') and key not in records[group,arm],
              'Invalid or repeated task')
        check(r['status'] in ('pass','fail','generation_incomplete','generation_refusal','generation_empty','generation_provider_failure'),
              'Unexpected trial status')
        check((r['status']=='pass' and r['first_pass_round'] in ('0','1','2'))
              or (r['status']!='pass' and not r['first_pass_round']), 'Unexpected pass round')
        records[group,arm][key]=r
    groups=('Microbenchmarks','Guided puzzles')
    arms=['Original README','Generated README']
    if any(k[1]=='Repaired README' for k in records):
        arms.append('Repaired README')
    check(set(records)=={(g,a) for g in groups for a in arms},'Missing documentation arm')
    check(not set(records[groups[0],arms[0]]) & set(records[groups[1],arms[0]]),'Repeated task across groups')
    out,pairs=[],[]
    for group in groups:
        outcomes={}
        for arm in arms:
            cases=records[group,arm]
            check(len(cases)==10 and cases.keys()==records[group,arms[0]].keys(),'Unmatched task selection')
            checked={k:r['status']=='pass' for k,r in cases.items() if r['status'] in ('pass','fail')}
            outcomes[arm]=checked
            passed=Counter(r['first_pass_round'] for r in cases.values() if r['status']=='pass')
            resources=[sum(int(r[name]) for r in cases.values()) for name in ('calls','input_tokens','output_tokens')]
            seconds=sum(float(r['recorded_seconds']) for r in cases.values())
            out.append(total(group,arm,10,len(checked),[passed[str(i)] for i in range(3)],*resources,seconds))
        for left,right in combinations(arms,2):
            pairs.append(comparison(group,left,right,outcomes[left],outcomes[right],10))
    return dict(mode='replication',title='RDPro Scala replication',rows=out,comparisons=pairs,failures=[],
        scope='Ten individual tasks and ten guided compositions. Each names the required APIs.',
        note='These tasks have prior exposure. Each pass requires correct output and all required API calls on three private inputs. Times exclude scheduler waits. Unresolved trials have no final score.')


def build(data, output):
    if (data/'third_repair.csv').exists():
        save_report(third(data/'third_repair.csv'),output/'third')
    if (data/'rdpro_tasks.csv').exists():
        save_report(replication(data/'rdpro_tasks.csv'),output/'rdpro')
    save_report(native(data),output/'native')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    build(args.data,args.output)
    for report in sorted(args.output.glob('*/index.html')):
        print(report.resolve())
