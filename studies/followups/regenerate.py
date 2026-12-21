"""Spend only the new regeneration calls. Independently replay the earlier repair arm first."""
import argparse
import os
from pathlib import Path

from workflow.execution import atomic_json, ownership
from . import paired as p


def run(root, rows, generate):
    results = []
    for index, row in enumerate(rows):
        task = row['task']
        def score(code, directory):
            from .rdpro import check
            return check(root['study'], task, code, directory/'checks')
        if row['initial']['passed'] or not row['initial']['checked']:
            raise ValueError('An unchecked or successful initial program cannot enter this cohort')
        fresh = []
        for n in (1, 2):
            # Each regeneration sees the identical original task. It never sees
            # the previous code, checker feedback, model response or repair arm.
            folder = root['output']/f'case-{index+1:03d}'/f'regenerate-{n}'
            value = p.recorded(folder, row['request'], generate, score)
            fresh.append(value)
            if value['passed']:
                break
        results.append(dict(task=task, kind=row['kind'], initial=row['initial'],
                            branches=dict(repair=row['repairs'], regenerate=fresh)))
        atomic_json(root['output']/'results.json', results)
        print(f'RDPro {index+1}/{len(rows)} complete', flush=True)
    return results


def main():
    from . import rdpro
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('study_root', type=Path)
    cli.add_argument('verified', type=Path)
    cli.add_argument('output', type=Path)
    cli.add_argument('--slots', type=Path)
    cli.add_argument('--run', metavar='APPROVED_MANIFEST')
    args = cli.parse_args()
    os.umask(0o077)
    root = args.output.resolve()
    rows = rdpro.cohort(args.study_root)
    checked = p.read(args.verified)
    if (len(rows) != 13 or len({r['task'] for r in rows}) != 13 or
            checked['cohort'] != p.digest(rows) or not checked['passed'] or
            checked['cases'] != 13 or checked['source_sha256'] != p.file_hash(Path(rdpro.__file__))):
        raise ValueError('A complete independent replay of all Original failures is required')
    preview = [r['request'] for r in rows]
    if any(set(r) != {'prompt', 'system', 'model', 'max_output_tokens', 'temperature'}
           or r['model'] != p.MODEL or r['temperature'] != 0.0 or r['max_output_tokens'] != 4096
           for r in preview):
        raise ValueError('Request settings or exposure changed')
    sources = [Path(rdpro.__file__),Path(__file__),Path(p.__file__)] + [
        p.HERE.parents[1]/'workflow'/name for name in ('model_adapter.py','response_status.py')]
    plan = dict(study='rdpro', cases=p.digest(rows), replay=p.file_hash(args.verified),
                code={path.name:p.file_hash(path) for path in sources},
                fixed_document='Original', max_calls=26, audience=p.MODEL)
    receipt = p.digest(plan)
    with ownership(root):
        print('RDPro manifest', receipt, flush=True)
        manifest = root/'plan.json'
        if not manifest.exists() and not args.run and all(x.name=='.lock' for x in root.iterdir()):
            atomic_json(manifest, plan)
            atomic_json(root/'preview.json',preview)
        if p.read(manifest) != plan or p.read(root/'preview.json') != preview:
            raise ValueError('Inputs changed, preserve the original folder')
        if not args.run:
            return
        if receipt != args.run or not args.slots:
            raise ValueError('Missing reviewed manifest or slots')
        (root/'slot').mkdir(exist_ok=True)
        with p.reserve(args.slots,root/'slot') as generate:
            results = run(dict(study=args.study_root,output=root), rows, generate)
        atomic_json(root/'complete.json', dict(manifest=receipt, cases=len(results), results=p.digest(results)))


if __name__ == '__main__':
    main()
