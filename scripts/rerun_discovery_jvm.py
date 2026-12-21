"""Isolated correction to the 31-puzzle pilot. Default mode never contacts a model.

Reuse the approved tasks, responses, checker, feedback policy and stopping rule.
Only the input to the JVM wrapper changes. Keep the raw response in the history.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import os
from pathlib import Path
from types import SimpleNamespace

from scripts.replay_discovery_jvm import FREEZE, SIGNATURE, method_body
from studies.discovery import pilot, pilot_checks
from studies.discovery.bank import fingerprint
from studies.followups.paired import digest, file_hash, read, reserve
from workflow.execution import atomic_json, ownership

# Binds the reviewed requests, raw replies and verdicts of all 288 attempts.
HISTORY = '0f3c7ee695072ea6133cfa875bb9d4f94b3967204498db4f5289bd8b5f27ce3e'


class NeedsRepair(Exception):
    """A changed request is ready for review. The offline phase stops here."""


def history(root):
    return digest({str(p.relative_to(root)): file_hash(p) for p in root.glob('*/R*/*.json')
                   if p.name in ('request.json', 'response.json', 'verdict.json')})


def affected(row, original):
    """Use eligibility by syntax alone, never by whether the correction helps."""
    lib = row['library']
    if lib not in SIGNATURE:
        return False
    rounds = sorted((original / row['key']).glob('R*/verdict.json'))
    changed = []
    for p in rounds:
        code = read(p)['body']['code']
        changed.append(method_body(lib, code) != code)
    return any(changed)


def prepare(args):
    first = args.pilot
    os.environ['AIDEAL_JVM_RUNTIME'] = str(first/'jvm-kit')
    if Path(pilot.__file__).resolve() != (first/'src/studies/discovery/pilot.py').resolve():
        raise ValueError('Use the original release on PYTHONPATH')
    spec = SimpleNamespace(study=args.study, bank=args.bank, slots=args.slots,
                           design=first/'reviewed', controls=first/'preflight1')
    freeze, rows, cases = pilot.verify(spec)
    saved = first/'run'
    if (fingerprint(freeze) != FREEZE or read(saved/'freeze.json') != freeze
            or history(saved/'chains') != HISTORY):
        raise ValueError('Original inputs or evidence changed')
    selected = [row for row in rows if affected(row, saved/'chains')]
    if len(selected) != 43:
        raise ValueError('Unexpected affected set')
    manifest = dict(policy='discovery-single-method-v1', original=FREEZE, history=HISTORY,
                    scripts={p.name: file_hash(p) for p in (
                        Path(__file__), Path(__file__).with_name('replay_discovery_jvm.py'))},
                    keys=[r['key'] for r in selected], initial='saved', feedback='original',
                    repairs=2, max_total_calls=372, max_total_usd=2)
    path = args.output/'manifest.json'
    if path.exists():
        if read(path) != manifest:
            raise ValueError('Corrected run identity changed')
    elif args.launch or any(p.name != '.lock' for p in args.output.iterdir()):
        raise ValueError('Prepare in an empty directory first')
    else:
        atomic_json(path, manifest)
    print('Manifest', fingerprint(manifest), flush=True)
    if args.launch and args.launch != fingerprint(manifest):
        raise ValueError('Wrong launch identity')
    return selected, cases


def reusable(original, this, req):
    """Require the exact request and the same conversation up to this point."""
    if not (original/'response.json').exists() or read(original/'request.json') != req:
        return False
    for i in range(int(this.name[1:])):
        prior = 'R' + str(i)
        if read(original.parent/prior/'response.json') != read(this.parent/prior/'response.json'):
            return False
        if read(original.parent/prior/'request.json') != read(this.parent/prior/'request.json'):
            return False
    return True


def reply(args, budget, send, req, folder):
    relative = folder.relative_to(args.output)
    source = args.pilot/'run'/relative
    paid = args.output/'new'/relative
    if reusable(source, folder, req):
        record = read(source/'response.json')
        if paid.exists() or record['checksum'] != digest([req, record['body']]):
            raise ValueError('Conflict in saved response')
        atomic_json(folder/'reuse.json', dict(source=str(relative), checksum=record['checksum']))
        return record['body']
    if folder.name not in ('R1', 'R2'):
        raise ValueError('Never regenerate a first answer')
    if not send:
        raise NeedsRepair
    # Only real dispatches enter the additional billing ledger. An interrupted
    # provider request must be reconciled before the budget can be reopened.
    if (paid/'response.json').exists():
        record = read(paid/'response.json')
        if read(paid/'request.json') != req or record['checksum'] != digest([req, record['body']]):
            raise ValueError('Paid reply mismatch')
        return record['body']
    atomic_json(paid/'request.json', req)
    response = budget.call(send, req, paid)
    atomic_json(paid/'response.json', dict(body=response, checksum=digest([req, response])))
    return response


def corrected_check(study, row, case, code, folder):
    """Log the exact text compiled. Keep the response and diagnostic unedited."""
    lib = row['library']
    submitted = method_body(lib, code)
    # A checker interruption must never splice two executions into one receipt.
    location = folder / ('check-%03d' % len(list(folder.glob('check-*'))))
    location.mkdir()
    result = pilot_checks.evaluate(study, lib, case, submitted, row['aliases'], location/'private')
    return dict(result, wrapper=dict(removed=code != submitted, submitted=submitted,
                                     evidence=location.name))


def execute(args):
    rows, cases = prepare(args)
    old = pilot.Budget(args.pilot/'run')
    if (old.dispatched, old.spent) != (288, 484569000):
        raise ValueError('Original usage changed')
    # Share the initial ceiling across the original pilot AND this correction.
    budget = pilot.Budget(args.output/'new')
    budget.dispatched += old.dispatched
    budget.spent += old.spent

    def lane(n):
        todo = [r for r in rows[n::2] if not (args.output/'chains'/r['key']/'result.json').exists()]
        if not todo:
            return
        lane_root = args.output / f'lane-{n}'
        lane_root.mkdir(exist_ok=True)
        with reserve(args.slots, lane_root) if args.launch else nullcontext() as send:
            for row in todo:
                case = cases[row['pair']]
                def check(code, folder):
                    return corrected_check(args.study, row, case, code, folder)
                def generate(req, folder):
                    return reply(args, budget, send, req, folder)
                try:
                    result = pilot.chain(row, case, args.output, generate, check)
                    if result is None:
                        raise ValueError('Incomplete program needs review')
                    state = 'passed' if result['attempts'][-1]['passed'] else 'failed'
                except NeedsRepair:
                    state = 'waiting'
                print(row['key'], state, flush=True)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(lane, [0, 1]))
    chains = args.output/'chains'
    pending = [str(p.parent.relative_to(chains)) for p in sorted(chains.glob('*/R*/request.json'))
               if not (p.parent/'response.json').exists()]
    progress = dict(affected=len(rows), completed=len(list(chains.glob('*/result.json'))),
                    reused=len(list(chains.glob('*/R*/reuse.json'))), pending=pending,
                    new_calls=budget.dispatched-old.dispatched,
                    new_usd=(budget.spent-old.spent)/1e9, total_usd=budget.spent/1e9)
    atomic_json(args.output/'progress.json', progress)
    print(progress, flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('pilot', 'bank', 'study', 'slots', 'output'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--launch', help='Digest of the corrected manifest to enable changed repairs')
    args = parser.parse_args()
    os.umask(0o077)
    with ownership(args.output):
        execute(args)
