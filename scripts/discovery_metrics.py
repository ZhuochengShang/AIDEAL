"""Recompute the 31-puzzle comparison from public flags without running models."""
import argparse
from collections import Counter
import csv
from pathlib import Path


DEFAULT = Path(__file__).resolve().parents[1] / 'evidence/discovery-31/outcomes.csv'
FIELDS = 'puzzle library level prompt aliases rechecked before outputs accepted strict target_alias'.split()
LIBRARIES = dict(rdpro=8, thumbnailator=9, sedonadb=5, mir_eval=4, mdanalysis=3, tslearn=2)
LEVELS = dict(easy=11, medium=11, hard=9)
PROMPTS = ('guided', 'discovery')
ROUNDS = ('R0', 'R1', 'R2', 'Failed')
N = sum(LIBRARIES.values())


def validate(rows):
    """Reject broken pairs or inconsistent records before counting successes."""
    subjects, cells = {}, set()
    for i, r in enumerate(rows, 2):
        if set(r) != set(FIELDS):
            raise ValueError(f'Row {i} has unexpected fields')
        if any(r[k] not in ('0', '1') for k in ('aliases', 'rechecked', 'strict', 'target_alias')):
            raise ValueError(f'Row {i} has an invalid flag')
        if any(r[k] not in ROUNDS for k in ('before', 'outputs', 'accepted')):
            raise ValueError(f'Row {i} has an invalid round')
        p = r['puzzle']
        key = p, r['prompt'], r['aliases']
        if key in cells or r['prompt'] not in PROMPTS:
            raise ValueError(f'Row {i} has a duplicate or unknown condition')
        cells.add(key)
        subject = r['library'], r['level']
        if subjects.setdefault(p, subject) != subject:
            raise ValueError(f'Row {i} changes the library or difficulty within a puzzle')
        if r['rechecked'] == '0' and r['before'] != r['accepted']:
            raise ValueError(f'Row {i} changed without a recheck')
        # An earlier program can match outputs without meeting the call requirement.
        if ROUNDS.index(r['outputs']) > ROUNDS.index(r['accepted']):
            raise ValueError(f'Row {i} passed before its output matched')
        if r['accepted'] == 'Failed' and '1' in (r['strict'], r['target_alias']):
            raise ValueError(f'Row {i} credits a failed program')
        if r['target_alias'] == '1' and r['aliases'] == '0':
            raise ValueError(f'Row {i} credits a disabled alias')
    if set(subjects) != set(map(str, range(1, N + 1))) or len(cells) != 4 * N:
        raise ValueError(f'Expected all four conditions for each of {N} puzzles')
    if (Counter(lib for lib, _ in subjects.values()) != LIBRARIES or
            Counter(level for _, level in subjects.values()) != LEVELS):
        raise ValueError('Unexpected library or difficulty distribution')


def report(rows):
    validate(rows)
    lines = [f'Each row covers {N} puzzles. Before uses the earlier evaluator.',
             'Prompt     Aliases  Before   R0  By R1  By R2  Outputs  Strict']
    for prompt in PROMPTS:
        passed = []
        for flag, label in [('0', 'off'), ('1', 'on')]:
            group = [r for r in rows if r['prompt'] == prompt and r['aliases'] == flag]
            before = sum(r['before'] != 'Failed' for r in group)
            outputs = sum(r['outputs'] != 'Failed' for r in group)
            strict = sum(int(r['strict']) for r in group)
            rounds = Counter(r['accepted'] for r in group)
            passed.append({r['puzzle'] for r in group if r['accepted'] != 'Failed'})
            lines.append(f"{prompt:<10} {label:<7} {before:>7} {rounds['R0']:>4} "
                         f"{rounds['R0'] + rounds['R1']:>6} {len(passed[-1]):>6} {outputs:>8} {strict:>7}")
        off, on = passed
        lines.append(f'  With aliases by R2, {len(on - off)} gained and {len(off - on)} lost.')
    lines += ['R0 through R2 count cumulative output matches with evidence of library use.',
              'Outputs counts puzzles with any matching attempt, even without library evidence.',
              'Strict also requires evidence for every target API in the accepted program.']
    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('csv', nargs='?', type=Path, default=DEFAULT)
    args = parser.parse_args()
    with args.csv.open(encoding='utf-8-sig', newline='') as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != FIELDS:
            parser.error('Unexpected outcome columns')
        print(report(list(reader)))


if __name__ == '__main__':
    main()
