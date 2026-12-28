"""Exercise the archived controller and prompt renderer with a synthetic trial.

Run as a script in its own process. No provider, generated code or study records
are needed. The three candidate programs and execution outcomes are scripted.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scripts import run_original_micro as engine
from aideal import prompts
from aideal.doc_check_inputs import _strip_fences

# The archived adapter imports the shared controller and context from its own
# directory. The short-lived process keeps these historical imports isolated.
from scripts.sedonadb.matched_treatment_repairs import _load_shared_runner
runner = _load_shared_runner()

API = 'python:example.total'
PROGRAMS = (
    'value = total(3, 7)\nassert value == 10',
    'value = total([3, 7])\nassert value == 11',
    'value = total([3, 7])\nassert value == 10\nprint("__CHECK__ python:example.total", value)',
)
MESSAGES = (
    'TypeError: total() takes one array\n[AIDEAL fix:array] Pass both values in one list.',
    'AssertionError: expected 11, observed 10',
    '',
)


def render(previous):
    """Pass the preceding round through the same prompt hook as the study."""
    config = SimpleNamespace(root=HERE, raw={}, project_name='Example', language='Python')
    with runner.prompt_context(previous, 'sum_values(values) calls total(values).'):
        return prompts.load(
            config, 'aideal/comprehension_write_exec',
            api_name=API, api_body='total(values) returns the sum of a list of integers.',
            available_inputs='Use the integers 3 and 7.', receiver='Module function.',
            execution_context='The scaffold supplies total and sum_values.',
            known_failures='(none yet)', io_hints='', exec_hints='',
        )


def execute(api, number, root, previous):
    """Write only the public artifacts needed by the archived feedback reader."""
    system, user = render(previous)
    engine.atomic_json(root / 'request.json', dict(api=api, system=system, user=user))
    (root / 'response.txt').write_text(PROGRAMS[number])
    (root / 'stdout.txt').write_text('__CHECK__ python:example.total 10' if number == 2 else '')
    (root / 'stderr.txt').write_text(MESSAGES[number])
    engine.atomic_json(root / 'execution.json', {'exit_code': int(number != 2)})
    return {'metrics': {api: {'status': 'pass' if number == 2 else 'fail',
                              'error': MESSAGES[number], 'attempt_evidence': [str(root)]}}}


def trace(directory, attempt=execute):
    return runner.run_chain(
        API, directory, engine, attempt,
        lambda prior, api, number: runner.feedback(prior, api, number, _strip_fences),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--show-prompts', action='store_true', help='Print both messages for each round.')
    args = parser.parse_args()
    print('Synthetic trial. No provider calls or generated code execution.')
    with tempfile.TemporaryDirectory() as tmp:
        for row in trace(Path(tmp)):
            n = row['logical_round']
            root = Path(row['result']).parent
            print(f"R{n} {row['outcome']}")
            if args.show_prompts:
                request = runner.read(root / 'request.json')
                print(request['system'], request['user'], sep='\n')
            else:
                context = runner.read(root / 'ROUND.json')['context']
                print(json.dumps(json.loads(context), indent=2) if context else 'No prior attempt.')
            print('Scripted reply', PROGRAMS[n], sep='\n')


if __name__ == '__main__':
    main()
