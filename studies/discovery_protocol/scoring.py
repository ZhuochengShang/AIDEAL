"""Tabulate paired discovery trials using trusted per-input execution receipts.

The runner owns sandboxing and tracing. This module never imports or executes
audience code, never treats source mentions as calls and never supplies feedback.
"""
from __future__ import annotations

from collections import defaultdict

from .bank import CATALOG, fingerprint


def grade(library, case, checks, enabled):
    """Match every held-out result, then check executed calls against canonical IDs.

    A different correct route can pass the output metric. Keep target use as a
    second, stricter metric. The backend records actual qualified calls, including
    aliases, rather than a program's self-report or a regex over source.
    """
    if len(checks) != len(case['fixtures']):
        raise ValueError('Each private input requires a checker receipt')
    routes = CATALOG[library]['routes']
    allowed = {name: target for target, names in routes.items() for name in names}
    outputs, used, direct, via = True, False, set(), set()
    prefixes = {'rdpro': ('scala:edu.ucr.cs.bdlab.', 'scala:class:edu.ucr.cs.bdlab.'),
                'thumbnailator': ('java:net.coobird.thumbnailator.',),
                'mdanalysis': ('python:MDAnalysis.',), 'mir_eval': ('python:mir_eval.',),
                'tslearn': ('python:tslearn.',), 'sedonadb': ('sql:',)}
    for sample, result in zip(case['fixtures'], checks):
        if (result.get('fixture') != fingerprint(sample)
                or result.get('checker') != 'ok' or result.get('trace') != 'verified'
                or any(type(result.get(k)) is not bool for k in ('ran', 'matched', 'library_used'))
                or (result['matched'] and not result['ran'])):
            raise ValueError('Missing, inconsistent or unresolved checker result')
        used |= result['library_used']
        outputs &= result['ran'] and result['matched']
        calls = result.get('calls')
        if not isinstance(calls, list) or any(not isinstance(c, str) or not c for c in calls):
            raise ValueError('Invalid trace')
        if result['library_used'] != bool(calls):
            raise ValueError('Library use disagrees with the checker trace')
        for call in calls:
            if call in allowed:
                if not enabled:
                    raise ValueError('Alias observed in a baseline execution')
                via.add(call)
            elif call.startswith(prefixes[library]):
                direct.add(call)
            else:
                raise ValueError('Unrecognized library call in trusted trace')
    reached = direct | {allowed[name] for name in via}
    targets = set(case['targets'])
    # A puzzle may use another valid route. A microbenchmark always tests its
    # specific operation. A program bypassing the library cannot pass either.
    exact = targets <= reached
    passed = outputs and used and (case['kind'] == 'puzzle' or exact)
    return {'output': outputs, 'target': exact, 'strict': outputs and used and exact, 'pass': passed,
            'alias_calls': sorted(via), 'target_alias': any(allowed[a] in targets for a in via)}


