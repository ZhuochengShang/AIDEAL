"""Recompute the explicit contract failure counts from deidentified rows.

Run from the release checkout, or pass its path as the sole argument. No model,
network or local experiment archive is required. This checks the accounting,
not the underlying annotation decisions.
"""
import csv
import hashlib
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PAIR_DIGEST = 'a3662b55428c1ac6646fd7eacf72db7209d7aa0acdf9bfaea8dfbe357134595b'


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as handle:
        return list(csv.DictReader(handle))


def verify(condition, description):
    if not condition:
        raise ValueError(description)


def summarize(pairs, events, name):
    """Count all flagged rounds, then count each affected trial only once."""
    for arm in ('O', 'R'):
        flags = [e for e in events if e['condition'] == arm]
        ids = {int(e['paired_row']) for e in flags}
        unmatched = sum(pairs[i]['reference'] == '0' for i in ids)
        no_pass = sum(pairs[i][arm] == '-' for i in ids)
        initial = sum(e['round'] == 'R0' for e in flags)
        print(f'{name}, {arm}: {len(flags)} attempts, {initial} at R0, '
              f'{len(ids)} trials ({unmatched} without a reference), '
              f'{no_pass} still without a pass')


def main(path):
    verify(hashlib.sha256(path.read_bytes()).hexdigest() == PAIR_DIGEST,
           'Expected the pinned paired-apis.csv in its original order')
    pairs = dict(enumerate(read_csv(path), 1))
    events = read_csv(HERE / 'contract-failures.csv')
    seen = set()
    for e in events:
        i, arm, attempt = int(e['paired_row']), e['condition'], e['round']
        key = (i, arm, attempt)
        verify(key not in seen and i in pairs and arm in ('O', 'R') and
               attempt in ('R0', 'R1', 'R2'), f'Invalid or duplicate event {key}')
        seen.add(key)
        outcome = pairs[i][arm]
        verify(outcome == '-' or attempt < outcome,
               f'Failure at or after a credited pass on {key}')
        verify(e['message'] in ('insufficient_or_undocumented', 'unverifiable', 'not_reached')
               and e['review'] in ('forced_after_return', 'prior_error_or_input_limit',
                                   'compile_first', 'sql_error_first')
               and (e['message'] == 'not_reached') == e['review'].endswith('_first'),
               f'Inconsistent coding on {key}')

    broad = [e for e in events if e['message'] != 'not_reached']
    direct = [e for e in broad if e['review'] == 'forced_after_return']
    blocked = [e for e in events if e['message'] == 'not_reached']
    summarize(pairs, direct, 'Forced after return')
    summarize(pairs, broad, 'Broad message screen')
    summarize(pairs, blocked, 'Earlier error prevented the assertion')
    # A program can reach the same assertion more than once. Check attempts
    # and affected API trials separately, including the reference stratum.
    for arm, rounds, unmatched, all_screened in [
        ('O', (1, 4, 5), 4, 20), ('R', (0, 1, 2), 1, 6)
    ]:
        cases = [r for r in direct if r['condition'] == arm]
        affected = {int(r['paired_row']) for r in cases}
        verify(tuple(sum(r['round'] == f'R{i}' for r in cases) for i in range(3)) == rounds,
               f'Forced failures by round changed for {arm}')
        verify(len(affected) == unmatched + 1 and
               sum(pairs[i]['reference'] == '0' for i in affected) == unmatched and
               all(pairs[i][arm] == '-' for i in affected),
               f'Forced failure trial count, reference group or outcome changed for {arm}')
        verify(len({r['paired_row'] for r in broad if r['condition'] == arm}) == all_screened,
               f'Broad review count changed for {arm}')
    removed = {int(e['paired_row']) for e in broad}
    verify(len(removed) == 25, 'Unexpected number of paired exclusions')
    print(f'Sensitivity check excludes {len(removed)} APIs from both conditions.')
    for arm in ('O', 'R'):
        for label, excluded in (('Main', set()), ('Sensitivity', removed)):
            rates = []
            for match in ('1', '0'):
                group = [p for i, p in pairs.items()
                         if i not in excluded and p['reference'] == match]
                successes = sum(p[arm] != '-' for p in group)
                rates.append(100 * successes / len(group))
                print(f'{label}, {arm}, reference={match}: '
                      f'{successes}/{len(group)} ({rates[-1]:.1f}%)')
            print(f'{label}, {arm}, gap: {rates[0] - rates[1]:.1f} percentage points')


if __name__ == '__main__':
    main(Path(sys.argv[1]) if len(sys.argv) == 2 else HERE.parent / 'review-2026-12-27' / 'paired-apis.csv')
