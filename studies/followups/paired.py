"""Matched feedback studies. Run offline preparation first, then pin the manifest.

Each inference uses a separate SDK request. Inputs, raw responses and verdicts
are private. An interrupted provider request needs reconciliation, never a
silent second charge. A checker interruption can reuse the response.
"""
from contextlib import contextmanager
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from workflow.execution import atomic_json, ownership
from workflow.response_status import classify_record, strip_code_fence

HERE = Path(__file__).resolve().parent
MODEL = 'gemini-3.1-flash-lite'
SQL = ('Original', 'Generated')
SLOT_HASH = 'ac76c49551e396bb122f4de12fa466328515036694f0ec7eae5ebfd34b181383'
SYSTEM = ("Solve the stated SedonaDB 0.5.0 task. Follow the requested SQL format exactly. "
          "Treat documentation as reference material. Return only the requested SQL, "
          "without Python or explanatory text.")


def digest(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, allow_nan=False).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    return json.loads(path.read_text())


def order(key, options):
    """Assign a deterministic order without conditioning on the outcome."""
    return sorted(options, key=lambda x: digest(['feedback-protocol-1', key, x]))


def sql_requests(tasks, docs, public_prompt):
    """Expose one primary reference and the public input. Never serialize the task."""
    rows = []
    for task in tasks:
        for doc in order(task['id'], SQL):
            reference = docs[doc][task['api']]
            if not isinstance(reference, str) or not reference.strip():
                raise ValueError('Missing primary API documentation')
            prompt = f"Reference material\n{reference}\n\nTask\n{public_prompt(task)}"
            rows.append(dict(task=task['id'], document=doc, kind=task['kind'],
                             request=dict(system=SYSTEM, prompt=prompt, model=MODEL,
                                          max_output_tokens=8192, temperature=0.0)))
    if not tasks or len(set(t['id'] for t in tasks)) != len(tasks):
        raise ValueError('Missing or repeated task')
    return rows


def paired_sql(base, case, attempt):
    """A single checked R0 failure is shared. Each branch can spend two more calls."""
    first = attempt('initial', 0, base)
    branches = {}
    # Receipt of a refusal or truncated R0 supplies no executable failure to pair.
    if first['checked'] and not first['passed']:
        for strategy in order(case, ['repair', 'regenerate']):
            previous = first
            runs = branches[strategy] = []
            for number in (1, 2):
                request = dict(base)
                if strategy == 'repair':
                    request['prompt'] += (
                        '\n\nRevise the previous SQL using the public feedback. Keep the same task.\n'
                        + previous['code'] + '\n\nPublic feedback\n' + previous['public_feedback'])
                previous = attempt(strategy, number, request)
                runs.append(previous)
                if previous['passed'] or (strategy == 'repair' and not previous['checked']):
                    break
    return dict(initial=first, branches=branches)


def pair_rows(rows):
    """The case builder verifies the exact suffix against each original request."""
    grouped = {}
    for row in rows:
        arms = grouped.setdefault(row['pair_id'], {})
        if row['arm'] in arms:
            raise ValueError('Duplicate feedback arm')
        arms[row['arm']] = row
    if not grouped:
        raise ValueError('No hint pairs')
    for arms in grouped.values():
        if set(arms) != {'with_hint', 'without_hint'}:
            raise ValueError('Incomplete hint pair')
        plus, minus = arms['with_hint'], arms['without_hint']
        if any(plus[k] != minus[k] for k in
               ('system','model','max_output_tokens','temperature','bank','api')):
            raise ValueError('Unmatched hint arms')
        if '[AIDEAL fix:' not in plus['user'] or '[AIDEAL fix:' in minus['user']:
            raise ValueError('Hint removal not confirmed')
    return grouped


def hint_request(row):
    req = {k: row[k] for k in ('system', 'model', 'temperature', 'max_output_tokens')}
    return dict(req, prompt=row['user'])