def compare(index, private, rows, *, bank_digest, trials, documents, contrast=False):
    """Report coverage, round counts and changes with and without aliases.

    Rows are trusted execution exports, one chain per task, trial, document
    and alias arm. Skip missing pairs. Never infer a pass or loss from a partial run.
    """
    by_id = {r['task']: r for r in index}
    if (len(index) != len(by_id) or not trials or len(set(trials)) != len(trials)
            or not documents or len(set(documents)) != len(documents)):
        raise ValueError('Duplicate or missing schedule')
    observed = {}
    for row in rows:
        task, trial, doc, enabled = (row[k] for k in ('task', 'trial', 'document', 'aliases'))
        key = task, trial, doc, enabled
        if (key in observed or trial not in trials or doc not in documents or task not in by_id
                or type(enabled) is not bool or row['bank_sha256'] != bank_digest):
            raise ValueError('Duplicate, unknown or incompatible trial')
        spec = by_id[task]
        case = private[spec['pair']]
        if fingerprint(case) != spec['oracle_sha256']:
            raise ValueError('Changed checker inputs')
        attempts = row['attempts']
        if not attempts or len(attempts) > 3:
            raise ValueError('Expected an initial attempt and up to two repairs')
        grades = []
        for number, a in enumerate(attempts):
            if a['round'] != number or (grades and grades[-1]['pass']):
                raise ValueError('Invalid repair history')
            grades.append(grade(spec['library'], case, a['checks'], enabled))
        if not grades[-1]['pass'] and len(grades) != 3:
            raise ValueError('Partial chains cannot be scored')
        observed[key] = (len(grades)-1 if grades[-1]['pass'] else None,
                         any(g['output'] for g in grades), any(g['target_alias'] for g in grades),
                         grades[-1]['strict'])

    if contrast:
        yield from _discovery_contrast(index, observed, trials, documents)
        return

    groups = defaultdict(list)
    for r in index:
        for d in documents:
            for t in trials:
                groups[r['library'], d, r['mode'], r['difficulty'], r['alias_eligible']].append(
                    [observed.get((r['task'], t, d, flag)) for flag in (False, True)])
    for (library, doc, mode, level, eligible), runs in sorted(groups.items()):
        done = [(a, b) for a, b in runs if a and b]
        gains = sum(a[0] is None and b[0] is not None for a, b in done)
        losses = sum(a[0] is not None and b[0] is None for a, b in done)
        report = dict(library=library, document=doc, mode=mode, difficulty=level,
                      alias_eligible=eligible, scheduled=len(runs), paired=len(done),
                      gained=gains if done else None, lost=losses if done else None,
                      delta_pp=round(100*(gains-losses)/len(done), 2) if len(done)==len(runs) else None)
        for i, arm in enumerate(['off', 'on']):
            report[arm+'_output_by_R2'] = sum(pair[i][1] for pair in done) if done else None
            for n in range(3):
                report[f'{arm}_new_R{n}'] = sum(pair[i][0] == n for pair in done) if done else None
            report[arm+'_solved_by_R2'] = sum(pair[i][0] is not None for pair in done) if done else None
            report[arm+'_strict_by_R2'] = sum(pair[i][3] for pair in done) if done else None
        report['used_target_alias'] = sum(b[2] for a,b in done) if done else None
        yield report


def _discovery_contrast(index, observed, trials, documents):
    """One unit is a puzzle and trial with four outcomes under the same document.

    Count cumulative successes at a common repair limit. Keep groups with
    missing arms visible, but withhold their effects until every unit is complete.
    """
    pairs = defaultdict(dict)
    for spec in index:
        if spec['mode'] in ('guided', 'discovery'):
            pairs[spec['pair']][spec['mode']] = spec
    groups = defaultdict(list)
    for variants in pairs.values():
        if set(variants) != {'guided', 'discovery'}:
            raise ValueError('Both prompt variants are required for the discovery contrast')
        guided, blind = variants['guided'], variants['discovery']
        fields = ('library', 'difficulty', 'alias_eligible', 'oracle_sha256')
        if any(guided[k] != blind[k] for k in fields):
            raise ValueError('Incompatible puzzle variants')
        lib, level = guided['library'], guided['difficulty']
        for doc in documents:
            for trial in trials:
                unit = [observed.get((row['task'], trial, doc, flag))
                        for row in (guided, blind) for flag in (False, True)]
                for bank, difficulty in [(lib, level), (lib, 'all'), ('all', level), ('all', 'all')]:
                    groups[bank, doc, difficulty, guided['alias_eligible']].append(unit)
    for (lib, doc, level, eligible), units in sorted(groups.items()):
        complete = [u for u in units if all(x is not None for x in u)]
        for limit in range(3):
            report = dict(library=lib, document=doc, difficulty=level, alias_eligible=eligible,
                          through_round=limit, scheduled=len(units), complete=len(complete))
            # Compute on raw counts to avoid subtracting rounded percentages.
            ready = len(complete) == len(units)
            solved = [sum(u[i][0] is not None and u[i][0] <= limit for u in complete)
                      for i in range(4)]
            for key, n in zip(('guided_off', 'guided_on', 'discovery_off', 'discovery_on'), solved):
                report[key] = n if ready else None
            g, d = solved[1] - solved[0], solved[3] - solved[2]
            for key, delta in [('guided_gain_pp', g), ('discovery_gain_pp', d),
                               ('extra_gain_in_discovery_pp', d - g)]:
                report[key] = round(100 * delta / len(units), 2) if ready else None
            yield report
