"""Run exactly one more native attempt for checked second-repair failures.

Use the immutable completion and launch to select cases. Each worker loads one
bank's original adapter in a fresh interpreter. Only the preceding program and
its public execution feedback enter the original repair prompt.
"""
import argparse
from contextlib import nullcontext, redirect_stderr, redirect_stdout
from copy import deepcopy
import csv
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import time

SOURCE_SHA = 'b2d2db5887119c18982f08b45baf2f21aa6a6bc8bf5e2121b5a73669f9f07727'
SLOT_PLAN_SHA = 'ac76c49551e396bb122f4de12fa466328515036694f0ec7eae5ebfd34b181383'
SLOT_PLAN = ('review_snapshot/operator/sedonadb-treatments-matched-r0-2026-12-16/'
             'native-caller-screen/complete-alias-instructions/evaluation-plan.json')
EXPECTED = {'RDPro Java': (32,44), 'RDPro Scala': (210,223), 'SedonaDB': (57,40),
            'MDAnalysis': (584,560), 'tslearn': (61,64), 'mir_eval': (21,22),
            'Thumbnailator': (69,74)}

def read(path):
    return json.loads(Path(path).read_bytes())

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def verify(path, expected):
    if sha(path) != expected:
        raise ValueError(f'Changed input: {path}')

def checked(value, message):
    if not value:
        raise ValueError(message)

