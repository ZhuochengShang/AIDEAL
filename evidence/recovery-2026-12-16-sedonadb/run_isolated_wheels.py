"""Resume native admission with separate Cargo build trees for each source.

Reuse the hash-verified treatment proposals. Publish a new evaluation plan and
start the six audiences only after the native controls and baseline match pass.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def read(path):
    return json.loads(Path(path).read_bytes())


def bound(path):
    return {'path': str(path.resolve(strict=True)), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}


def check(ref):
    path = Path(ref['path'])
    if bound(path)['sha256'] != ref['sha256']:
        raise ValueError(f'Changed input: {path}')
    return path


def save(path, value):
    with path.open('x') as stream:
        json.dump(value, stream, indent=2)
        stream.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('release', type=Path)
    args = parser.parse_args()
    base, release = args.root.resolve(strict=True), args.release.resolve(strict=True)
    caller = base/'native-caller-screen'
    earlier = caller/'vendored-s2-matched-repair-policy'
    failure = earlier/'admission/steps/01-build.json'
    if bound(failure)['sha256'] != '5c26b9f667e149dbdfa9dabfe4ac4747d472710cf5ce6fc8105654271804d986':
        raise ValueError('Unexpected previous build receipt')
    old_plan = caller/'complete-alias-instructions/evaluation-plan.json'
    if bound(old_plan)['sha256'] != 'ac76c49551e396bb122f4de12fa466328515036694f0ec7eae5ebfd34b181383':
        raise ValueError('Unrecognized previous plan')
    plan = read(old_plan)
    if Path(plan['output_root']).exists() or (earlier/'admission/COMPLETE.json').exists():
        raise ValueError('Previous native run already advanced')
    root = caller/'isolated-wheel-builds'
    root.mkdir(exist_ok=False)
    lock = (root/'controller.lock').open('a')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    old_release = Path(plan['release_root'])
    for name, ref in plan['release_files'].items():
        current = bound(release / check(ref).relative_to(old_release))
        if (current['sha256'] != ref['sha256']) != (name == 'build_treatment_runtimes'):
            raise ValueError('Unexpected release difference: '+name)
        plan['release_files'][name] = current
    plan.update(release_root=str(release),controller_root=str(root/'evaluation-controller'),
                admission_complete=str(root/'admission/COMPLETE.json'),base_specs_root=str(root/'base-specs'),
                package=str(root/'evaluation-package'),output_root=str(root/'evaluation-results'))
    plan_file=root/'evaluation-plan.json'
    save(plan_file,plan)
    ready = read(caller/'READY.json')
    auth=read(check(ready['authoring_plan']))
    tools=read(earlier/'toolchain.json')
    for ref in tools.values():
        check(ref)
    auth_refs=read(earlier/'authoring-source.json')['receipts']
    alias,*hints=[check(ref) for ref in auth_refs]
    charged = [check(x) for x in ready['authoring_cost_receipts']]
    if len(set(charged))!=5 or not set([alias,*hints]) <= set(charged):
        raise ValueError('Unreconciled development calls')
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1',
         'PYTHONPATH':str(release)+':'+str(release/'vendor/aideal_engine/src')}
    for key in ('GOOGLE_API_KEY','GEMINI_API_KEY','CARGO_TARGET_DIR','CARGO_BUILD_BUILD_DIR'):
        env.pop(key,None)
    original=read(check(tools['original_runtime']))
    geos=read(check(tools['geos']))
    for ref in geos['libraries'].values():
        check(ref)
    toolbin=Path('/home/zshan011/apps/aideal/envs/2026-12-15-sedonadb-build/bin')
    env.update(geos['build_environment'],PATH=str(toolbin)+':'+env['PATH'],
               CMAKE_PREFIX_PATH=str(base/'native-s2-build/prefix'),OPENSSL_ROOT_DIR='/home/zshan011/anaconda3',
               CMAKE_TOOLCHAIN_FILE=str(check(tools['cmake_toolchain'])),CMAKE_BUILD_PARALLEL_LEVEL='3',CARGO_BUILD_JOBS='3')
    runtime='/home/zshan011/apps/aideal/envs/2026-11-16-sedonadb/bin/python'
    python=plan['controller_python']['path']
    def step(name,argv):
        start=time.time()
        with (root/(name+'.log')).open('x') as log:
            result=subprocess.run([str(x) for x in argv],env=env,cwd=release,stdout=log,stderr=subprocess.STDOUT)
        save(root/(name+'-status.json'),dict(start=start,seconds=time.time()-start,returncode=result.returncode))
        result.check_returncode()
    controller=[python,'-Bu','-m','scripts.sedonadb.run_treatment_evaluation_controller','--plan',plan_file]
    step('plan-check',controller+['--check-only'])
    save(root/'HANDOFF.json',dict(previous_failure=bound(failure),plan=bound(plan_file),
        builder=plan['release_files']['build_treatment_runtimes'],authoring=auth_refs,
        resource_cost_receipts=[bound(x) for x in charged],archive=bound(old_plan),
        compiler_output='fresh Cargo target and intermediate files for each of four library variants'))
    step('admission',[runtime,'-Bu','-m','scripts.sedonadb.run_treatment_admission',
         '--alias-readiness',auth['alias']['readiness']['path'],'--alias-authoring',alias,
         '--hint-readiness',auth['hints'][0]['readiness']['path'],
         *[x for path in hints for x in ['--hint-authoring',path]],'--development-ledger',check(ready['development_ledger']),
         '--baseline-source',base.parent/'sedonadb-treatments-2026-12-15/source-baseline',
         '--source-revision','751453f04cd6e09842adf3073b2b3dac7d1777bc','--selected-manifest',check(plan['selected_manifest']),
         '--maturin',toolbin/'maturin','--python',runtime,'--expected-registry',release/'studies/sedonadb/evidence/configured_registry.json',
         '--output',root/'admission'])
    rebuilt=root/'admission/build/preflight/baseline.json'
    for key in ('features','scalar_names','aggregate_names','operator_smokes'):
        if original[key]!=read(rebuilt)[key]:
            raise ValueError('Baseline mismatch for '+key)
    save(root/'BASELINE_COMPARISON.json',dict(rebuilt=bound(rebuilt),original=tools['original_runtime']))
    step('evaluation',controller)
    step('report',[python,'-Bu','-m','scripts.sedonadb.summarize_treatment_results',
         '--controller-completion',root/'evaluation-controller/COMPLETION.json',
         *[x for path in charged for x in ['--authoring',path]],'--input-price','0.25','--output-price','1.50',
         '--output',root/'final-report'])


if __name__=='__main__':
    main()