@contextmanager
def reserve(slot_plan, directory):
    """Use the lab controller only for the shared capacity limit and provider child."""
    from scripts.sedonadb import run_treatment_evaluation_controller as slots
    if file_hash(slot_plan) != SLOT_HASH:
        raise ValueError('Unknown provider plan')
    ref, plan = slots.bind(slot_plan), read(slot_plan)
    slots.verify_plan_inputs(ref, plan)
    with slots.provider_slot(plan, ref, directory, {}):
        # Hold one shared slot for a serial worker. Only the SDK process receives a key.
        def generate(req, folder):
            slots.verify_plan_inputs(ref, plan)
            with slots.private_provider_environment(Path(plan['key_file'])) as env:
                return provider(req, folder, env)
        yield generate


def provider(req, directory, env):
    cmd = [sys.executable, str(HERE.parents[1] / 'workflow' / 'model_adapter.py')]
    with (directory / 'dispatched').open('x') as f:
        f.write(str(time.time()))
    start = time.monotonic()
    proc = subprocess.run(cmd, input=json.dumps(req), text=True, capture_output=True,
                          env=env, timeout=300, cwd=directory)
    elapsed = time.monotonic() - start
    if proc.returncode:
        # Never write a provider traceback or a credential to the trial directory.
        status = next((x for x in ['402', '429', '403', '503', '504', 'Timeout']
                       if x in proc.stderr), 'provider_error')
        atomic_json(directory/'interrupted.json', dict(status=status, seconds=elapsed))
        raise RuntimeError(f'Provider interrupted ({status}). Reconcile before retry.')
    response = json.loads(proc.stdout)
    response['model_seconds'] = elapsed
    return response


def recorded(folder, req, generate, check):
    """Resume only the same request and reuse a checked response after an interruption."""
    folder.mkdir(parents=True, exist_ok=True)
    q, r, v = [folder / (k+'.json') for k in ('request','response','verdict')]
    if q.exists() and read(q) != req:
        raise ValueError('Request changed')
    if not q.exists():
        if r.exists() or v.exists():
            raise ValueError('Lost request')
        atomic_json(q, req)
    if not r.exists():
        if (folder/'dispatched').exists() or v.exists():
            raise ValueError('Check earlier provider dispatch before any retry')
        response = generate(req, folder)
        if not isinstance(response.get('usage'), dict):
            raise ValueError('Missing provider token counts')
        atomic_json(r, dict(body=response, checksum=digest([req, response])))
    record = read(r)
    if record['checksum'] != digest([req, record['body']]):
        raise ValueError('Changed response')
    answer = classify_record(record['body'])
    if answer['solution_state']['status'] == 'provider_failure':
        raise ValueError('Provider failure has no score')
    if not v.exists():
        code = strip_code_fence(answer['code'])
        checked = answer['solution_state']['executable']
        start = time.monotonic()
        verdict = (check(code, folder) if checked else
                   dict(passed=False, public_feedback='', status=answer['response_kind']))
        if type(verdict.get('passed')) is not bool or not isinstance(verdict.get('public_feedback'), str):
            raise ValueError('Checker produced no usable verdict')
        data = dict(verdict, code=code, checked=checked, usage=answer['usage'],
                    model_seconds=answer['model_seconds'], check_seconds=time.monotonic()-start)
        atomic_json(v, dict(body=data, checksum=digest([record['checksum'], data])))
    saved = read(v)
    if saved['checksum'] != digest([record['checksum'], saved['body']]):
        raise ValueError('Changed verdict')
    return saved['body']


