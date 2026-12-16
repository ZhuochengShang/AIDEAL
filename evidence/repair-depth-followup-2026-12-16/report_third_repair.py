"""Print one CSV row per bank and document. Pending groups have blank final rates."""
from argparse import ArgumentParser
import csv
from decimal import Decimal
import hashlib
from pathlib import Path
import sys
import time
import os

from third_repair import read, verify, checked


def rows(root):
    root = root.resolve(strict=True)
    design = read(root/'DESIGN.json')
    for group in design['groups']:
        branch = root/group
        cohort = read(branch/'COHORT.json')
        parent = cohort['source']
        passed = checked_count = tokens_in = tokens_out = calls = 0
        seconds = Decimal(0)
        for case in cohort['targets']:
            api = case['api']
            key = hashlib.sha256(api.encode()).hexdigest()[:20]
            folder = branch/'apis'/key/'round_03'
            stable = folder/'STABLE.json'
            if not stable.is_file():
                continue
            saved = read(stable)
            checked(saved['api']==api and saved['outcome'] in ('pass','fail','generation_invalid'), 'Unknown verdict')
            refs = {ref['path']:ref['sha256'] for ref in saved['bindings']}
            for path,expected in refs.items():
                verify(path,expected)
            checked(str(folder/'result.json') in refs and str(folder/'ROUND.json') in refs,'Missing evidence')
            result = read(folder/'result.json')
            checked(set(result['metrics'])=={api},'Result names a different API')
            usage = result['metrics'][api]
            by_model = usage['by_model'][design['model']]
            checked(by_model['usage_complete'] and by_model['missing_usage_calls']==0 and
                    usage['input_tokens']==by_model['input_tokens'] and usage['output_tokens']==by_model['output_tokens']
                    and usage['llm_calls']==by_model['calls'], 'Incomplete usage')
            checked_count += 1
            passed += int(saved['outcome']=='pass')
            calls += usage['llm_calls']
            tokens_in += usage['input_tokens']
            tokens_out += usage['output_tokens']
            seconds += Decimal(str(usage['wall_s']))
        total = len(cohort['targets'])
        done = (branch/'COMPLETE.json').is_file()
        if done:
            final = read(branch/'COMPLETE.json')
            verify(branch/'LAUNCH.json',final['launch_sha256'])
            checked(final['verified']==checked_count==total,'Completion differs from case evidence')
        scheduled = int(parent['targets'])
        base_pass = int(parent['accepted_by_r2'])
        yield {'bank':cohort['bank'], 'documentation':{'O':'Original','R':'Generated README'}[cohort['condition']],
               'scheduled_baseline_trials':scheduled,'passes_by_second_repair':base_pass,
               'eligible_for_third_repair':total,'resolved_third_repairs':checked_count,
               'new_passes_observed':passed,'status':'complete' if done else 'partial',
               'final_gain_percentage_points':round(100*passed/scheduled,2) if done else '',
               'final_percent_of_eligible_recovered':round(100*passed/total,2) if done else '',
               'final_cumulative_percent':round(100*(base_pass+passed)/scheduled,2) if done else '',
               'attributed_model_calls':calls,'input_tokens':tokens_in,'output_tokens':tokens_out,
               'attributed_seconds':seconds,'attributed_usd':(tokens_in*Decimal('.25')+tokens_out*Decimal('1.5'))/1000000}


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('followup_root',type=Path)
    p.add_argument('--final-csv',type=Path,help='Wait for all 14 groups and atomically publish the final CSV')
    args=p.parse_args()
    if args.final_csv:
        while True:
            design=read(args.followup_root/'DESIGN.json')
            if all((args.followup_root/group/'COMPLETE.json').is_file() for group in design['groups']):
                break
            time.sleep(45)
    data=list(rows(args.followup_root))
    def write(stream):
        writer=csv.DictWriter(stream,fieldnames=list(data[0]),lineterminator='\n')
        writer.writeheader()
        writer.writerows(data)
    if args.final_csv:
        args.final_csv.parent.mkdir(exist_ok=True,parents=True)
        tmp=args.final_csv.with_suffix(f'.{os.getpid()}.tmp')
        with tmp.open('x',newline='') as stream:
            write(stream)
        os.replace(tmp,args.final_csv)
    else:
        write(sys.stdout)
