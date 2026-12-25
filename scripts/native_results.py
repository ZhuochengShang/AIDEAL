"""Read the final six-library comparison once for the CLI and dashboard.

One row in six-trials.csv holds all eight outcomes for a single eligible API.
An R1 or R2 marks its *first* credited pass. A missing cell is never a failure.
"""
import csv
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

RELEASE = 'native-2026-12-22'
DEFAULT = Path(__file__).resolve().parents[1] / 'evidence' / RELEASE
BANKS = {'RDPro Scala': 261, 'SedonaDB': 217, 'MDAnalysis': 1482,
         'tslearn': 352, 'mir_eval': 178, 'Thumbnailator': 221}
TOTAL = 'All six libraries'
LABEL = {'O': 'Original', 'R': 'README only', 'A': 'Aliases only', 'H': 'Error hints only',
         'RAH': 'Combined', 'RA': 'README + aliases', 'RH': 'README + hints', 'AH': 'Aliases + hints'}
ROUNDS = ('R0', 'R1', 'R2')
NO_PASS = 'no pass'


@dataclass
class Snapshot:
    """Only reviewed totals are passed to the renderer, never raw API strings."""

    first: dict             # (library, condition) -> (first R0, first R1, first R2)
    compared: dict          # library -> (both, original only, generated only, neither)
    changes: dict           # condition -> (gained, lost) compared with Original
    persistent: int         # no screened pass under any of the eight settings
    hints: tuple            # repair requests, delivered hints, next recorded passes


def records(path, *columns):
    """Index a small public table, rejecting truncated rows and ambiguous keys."""
    data = {}
    with path.open(encoding='utf-8-sig', newline='') as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f'Missing or duplicate header in {path.name}')
        for row in reader:
            key = tuple(row[k] for k in columns)
            if None in row or any(not v for v in row.values()):
                raise ValueError(f'Incomplete row in {path.name} at line {reader.line_num}')
            if key in data:
                raise ValueError(f'Duplicate key in {path.name} at line {reader.line_num}')
            data[key] = row
    return data


def verify_persistent(folder, expected):
    """Separate failures from recorded passes withheld after reviewing their checks."""
    rows = records(folder / 'persistent.csv', 'library', 'api')
    if rows.keys() != expected:
        raise ValueError('Persistent API list differs from the screened trial outcomes')
    for row in rows.values():
        endings = {row[code] for code in LABEL}
        if not endings <= {'Passed', 'Stopped', 'Failed'}:
            raise ValueError('Unexpected terminal status in persistent.csv')
        reason = ('Screened out' if 'Passed' in endings else
                  'Incomplete response' if 'Stopped' in endings else '24 failures')
        if reason != row['classification']:
            raise ValueError('Incorrect persistent classification')


def verify_summaries(folder, first, changes):
    """Reconcile all round, library and paired counts with the two publication tables."""
    summary = records(folder / 'six-conditions.csv', 'condition')
    paper = records(folder / 'Table-4-all-conditions.csv', 'Condition')
    hints = records(folder / 'hint-delivery.csv', 'code')
    if summary.keys() != paper.keys() or summary.keys() != {(name,) for name in LABEL.values()}:
        raise ValueError('Expected exactly eight conditions in both summary tables')
    if hints.keys() != {(code,) for code in LABEL if 'H' in code}:
        raise ValueError('Expected four conditions with embedded hints')
    n = sum(BANKS.values())
    for code, name in LABEL.items():
        counts, table = summary[name,], paper[name,]
        wins = sum(first[TOTAL, code])
        gained, lost = changes[code]
        expected = dict(zip(('initial', 'new_at_R1', 'new_at_R2'), first[TOTAL, code]))
        expected.update(eligible=n, by_R2=wins, gains=gained, losses=lost, net=gained-lost)
        if any(int(counts[k]) != v for k, v in expected.items()) or counts['percent'] != f'{100*wins/n:.2f}':
            raise ValueError(f'Inconsistent round or paired counts for {name}')
        for bank, size in BANKS.items():
            if int(table[f'{bank} ({size})']) != sum(first[bank, code]):
                raise ValueError(f'Inconsistent per-library total for {bank} with {name}')
        if (int(table[f'All six ({n})']) != wins or table['All six %'] != f'{100*wins/n:.1f}'
                or int(table['Net vs Original']) != gained-lost):
            raise ValueError(f'Inconsistent paper totals for {name}')

        # An R1 pass requires one repair and an R2 pass requires two.
        # Uncredited trials can stop early on incomplete output or a pass
        # later withheld during review. Only bound their repairs to 0–2.
        _, r1, r2 = first[TOTAL, code]
        minimum = r1 + 2 * r2
        maximum = minimum + 2 * (n - wins)
        repairs = int(counts['repair_calls'])
        if not minimum <= repairs <= maximum or int(counts['calls']) != n + repairs:
            raise ValueError(f'Invalid model call totals for {name}')
        for metric in ('input', 'output', 'seconds'):
            total = float(counts[metric])
            precision = 3 if metric == 'seconds' else 2
            if (not 0 <= float(counts['repair_' + metric]) <= total
                    or counts['mean_' + metric] != f'{total/n:.{precision}f}'):
                raise ValueError(f'Inconsistent {metric} cost for {name}')
        if 'H' in code:
            exposure = hints[code,]
            if not 0 <= int(exposure['next_pass']) <= int(exposure['delivered']) <= int(exposure['repairs']) == repairs:
                raise ValueError(f'Inconsistent hint counts for {name}')
    return tuple(sum(int(r[k]) for r in hints.values()) for k in ('repairs', 'delivered', 'next_pass'))


