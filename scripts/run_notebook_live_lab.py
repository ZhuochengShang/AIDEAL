#!/usr/bin/env python3
"""One isolated live Gemini example using lab's pinned native repair controller.

Run on lab. The default only prepares inputs; --run makes paid provider calls.
The same root resumes saved evidence. A fresh root makes a fresh generation.
Credentials are loaded solely by the existing supervisor, never by this script.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

BASE = Path(os.environ.get('AIDEAL_LAB_ROOT', Path.home() / 'apps/aideal')).resolve()
STUDY = BASE / 'studies/2026-11-17-latest-stable-canonical'
PROTOCOL = STUDY / 'operator/ablation/2026-11-18/repair-protocol'
API = 'python:mir_eval.util.intervals_to_durations'
ENVIRONMENT = {
    'AIDEAL_GOOGLE_REQUEST_TIMEOUT_S': '300', 'AIDEAL_GOOGLE_MAX_RETRIES': '2',
    'AIDEAL_GOOGLE_MIN_INTERVAL_S': '1.0', 'PYTHONDONTWRITEBYTECODE': '1',
    'OMP_NUM_THREADS': '1', 'OPENBLAS_NUM_THREADS': '1', 'NUMBA_NUM_THREADS': '1',
    'KERAS_BACKEND': 'torch', 'CUDA_VISIBLE_DEVICES': '',
}


def save_once(path, value):
    if path.exists():
        if json.loads(path.read_text()) != value:
            raise ValueError(f'Existing inputs differ: {path}; select a fresh --root')
    else:
        with path.open('x') as stream:
            json.dump(value, stream, indent=2)
            stream.write('\n')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=BASE / 'checks/notebook-live-20261119')
    parser.add_argument('--run', action='store_true', help='Allow one live target, R0 plus at most two code repairs')
    args = parser.parse_args()
    root = args.root.resolve()
    if root == BASE / 'checks' or not root.is_relative_to((BASE / 'checks').resolve()):
        raise ValueError('Notebook diagnostics must live below lab apps/aideal/checks')
    spec = json.loads((PROTOCOL / 'specs/mir_eval.original.json').read_text())
    spec.update(api_ids=[API], output=str(root / 'run'), mode='live')
    root.mkdir(parents=True, exist_ok=True)
    save_once(root / 'spec.json', spec)
    old_plan = json.loads((PROTOCOL / 'PILOT_QUEUE.json').read_text())
    release = Path(old_plan['release'])
    command = [str(BASE / 'venv/bin/python'), str(PROTOCOL / 'matched_repairs.py'),
               '--spec', str(root / 'spec.json')]
    plan = {'schema_version': 1, 'root': str(root), 'release': str(release),
            'scope': 'notebook-one-target-diagnostic', 'workers': 1,
            'jobs': [{'id': 'mir-intervals-original-r0-r2', 'library': 'mir_eval',
                      'stage': 'development', 'command': command + ['--run'],
                      'output': str(root / 'run'),
                      'complete_artifact': str(root / 'run/completion.json')}]}
    save_once(root / 'QUEUE.json', plan)
    os.environ.update(ENVIRONMENT)
    subprocess.run(command + ['--prepare'], env=os.environ, check=True)
    if not args.run:
        print('Prepared only; zero model calls. Add --run to execute.')
        return 0
    sys.path.insert(0, str(release))
    location = importlib.util.spec_from_file_location('notebook_supervisor', release / 'scripts/run_cluster_experiment.py')
    supervisor = importlib.util.module_from_spec(location)
    location.loader.exec_module(supervisor)
    result = supervisor.supervise(plan, Path(os.environ['AIDEAL_LAB_KEY_FILE']).expanduser(), workers=1)
    print(json.dumps(result, indent=2))
    if result['complete']:
        print((root / 'run/completion.json').read_text())
    return 0 if result['complete'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
