"""Check the public Study 1 results offline. Use --archive for the earlier partial snapshot."""
import argparse
import csv
from pathlib import Path


if __package__:
    from .native_results import DEFAULT, report
else:
    from native_results import DEFAULT, report

# Only the December 21 snapshot lacks per-API outcomes and needs aggregate checks.
ARCHIVE = Path(__file__).resolve().parents[1] / 'evidence/native-2026-12-21'
NAMES = {'O': 'Original', 'R': 'Generated', 'A': 'Aliases', 'H': 'Hints',
         'RA': 'Generated + aliases', 'RH': 'Generated + hints',
         'AH': 'Aliases + hints', 'RAH': 'Generated + aliases + hints'}
# Scheduled and eligible API counts for this release. Only complete banks are pooled.
BANKS = {'SedonaDB': (217, 217), 'MDAnalysis': (1514, 1482), 'mir_eval': (178, 178),
         'Thumbnailator': (221, 221),
         'RDPro Scala': (261, 261), 'tslearn': (354, 352)}
PARTIAL = {'tslearn': ('O', 'R', 'A', 'RA'),
           'RDPro Scala': set(NAMES) - {'RAH'}}
COMPLETE = BANKS.keys() - PARTIAL.keys()
TOTAL = 'Four complete banks'


def load(path, *fields):
    """Require a unique row for each observation, regardless of CSV order."""
    data = {}
    with path.open(encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            key = tuple(r[field] for field in fields)
            if key in data:
                raise ValueError(f'Duplicate {key} in {path.name}')
            data[key] = r
    return data


def overlap(folder, screened):
    """Use joint outcomes, since eight independent totals cannot give the union."""
    patterns = load(folder/'overlap.csv', 'bank', *NAMES)
    counts = {bank: dict.fromkeys(NAMES, 0) for bank in COMPLETE}
    sizes = dict.fromkeys(COMPLETE, 0)
    union = gained = lost = 0
    for (bank, *flags), row in patterns.items():
        size = int(row['apis'])
        if size < 1 or bank not in COMPLETE or not set(flags) <= {'0','1'}:
            raise ValueError('Invalid overlap row')
        sizes[bank] += size
        for code, flag in zip(NAMES, flags):
            counts[bank][code] += int(flag)*size
        if '1' in flags:
            union += size
        gained += size * (row['O']=='0' and row['RAH']=='1')
        lost += size * (row['O']=='1' and row['RAH']=='0')
    for bank in COMPLETE:
        if sizes[bank] != BANKS[bank][1] or any(
                counts[bank][c] != int(screened[bank, c]['Screened passes by R2']) for c in NAMES):
            raise ValueError(f'Unmatched overlap table for {bank}')
    return union, gained, lost


def hint_counts(folder, cells, recorded):
    """A condition can offer hints even when no repair actually receives one."""
    hints = load(folder/'hints.csv', 'bank', 'code')
    if hints.keys() != {(b,c) for b,c in cells if 'H' in c}:
        raise ValueError('Missing or unexpected hint run')
    for (b, c), r in hints.items():
        requests = int(recorded[b, NAMES[c]]['calls']) - BANKS[b][0]
        if not 0 <= int(r['next_pass']) <= int(r['delivered']) <= int(r['repairs']) == requests:
            raise ValueError(f'Inconsistent hint counts for {b}, {c}')
    return [sum(int(r[k]) for r in hints.values()) for k in ('repairs','delivered','next_pass')]


def coverage_report(folder, screened):
    """Compare documents on the same eligible APIs before and after reviewing checks."""
    rows = load(folder / 'coverage.csv', 'bank', 'match')
    if rows.keys() != {(b, m) for b in BANKS for m in ('yes', 'no')}:
        raise ValueError('Missing or unexpected coverage group')
    columns = ('apis', 'both', 'original_only', 'generated_only', 'neither',
               'withheld_original', 'withheld_generated')
    for bank, (_, eligible) in BANKS.items():
        parts = [rows[bank, m] for m in ('yes', 'no')]
        for row in parts:
            n, both, o, g, neither, wo, wg = (int(row[k]) for k in columns)
            if (min(n, both, o, g, neither, wo, wg) < 0 or both + o + g + neither != n
                    or wo > g + neither or wg > o + neither):
                raise ValueError(f'Invalid coverage partition for {bank}')
        if sum(int(row['apis']) for row in parts) != eligible:
            raise ValueError(f'Inconsistent coverage size for {bank}')
        for code, name in [('O', 'original'), ('R', 'generated')]:
            kept = sum(int(r['both']) + int(r[name + '_only']) for r in parts)
            raw = kept + sum(int(r['withheld_' + name]) for r in parts)
            rec = screened[bank, code]
            removed = int(rec['Recorded passes by R2']) - raw
            if kept != int(rec['Screened passes by R2']) or not 0 <= removed <= BANKS[bank][0] - eligible:
                raise ValueError(f'Inconsistent coverage outcomes for {bank}')

    n, both, o, g, neither, wo, wg = (sum(int(r[k]) for r in rows.values()) for k in columns)
    return (f'Same {n:,} eligible APIs, Original vs generated README. '
            f'Before reviewing checks {both+o+wo:,} vs {both+g+wg:,}, '
            f'after review {both+o:,} vs {both+g:,}.\n'
            f'Original only {o}, generated only {g}, both {both:,}, neither {neither}.\n')


def recovery_report(folder, recorded):
    """Check the first-error groups against both documentation runs before screening."""
    groups = load(folder/'failures_by_initial_error.csv', 'Group')
    total = groups.pop(('All initial failures',), None)
    if len(groups) != 16 or not total:
        raise ValueError('Missing failure groups or total')
    fields = ('R0 failures', 'New R1', 'New R2', 'No pass R2', 'New R3',
              'Four failed attempts', 'Incomplete')
    for row in groups.values():
        n, one, two, left, three, failed, incomplete = (int(row[k]) for k in fields)
        if min(one, two, three, failed, incomplete) < 0 or n != one+two+left or left != three+failed+incomplete:
            raise ValueError(f'Inconsistent failure counts for {row["Group"]}')
    if any(sum(int(r[k]) for r in groups.values()) != int(total[k]) for k in fields):
        raise ValueError('Inconsistent failure subtotals')
    docs = [recorded[b, NAMES[c]] for b in BANKS for c in ('O', 'R')]
    counts = [sum(int(r[k]) for r in docs) for k in ('selected', 'new_r0', 'new_r1', 'new_r2')]
    n, initial, first, second = counts
    if (n-initial, first, second) != tuple(int(total[k]) for k in fields[:3]):
        raise ValueError('Initial failure groups do not match the recorded rounds')
    return (f'Before screening, both documents pooled: {initial:,}/{n:,} initial passes, '
            f'{first:,} new at R1 and {second:,} new at R2. '
            f'The separate R3 follow-up adds {total["New R3"]}.\n')


def archive_report(folder=ARCHIVE):
    recorded = load(folder/'rounds.csv', 'group', 'condition')
    pairs = load(folder/'pairs.csv', 'group', 'baseline', 'condition')
    screened = load(folder/'screened.csv', 'API set or subtotal', 'ID')
    cells = {(bank, c) for bank in BANKS for c in PARTIAL.get(bank, NAMES)}
    # Every condition has an Original comparison and each treatment also has a Generated one.
    expected_pairs = {(b, NAMES[base], NAMES[c]) for b, c in cells for base in ('O', 'R')
                      if c not in ('O', base)}
    if (recorded.keys() != {(b, NAMES[c]) for b, c in cells} or pairs.keys() != expected_pairs
            or screened.keys() != cells | {(TOTAL, c) for c in NAMES}):
        raise ValueError('Missing or unexpected condition, pair or subtotal')

    for (b, base, name), r in pairs.items():
        n = BANKS[b][0]
        before = int(recorded[b, base]['accepted'])
        after = int(recorded[b, name]['accepted'])
        gain, loss = int(r['gained']), int(r['lost'])
        if not (int(r['matched']) == int(r['scheduled']) == n and 0 <= gain <= n - before
                and 0 <= loss <= before and gain - loss == after - before
                and float(r['final_change_pp']) == round(100 * (after - before) / n, 3)):
            raise ValueError(f'Inconsistent pair for {b}, {base} vs {name}')

    for b, c in cells:
        n, eligible = BANKS[b]
        raw, row = recorded[b, NAMES[c]], screened[b, c]
        wins, kept = int(raw['accepted']), int(row['Screened passes by R2'])
        original = int(screened[b, 'O']['Screened passes by R2'])
        first = [int(raw[f'new_r{i}']) for i in range(3)]
        retained = [int(row[k]) for k in ('R0', 'R1 first pass', 'R2 first pass')]
        if not (int(raw['selected']) == int(raw['completed']) == int(row['Recorded APIs']) == n
                and int(raw['unresolved']) == 0 and int(row['Screened APIs']) == eligible
                and wins == int(row['Recorded passes by R2']) == sum(first) <= n
                and float(raw['final_percent']) == round(100 * wins / n, 3)
                and row['Condition'] == ('Generated README' if c == 'R' else NAMES[c])
                and all(0 <= a <= r for a, r in zip(retained, first))
                and kept == sum(retained) <= eligible
                and kept - original == int(row['Difference vs screened Original'])):
            raise ValueError(f'Inconsistent trial counts for {b}, {c}')

    # Subtotals are redundant cross-checks. Never add them to scheduled trials.
    for c in NAMES:
        if screened[TOTAL, c]['Condition'] != screened['SedonaDB', c]['Condition']:
            raise ValueError(f'Inconsistent subtotal label for {c}')
        for field, value in screened[TOTAL, c].items():
            if field not in ('API set or subtotal', 'ID', 'Condition'):
                if int(value) != sum(int(screened[b, c][field]) for b in COMPLETE):
                    raise ValueError(f'Inconsistent subtotal for {c}, {field}')
    n = sum(BANKS[b][1] for b in COMPLETE)
    trials = sum(BANKS[b][0] for b, _ in cells)
    original, combined = (int(screened[TOTAL, c]['Screened passes by R2']) for c in ('O', 'RAH'))
    threshold = (9 * n + 9) // 10  # Smallest integer reaching 90%.
    union, gained, lost = overlap(folder, screened)
    requests, delivered, passed = hint_counts(folder, cells, recorded)
    return (f'{len(cells)} reviewed configurations, {trials:,} trials, {len(pairs)} matched comparisons.\n'
            f'{recovery_report(folder, recorded)}'
            f'{coverage_report(folder, screened)}'
            f'Four libraries with all eight configurations, screened acceptance by repair 2\n'
            f'Original {original:,}/{n:,} ({original/n:.1%})   Combined {combined:,}/{n:,} '
            f'({combined/n:.1%})   Change {(combined-original)*100/n:+.2f} percentage points\n'
            f'Compared with Original, {gained} gained and {lost} lost.\n'
            f'90% requires {threshold:,} passes, {threshold-combined:,} more than Combined.\n'
            f'At least one configuration passed on {union:,}/{n:,} APIs. '
            f'The gap to 90% from this hindsight union is {threshold-union} APIs.\n'
            f'All completed hint runs before screening: {delivered}/{requests:,} repairs '
            f'received a hint and {passed} of these passed immediately.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder', nargs='?', type=Path, help='Directory of the exported CSVs')
    parser.add_argument('--archive', action='store_true', help='Check only the partial December 21 snapshot')
    args = parser.parse_args()
    try:
        if args.archive:
            print(archive_report(args.folder or ARCHIVE))
        else:
            print(report(args.folder or DEFAULT))
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(str(error))