def read_native(folder=DEFAULT):
    """Pair by library and API, then count each first pass once in its own condition."""
    trials = records(folder / 'six-trials.csv', 'library', 'api')
    if Counter(bank for bank, _ in trials) != BANKS:
        raise ValueError('Missing or unexpected APIs in the six-library comparison')

    counts = Counter()
    pairs = Counter()
    gains, losses = Counter(), Counter()
    persistent = set()
    for key, row in trials.items():
        bank, _ = key
        if set(row) != {'library', 'api', *LABEL} or any(row[c] not in (*ROUNDS, NO_PASS) for c in LABEL):
            raise ValueError('Unknown or missing first-pass outcome')
        passed = {code for code in LABEL if row[code] != NO_PASS}
        if not passed:
            persistent.add(key)
        pairs[bank, 'O' in passed, 'R' in passed] += 1
        for code in LABEL:
            counts[bank, code, row[code]] += 1
            gains[code] += 'O' not in passed and code in passed
            losses[code] += 'O' in passed and code not in passed

    first = {(bank, code): tuple(counts[bank, code, r] for r in ROUNDS)
             for bank in BANKS for code in LABEL}
    for code in LABEL:
        first[TOTAL, code] = tuple(sum(counts[b, code, r] for b in BANKS) for r in ROUNDS)
    compared = {b: tuple(pairs[b, o, r] for o in (True, False) for r in (True, False)) for b in BANKS}
    changes = {c: (gains[c], losses[c]) for c in LABEL}
    verify_persistent(folder, persistent)
    hints = verify_summaries(folder, first, changes)
    return Snapshot(first, compared, changes, len(persistent), hints)


def report(folder=DEFAULT):
    """Report the screened comparison. Independent tasks use separate checks."""
    study = read_native(folder)
    n = sum(BANKS.values())
    cells = len(BANKS)*len(LABEL)
    both, original, generated, neither = map(sum, zip(*study.compared.values()))
    repairs, delivered, next_pass = study.hints
    lines = [f'{cells} reviewed configurations, {n*len(LABEL):,} eligible trials across {n:,} APIs.',
             f'{"Condition":<23} {"Initial":>7} {"New R1":>7} {"New R2":>7} {"By R2":>7} {"Rate":>7} {"Gains":>7} {"Losses":>7}']
    for code, label in LABEL.items():
        rounds = study.first[TOTAL, code]
        gains, losses = study.changes[code]
        wins = sum(rounds)
        lines.append(f'{label:<23} {rounds[0]:7,} {rounds[1]:7,} {rounds[2]:7,} '
                     f'{wins:7,} {wins/n:7.1%} {gains:7,} {losses:7,}')
    lines.extend(['Gains and losses compare the same APIs against Original.',
                  f'Original only {original}, generated only {generated}, both {both:,}, neither {neither}.',
                  f'{study.persistent} APIs had no credited pass across all eight conditions.',
                  f'{delivered}/{repairs:,} eligible repairs in hint conditions received guidance. '
                  f'{next_pass} recorded a pass on that attempt.'])
    return '\n'.join(lines)