def save(path, value, *, immutable=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if immutable and path.exists():
        checked(read(path) == value, f'Conflicting checkpoint at {path}')
        return
    tmp = path.with_suffix(f'.{os.getpid()}.tmp')
    tmp.write_text(json.dumps(value, indent=2, sort_keys=True)+'\n')
    os.replace(tmp, path)

def load_module(path):
    sys.path.insert(0, str(path.parent))
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module

def cohort(study, out):
    sources = study/'review_snapshot/review/paper-results-2026-12-16/NATIVE_RESULT_SOURCES.csv'
    verify(sources, SOURCE_SHA)
    groups = []
    with sources.open() as stream:
        for ref in csv.DictReader(stream):
            bank, condition = ref['bank'], ref['condition']
            if condition not in ('O','R'):
                continue
            path = study/ref['completion_under_study_root']
            verify(path, ref['completion_sha256'])
            summary = read(path)
            launch = path.with_name('LAUNCH.json')
            verify(launch, ref['launch_sha256'])
            checked(summary['launch']['sha256'] == ref['launch_sha256'] and
                    Path(summary['launch']['path']) == launch and summary['complete'] and
                    len(summary['rows']) == int(ref['targets']), f'Incomplete source: {path}')
            config = read(launch)
            checked(set(config['api_ids']) == set(summary['rows']) and config['policy']['max_repairs']==2
                    and config['condition']=={'O':'original','R':'generated_readme'}[condition]
                    and config['native_inputs']['models']['audience']=='google:gemini-3.1-flash-lite',
                    'Baseline configuration differs')
            targets = []
            for api in config['api_ids']:
                rows = summary['rows'][api]
                if rows[-1]['outcome'] != 'fail':
                    continue
                checked([(r['logical_round'],r['outcome']) for r in rows]==[(0,'fail'),(1,'fail'),(2,'fail')],
                        f'Incomplete failure chain for {api}')
                targets.append({'api':api,'r2':rows[2]['result'],'r1':rows[1]['result']})
            checked(len(targets) == EXPECTED[bank][condition=='R'], f'Eligibility drift: {bank}/{condition}')
            group = bank.lower().replace(' ','_')+'-'+condition
            groups.append(group)
            save(out/group/'COHORT.json',{'bank':bank, 'condition':condition, 'source':ref, 'targets':targets},
                 immutable=True)
    checked(len(set(groups))==len(groups)==14, 'Expected fourteen independent source groups')
    save(out/'DESIGN.json', {'source_index_sha256':SOURCE_SHA,'groups':groups,'scheduled_baseline':5628,
         'passed_by_second_repair':3563,'eligible_checked_failures':2061,'generation_invalid_excluded':4,
         'denominators':{'marginal_points':'100 * new passes / 5628',
                         'recovery_percent':'100 * new passes / 2061'},
         'model':'google:gemini-3.1-flash-lite','primary_stop':2,'followup_round':3},immutable=True)
    return groups

def round_input(protocol, path, api, number):
    path = Path(path)
    stable = read(path.with_name('STABLE.json'))
    for binding in stable['bindings']:
        protocol.verify(binding)
    result = read(path)
    r = read(path.with_name('ROUND.json'))
    checked(r['api']==api and r['logical_round']==number and set(result['metrics'])=={api}
            and protocol.terminal(result['metrics'][api])==stable['outcome']=='fail',
            f'Prior checked failure mismatch: {path}')
    return result, r

def next_attempt(group_root, protocol, cfg, engine, launch, case, routes, prepare_only):
    from aideal.doc_check_inputs import _strip_fences
    api = case['api']
    output = group_root/'apis'/protocol.digest(api.encode())[:20]/'round_03'
    r2, r2_note = round_input(protocol,case['r2'],api,2)
    r1, _ = round_input(protocol,case['r1'],api,1)
    remove_imports = bool(cfg.comprehension['execute'].get('strip_snippet_imports', False))
    def strip(text):
        return _strip_fences(text, strip_imports=remove_imports)
    previous_text, _ = protocol.feedback(r1,api,2,strip)
    checked(previous_text==r2_note['context'], f'Cannot reproduce prior repair context: {api}')
    context, receipt = protocol.feedback(r2,api,3,strip)
    note = {'api':api,'logical_round':3,'native_round':0,'context':context,'context_receipt':receipt,
            'prior_round':protocol.bind(Path(case['r2']))}
    if api in routes:
        note['consumer_receiver_route'] = routes[api]
    save(output/'ROUND.json',note,immutable=True)
    if prepare_only:
        return
    current = deepcopy(cfg)
    current.error_log = output/'error_log.jsonl'
    current.raw['files']['error_log'] = str(current.error_log)
    current.comprehension['execute'].update(work_dir=str(output/'execution'),output_dir=str(output/'output'),
        study_repair_protocol={'policy':{**protocol.POLICY,'max_repairs':3},'logical_round':3,
              'context_sha256':protocol.digest(context.encode()),'launch_sha256':sha(group_root/'LAUNCH.json')})
    current.raw['comprehension']=current.comprehension
    save(output/'api_manifest.json',[api],immutable=True)
    route = protocol.receiver_route_context(api,routes) if routes else nullcontext()
    with protocol.prompt_context(context,''), route, (output/'console.log').open('a') as log:
        with redirect_stdout(log), redirect_stderr(log):
            result = engine.comprehension_check(current,doc_source=launch['native_inputs']['doc_source'],
                       api=api,execute=True,show_code=True,class_context=False,max_fix_rounds=0,
                       resume=True,doc_scope='relevant',sample=None,manifest=str(output/'api_manifest.json'))
    checked(set(result['metrics'])=={api},'Missing target outcome')
    save(output/'result.json',result)
    row = result['metrics'][api]
    outcome = protocol.terminal(row)
    if outcome in ('provider_pending','infra'):
        raise RuntimeError(f'{outcome} for {api}; see {output}')
    files=[output/'ROUND.json',output/'result.json']
    for attempt in row['attempt_evidence']:
        files.extend(p for p in sorted(Path(attempt).iterdir()) if p.is_file())
    save(output/'STABLE.json',{'api':api,'outcome':outcome,'bindings':[protocol.bind(p) for p in files]},
         immutable=True)

def worker(study, out, group, prepare_only, limit):
    root = out/group
    source = read(root/'COHORT.json')
    ref = source['source']
    original = (study/ref['completion_under_study_root']).with_name('LAUNCH.json')
    verify(original,ref['launch_sha256'])
    launch = read(original)
    for binding in launch['bindings']:
        verify(binding['path'],binding['sha256'])
    paths = {Path(b['path']).name:Path(b['path']) for b in launch['bindings']}
    spec = read(launch['bindings'][0]['path'])
    if 'matched_native_repair_v2.py' in paths:
        wrapper = load_module(paths['matched_native_repair_v2.py'])
        wrapper.validate_spec_v2(spec)
        protocol = wrapper.load_reviewed_controller(spec['reviewed_controller'])
        wrapper.install_v2(protocol)
    else:
        protocol = load_module(paths.get('matched_repairs_receiver_routes.py') or paths['matched_repairs.py'])
    engine = protocol.load_engine(spec)
    cfg = protocol.configured(spec,engine)
    protocol.verify_inputs(cfg,spec,launch)
    checked(protocol.POLICY==launch['policy'], 'Repair selection policy changed')
    routes=read(spec['receiver_routes']['path'])['consumer_receiver_routes'] if 'receiver_routes' in spec else {}
    save(root/'LAUNCH.json',{'cohort_sha256':sha(root/'COHORT.json'),'runner_sha256':sha(__file__),
         'baseline_launch_sha256':ref['launch_sha256'],'policy':{**protocol.POLICY,'max_repairs':3},
         'native_inputs':launch['native_inputs'],'logical_round':3},immutable=True)
    processed=0
    for case in source['targets']:
        key=protocol.digest(case['api'].encode())[:20]
        checkpoint=root/'apis'/key/'round_03'/'STABLE.json'
        if checkpoint.exists():
            entry=read(checkpoint)
            checked(entry['api']==case['api'],'Wrong case in checkpoint')
            for binding in entry['bindings']:
                protocol.verify(binding)
            continue
        if not prepare_only and processed>=limit:
            break
        next_attempt(root,protocol,cfg,engine,launch,case,routes,prepare_only)
        processed+=1
    protocol.verify_inputs(cfg,spec,launch)
    if prepare_only:
        save(root/'PREFLIGHT.json',{'verified':len(source['targets']),'model_calls':0,
             'prior_prompt_replay':True,'launch_sha256':sha(root/'LAUNCH.json')},immutable=True)
    elif len(list(root.glob('apis/*/round_03/STABLE.json')))==len(source['targets']):
        save(root/'COMPLETE.json',{'verified':len(source['targets']),'launch_sha256':sha(root/'LAUNCH.json')},
             immutable=True)

def supervise(study,out):
    plan_path = study/SLOT_PLAN
    verify(plan_path,SLOT_PLAN_SHA)
    plan=read(plan_path)
    sys.path.insert(0,plan['release_root'])
    from scripts.sedonadb import run_treatment_evaluation_controller as slots
    plan_ref=slots.bind(plan_path)
    slots.verify_plan_inputs(plan_ref,plan)
    groups=cohort(study,out)
    code=str(Path(__file__).resolve())
    with (out/'supervisor.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        pending=groups[:]
        failures={}
        while pending:
            for group in pending[:]:
                root=out/group
                if (root/'COMPLETE.json').exists():
                    pending.remove(group)
                    continue
                prepare_only=not (root/'PREFLIGHT.json').exists()
                argv=[sys.executable,'-Bu',code,'--study',str(study),'--output',str(out),'--group',group]
                if prepare_only:
                    argv.append('--prepare')
                with (root/'worker.log').open('a',buffering=1) as log:
                    if prepare_only:
                        env={**os.environ,'AIDEAL_GOOGLE_REQUEST_TIMEOUT_S':'300','AIDEAL_GOOGLE_MAX_RETRIES':'2'}
                        env.pop('GOOGLE_API_KEY',None)
                        env.pop('GEMINI_API_KEY',None)
                        proc=subprocess.run(argv,env=env,stdout=log,stderr=subprocess.STDOUT)
                    else:
                        with slots.provider_slot(plan,plan_ref,out,{}), slots.private_provider_environment(Path(plan['key_file'])) as env:
                            proc=subprocess.run(argv,env=env,stdout=log,stderr=subprocess.STDOUT)
                if proc.returncode:
                    failures[group]=failures.get(group,0)+1
                    print('Worker stopped:',group,'preflight' if prepare_only else 'evaluation',flush=True)
                    if failures[group]>=2:
                        pending.remove(group)
                if not prepare_only and not proc.returncode:
                    print('Verified third repairs:',group,len(list(root.glob('apis/*/round_03/STABLE.json'))),flush=True)
            save(out/'PROGRESS.json',{g:{'eligible':len(read(out/g/'COHORT.json')['targets']),
                                      'checked':len(list((out/g).glob('apis/*/round_03/STABLE.json'))),
                                      'preflight':(out/g/'PREFLIGHT.json').exists(),
                                      'complete':(out/g/'COMPLETE.json').exists()} for g in groups})
        checked(all((out/g/'COMPLETE.json').exists() for g in groups),'Some groups require review')

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--study',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--group')
    parser.add_argument('--prepare',action='store_true')
    parser.add_argument('--limit',type=int,default=24)
    args=parser.parse_args()
    checked(args.output.resolve()==args.study.resolve()/'repair-depth-followup-2026-12-16','Unexpected output namespace')
    if args.group:
        worker(args.study,args.output,args.group,args.prepare,args.limit)
    else:
        supervise(args.study,args.output)