def execute(args, root, stage, rows, scorer):
    """One namespace per study. Requests shown at preparation exclude private checks."""
    files = ['paired.py'] + (['sql_bank.py', 'sql_docs.py'] if stage == 'sql' else ['hint_pairs.py'])
    fingerprints = {name: file_hash(HERE/name) for name in files}
    for name in ('model_adapter.py', 'response_status.py', 'execution.py'):
        fingerprints[name] = file_hash(HERE.parents[1] / 'workflow' / name)
    plan = dict(study=stage, code=fingerprints, cases=digest(rows),
                limits=dict(model=MODEL, max_calls=len(rows)*(5 if stage=='sql' else 1)),
                environment=file_hash(Path(args.sql_python)) if stage=='sql' else None)
    if stage=='sql':
        plan['bank'] = file_hash(HERE/'sql_tasks.json')
    frozen = root/'plan.json'
    if frozen.exists() and read(frozen) != plan:
        raise ValueError('Protocol changed. Create a fresh study directory.')
    if not frozen.exists():
        if args.run or any(p.name != '.lock' for p in root.iterdir()):
            raise ValueError('Prepare in an empty directory before running')
        atomic_json(frozen, plan)
    preview = [r['request'] if stage=='sql' else hint_request(r) for r in rows]
    if any(r['model'] != MODEL or not 0 < r['max_output_tokens'] <= 8192 for r in preview):
        raise ValueError('Unapproved request settings')
    receipt = digest(plan)
    print(json.dumps(dict(study=stage, manifest=receipt, cases=len(rows), limits=plan['limits'],
                          preview_characters=sum(len(r['prompt'])+len(r['system']) for r in preview))),
          flush=True)
    if not args.run:
        if (root/'preview.json').exists() and read(root/'preview.json') != preview:
            raise ValueError('Do not replace an existing preview')
        atomic_json(root/'preview.json', preview)
        return
    if args.run != receipt or read(root/'preview.json') != preview or not args.slots:
        raise ValueError('Run needs the approved offline manifest, preview and slot plan')
    (root / 'slot').mkdir(exist_ok=True)
    with reserve(args.slots, root / 'slot') as generate:
        run_cases(root, stage, rows, receipt, scorer, generate)


def run_cases(root, stage, rows, receipt, scorer, generate):
    results = []
    cases = rows if stage=='sql' else list(pair_rows(rows).items())
    for index, case in enumerate(cases):
        folder = root / f'case-{index+1:03d}'
        if stage=='sql':
            def attempt(arm, i, req):
                return recorded(folder / f'{arm}-{i}', req, generate,
                                lambda code, dest: scorer(case, code, dest))
            result = paired_sql(case['request'], [case['task'],case['document']], attempt)
            result.update({k:case[k] for k in ('task','document','kind')})
        else:
            key, arms = case
            result = dict(pair_id=key, api=arms['with_hint']['api'], bank=arms['with_hint']['bank'])
            for arm in order(key, arms):
                row = arms[arm]
                result[arm] = recorded(folder/arm, hint_request(row), generate,
                                       lambda code, dest: scorer(row, code, dest))
        results.append(result)
        atomic_json(root/'results.json', results)
        print(f'{stage} {len(results)}/{len(cases)} complete', flush=True)
    atomic_json(root/'complete.json', dict(manifest=receipt, cases=len(results), results=digest(results)))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('study', choices=['sql','hints'])
    p.add_argument('input', type=Path, help='Private documents JSON or hint pairs JSONL')
    p.add_argument('output', type=Path)
    p.add_argument('--sql-python', default=sys.executable)
    p.add_argument('--slots', type=Path)
    p.add_argument('--run', metavar='APPROVED_MANIFEST')
    args = p.parse_args()
    os.umask(0o077)
    if args.study == 'sql':
        from . import sql_bank
        controls = sql_bank.controls(python=args.sql_python)
        if not controls['passed'] or controls['tasks']!=16 or controls['inputs']!=64:
            raise ValueError('SQL controls incomplete')
        if file_hash(args.input) != 'f165870a7f070c3ac5878ffb967aa6baf1ef05643b8d1e149927a4e49e6d3629':
            raise ValueError('Original or generated document text changed')
        tasks = {t['id']:t for t in sql_bank.tasks()}
        rows = sql_requests(list(tasks.values()), read(args.input), sql_bank.public_prompt)
        def scorer(row, code, folder):
            return sql_bank.check(tasks[row['task']], code, python=args.sql_python)
    else:
        from . import hint_pairs
        if file_hash(args.input) != '1bacd179e3e79e1ce260a9243aa20e21afcbae44658a723eab6da24dd8d9af33':
            raise ValueError('Matched hint prompts changed')
        rows = [json.loads(line) for line in args.input.read_text().splitlines()]
        if len(pair_rows(rows)) != 15:
            raise ValueError('Expected 15 matched deliveries')
        if args.run and not callable(getattr(hint_pairs,'check',None)):
            raise ValueError('Hint checker unavailable')
        def scorer(row, code, folder):
            return hint_pairs.check(row, code, directory=folder/'execution')
    with ownership(args.output):
        execute(args, args.output.resolve(), args.study, rows, scorer)
        if args.study == 'sql':
            atomic_json(args.output/'controls.json', controls)


if __name__ == '__main__':
    main()
