"""Generate the standalone AIDEAL dashboard from public counts, never from trial logs.

From the repository root, run
    python3 scripts/public_dashboard.py --evidence evidence --output public-dashboard.html
The default output is public-dashboard.html to protect private dashboards.
Only the fixed field names and validated counts below reach the HTML.
"""
import argparse
import csv
import hashlib
from pathlib import Path

if __package__:
    from .native_results import BANKS, LABEL, RELEASE, TOTAL, read_native, records
else:
    from native_results import BANKS, LABEL, RELEASE, TOTAL, read_native, records

MODES = ('discovery', 'guided')
AUDIT = 'audit-2026-12-27'
REVIEW = 'review-2026-12-27'
VIEWS = {'Recorded': 'As recorded', 'Replayed': 'Worker corrected', 'Screened': 'First screen'}
SIZES = {**BANKS, TOTAL: sum(BANKS.values())}


def check(ok, message):
    if not ok:
        raise ValueError(message)


def read_pilot(folder):
    """Cross-check the corrected puzzle summary against each matched outcome."""
    rows = records(folder/'outcomes.csv', 'puzzle', 'prompt', 'aliases')
    summary = records(folder/'summary.csv', 'version', 'prompt', 'aliases')
    ids = {p for p, _, _ in rows}
    check(len(ids) == 31 and rows.keys() == {(p, m, a) for p in ids for m in MODES for a in '01'},
          'The pilot needs four trials for each of 31 puzzles')
    for p in ids:
        check(len({(rows[p, m, a]['library'], rows[p, m, a]['level']) for m in MODES for a in '01'}) == 1,
              'Puzzle attributes changed between conditions')
    scores = {}
    for mode in MODES:
        for a in '01':
            s = summary['corrected', mode, str(a == '1')]
            results = [rows[p, mode, a]['accepted'] for p in ids]
            counts = [results.count(r) for r in ('R0', 'R1', 'R2', 'Failed')]
            check(sum(counts) == int(s['tasks']) == len(ids) and sum(counts[:3]) == int(s['solved'])
                  and counts == [int(s[k]) for k in ('initial', 'first_repair_only',
                                                     'second_repair_only', 'still_failed')],
                  'Mismatch between corrected pilot and outcomes')
            scores[mode, a] = {p for p in ids if rows[p, mode, a]['accepted'] != 'Failed'}
    return scores


def read_replication(file):
    """The Scala replication uses fresh trials. Never pool it with native passes."""
    tasks = records(file, 'Task')
    versions = ('Original', 'Generated', 'Revised')
    check(len(tasks) == 20 and sum(r['Type'] == 'Guided puzzles' for r in tasks.values()) == 10
          and sum(r['Type'] == 'Microbenchmarks' for r in tasks.values()) == 10,
          'Incomplete Scala replication')
    check(all(r[c] in ('Initial', 'Repair 1', 'Repair 2', 'Failed')
              for r in tasks.values() for c in versions), 'Unknown task outcome')
    pixel = tasks['micro_rastermetadata_gettileidatpixel',]
    check(tuple(pixel[c] for c in versions) == ('Initial', 'Failed', 'Initial')
          and pixel['Targets a revised API'] == 'Yes', 'Verify the Scala worked example')
    return tuple(sum(r[c] != 'Failed' for r in tasks.values()) for c in versions)


def table(caption, headers, rows):
    def tr(values):
        name, *values = values
        return f'<tr><th scope="row">{name}</th>' + ''.join(f'<td>{v}</td>' for v in values) + '</tr>'
    heads = ''.join(f'<th scope="col">{h}</th>' for h in headers)
    return (f'<div class="scroll" role="region" aria-label="{caption}" tabindex="0">'
            f'<table><caption>{caption}</caption><thead><tr>{heads}</tr></thead>'
            f'<tbody>{"".join(map(tr, rows))}</tbody></table></div>')


def measures(count, total, style):
    return (f'<span class="meter {style}"><b>{count/total:.1%}</b><small>{count:,} / {total:,}</small>'
            f'<i aria-hidden="true" style="--fraction:{100*count/total:.2f}%"></i></span>')


def comparison(n, passed, r):
    def pair(b):
        return [sum(passed[b, c][:r+1]) for c in 'OR']
    def row(b, o, g, size):
        return [b, measures(o, size, 'original'), measures(g, size, 'generated'),
                f'{100*(g-o)/size:+.2f}' if g != o else '0.00']
    original, generated = map(sum, zip(*(pair(b) for b in BANKS)))
    total = sum(n[b] for b in BANKS)
    rows = [row(b, *pair(b), n[b]) for b in BANKS]
    rows.append(row('All APIs', original, generated, total))
    return table(('Initial acceptance', 'Through repair 1', 'Through repair 2')[r],
                 ['Library', 'Original', 'Generated', 'Change<br>(pp)'], rows)


def condition_detail(b, n, passed):
    """Highlight ties as well as outright leaders on the same screened API set."""
    rows = []
    best = max(sum(passed[b, c]) for c in LABEL)
    for c, title in LABEL.items():
        x, y, z = passed[b, c]
        count = x + y + z
        rate = f'{count/n[b]:.1%}'
        if count == best:
            rate = f'<strong class="best">{rate}</strong>'
        rows.append([title, f'{x:,}', f'{y:,}', f'{z:,}', f'{count:,}', rate])
    progress = '8 of 8 scored' if b != TOTAL else 'Matched comparison'
    content = table(b, ['Resources', 'Initial', 'New at 1', 'New at 2', 'Total', 'Accepted'], rows)
    expanded = ' open' if b == TOTAL else ''
    return (f'<details{expanded}><summary>{b} <small>{n[b]:,} APIs</small>'
            f'<span>{progress}</span></summary>{content}</details>')


def counts(path, keys, fields, expected):
    """Allow only the named groups and nonnegative integers into this public page."""
    rows = records(path, *keys)
    check(rows.keys() == expected, f'Unexpected groups in {path.name}')
    for key, row in rows.items():
        check(set(row) == {*keys, *fields} and all(row[k].isdecimal() for k in fields),
              f'Invalid count or column in {path.name}')
        rows[key] = {k: int(row[k]) for k in fields}
    return rows


def pooled(rows, fields):
    """Add counts across libraries. Each API has equal weight, regardless of bank."""
    return {k: sum(row[k] for row in rows) for k in fields}


def read_comparisons(folder, history):
    """Validate three views of the same trials, then pair each resource with Original."""
    fields = 'apis initial new_R1 new_R2 accepted gains losses held'.split()
    data = counts(folder/'conditions.csv', ('view', 'library', 'condition'), fields,
                  {(v, b, c) for v in VIEWS for b in BANKS for c in LABEL})
    for v in VIEWS:
        for c in LABEL:
            data[v, TOTAL, c] = pooled([data[v, b, c] for b in BANKS], fields)
    for (v, b, c), row in data.items():
        initial, first, second = (row[k] for k in ('initial', 'new_R1', 'new_R2'))
        final, gained, lost = row['accepted'], row['gains'], row['losses']
        base = data[v, b, 'O']['accepted']
        check(row['apis'] == SIZES[b] and initial + first + second == final <= row['apis']
              and final - base == gained - lost and gained <= row['apis'] - base and lost <= base
              and (c != 'O' or gained == lost == 0), 'Inconsistent condition totals')
        if v == 'Recorded':
            check(history.first[b, c] == (initial, first, second), 'Recorded round counts changed')
        if v == 'Screened':
            check(data['Replayed', b, c]['accepted'] == final + row['held'], 'Inconsistent review holds')
        else:
            check(row['held'] == 0, 'Holds apply only to the screened view')
    return data


def read_revision(folder):
    """Study 2 compares fresh initial attempts. Edits and repeats are disjoint."""
    fields = 'apis D1 D2 gains losses'.split()
    groups = ('Edited', 'Unchanged')
    data = counts(folder/'revision.csv', ('view', 'library', 'group'), fields,
                  {(v, b, g) for v in VIEWS for b in BANKS for g in groups})
    for v in VIEWS:
        for g in groups:
            data[v, TOTAL, g] = pooled([data[v, b, g] for b in BANKS], fields)
        for b, n in SIZES.items():
            rows = [data[v, b, g] for g in groups]
            check(sum(r['apis'] for r in rows) == n and rows[0] == data['Recorded', b, 'Edited'],
                  'Inconsistent revision cohort or edited results')
            for r in rows:
                check(r['D1'] <= r['apis'] and r['losses'] <= r['D1'] and r['D1'] + r['gains'] <= r['apis']
                      and r['D2'] - r['D1'] == r['gains'] - r['losses'], 'Inconsistent revision outcomes')
            data[v, b, 'All'] = pooled(rows, fields)
    return data


def read_usage(folder):
    """Count each retained request once. Hint delivery requires matching log and prompt text."""
    calls = counts(folder/'requests.csv', ('condition',), ('calls', 'input', 'output'),
                   {(c,) for c in LABEL})
    fields = 'no_credit failed_24 hint_repairs delivered distinct_trials next_pass'.split()
    rows = counts(folder/'outcomes.csv', ('library',), fields, {(b,) for b in BANKS})
    for (b,), r in rows.items():
        check(r['failed_24'] <= r['no_credit'] <= BANKS[b]
              and r['next_pass'] <= r['distinct_trials'] <= r['delivered'] <= r['hint_repairs'],
              'Invalid persistence or exposure counts')
    totals = pooled(list(rows.values()), fields)
    check(all(SIZES[TOTAL] <= r['calls'] <= 3*SIZES[TOTAL] for r in calls.values())
          and totals['hint_repairs'] == sum(calls[c,]['calls'] - SIZES[TOTAL] for c in LABEL if 'H' in c),
          'Incorrect repair count in hint conditions')
    return calls, totals


def verify_snapshot(data, revision, calls):
    """The narrative and confidence interval apply only to this dated release."""
    for v, expected in [('Recorded', (13608, 1124, 1163)),
                        ('Replayed', (13613, 1126, 1165)),
                        ('Screened', (13535, 1117, 1156))]:
        scores = revision[v, TOTAL, 'All']
        check((sum(data[v, TOTAL, c]['accepted'] for c in LABEL), scores['D1'], scores['D2']) == expected,
              'Scoring totals differ from the audit')
    edits = revision['Screened', TOTAL, 'Edited']
    check((edits['apis'], edits['gains'], edits['losses']) == (85, 50, 7), 'Revision cohort changed')
    combined = data['Screened', TOTAL, 'RAH']
    check((combined['gains'], combined['losses']) == (278, 262), 'Recompute the paired interval')
    for k, expected in [('calls', 43494), ('input', 186202233), ('output', 12147779)]:
        check(sum(r[k] for r in calls.values()) == expected, 'Retained request totals changed')


def final_screen(folder, prior, revision, outcomes):
    """Rebuild the last screen from paired API records without editing prior results."""
    file = folder / 'paired-apis.csv'
    expected = dict(line.split()[::-1] for line in (folder / 'SHA256SUMS').read_text().splitlines())
    check(hashlib.sha256(file.read_bytes()).hexdigest() == expected[file.name], 'Paired records changed')
    with file.open(newline='', encoding='utf-8') as stream:
        rows = list(csv.DictReader(stream))
    check(len(rows) == SIZES[TOTAL], 'Incomplete API pairs')
    passed = {}
    for bank, n in SIZES.items():
        subset = [r for r in rows if bank == TOTAL or r['library'] == bank]
        check(len(subset) == n, 'Wrong number of eligible APIs')
        for c in LABEL:
            values = [r[c] for r in subset]
            counts = tuple(values.count(k) for k in ('R0', 'R1', 'R2'))
            check(sum(counts) + values.count('-') == n, 'Unknown round')
            earlier = prior['Screened', bank, c]
            check(sum(counts) + sum(bool(r['withheld_' + c]) for r in subset) == earlier['accepted'],
                  'Second review does not reconcile with first screen')
            passed[bank, c] = counts
        for doc, field in [('generated', 'D1'), ('revised', 'D2')]:
            check(sum(int(r['S2_' + doc]) for r in subset) == revision['Screened', bank, 'All'][field],
                  'Study 2 totals do not reconcile')
    # Withholding a pass never creates another attempt. The count of complete
    # 24-failure histories stays fixed even if another API now has no credit.
    outcomes['no_credit'] = sum(all(r[c] == '-' for c in LABEL) for r in rows)
    check(sum(sum(passed[TOTAL, c]) for c in LABEL) == 13474 and outcomes['no_credit'] == 577,
          'Final screen differs from the release')
    return passed, rows


def audit_table(data, revision, final):
    """Compare scoring choices without pooling the two experiments."""
    rows = []
    for v, label in VIEWS.items():
        trials = sum(data[v, TOTAL, c]['accepted'] for c in LABEL)
        docs = revision[v, TOTAL, 'All']
        rows.append([label, f'{trials:,}', f"{docs['D1']:,}", f"{docs['D2']:,}"])
    rows.append(['Final screen', f'{final:,}', *rows[-1][2:]])
    return table('Counts under four scoring choices',
                 ['View', 'Study 1 · All trials', 'Study 2 · Generated', 'Study 2 · Revised'], rows)


def revision_table(revision, by_bank=False):
    rows = []
    groups = [(b, 'All') for b in BANKS] if by_bank else [(TOTAL, g) for g in ('Edited', 'Unchanged', 'All')]
    for b, group in groups:
        r = revision['Screened', b, group]
        rows.append([b if by_bank else group, f"{r['apis']:,}", f"{r['D1']:,}", f"{r['D2']:,}",
                     f"{r['gains']} / {r['losses']}", f"{r['D2'] - r['D1']:+d}"])
    label = 'Library' if by_bank else 'Entries'
    return table('Fresh README trials by ' + label.lower(),
                 [label, 'APIs', 'Generated', 'Revised', 'Gains / losses', 'Net'], rows)


def render(evidence):
    # Historic trial files anchor the recorded view. New summaries never rewrite them.
    history = read_native(evidence / RELEASE)
    data = read_comparisons(evidence / AUDIT, history)
    revision = read_revision(evidence / AUDIT)
    calls, outcomes = read_usage(evidence / AUDIT)
    verify_snapshot(data, revision, calls)
    passed, rows = final_screen(evidence / REVIEW, data, revision, outcomes)
    pairs = []
    for b, n in SIZES.items():
        both = sum(r['O'] != '-' and r['R'] != '-' for r in rows if b == TOTAL or r['library'] == b)
        lost = sum(passed[b, 'O']) - both
        gained = sum(passed[b, 'R']) - both
        pairs.append([b, both, lost, gained, n - both - lost - gained])
    trial_passes = sum(sum(passed[TOTAL, c]) for c in LABEL)
    paired = table('Same API after two repairs', ['Library', 'Both', 'Original only', 'Generated only', 'Neither'], pairs)
    usage = table('Retained program generations in Study 1', ['Resources', 'Calls', 'Input tokens', 'Output tokens'],
                  [[name, *(f"{calls[c,][k]:,}" for k in ('calls', 'input', 'output'))] for c, name in LABEL.items()])
    pilot = read_pilot(evidence/'discovery-31')
    scala = read_replication(evidence/'rdpro-scala'/'tasks.csv')
    trials = []
    for m, name in zip(MODES, ('Discovery', 'Guided')):
        off, on = pilot[m,'0'], pilot[m,'1']
        trials.append([name, measures(len(off), 31, 'original'), measures(len(on), 31, 'generated'),
                       f'+{len(on-off)} / −{len(off-on)}'])
    discovery = table('Corrected pilot by repair 2', ['Prompt', 'No aliases', 'Aliases', 'Gains / losses'], trials)
    rounds = ''.join(f'<div class="r{i}">{comparison(SIZES, passed, i)}</div>' for i in range(3))
    detail = ''.join(condition_detail(b, SIZES, passed) for b in (TOTAL, *BANKS))
    return PAGE.format(scala=scala, style=STYLE, rounds=rounds, detail=detail, usage=usage,
                       audit=audit_table(data, revision, trial_passes), revision=revision_table(revision),
                       libraries=revision_table(revision, by_bank=True), outcomes=outcomes,
                       paired=paired, discovery=discovery, count=SIZES[TOTAL], pair=pairs[-1],
                       reviewed=len(BANKS)*len(LABEL))


STYLE = """
*{box-sizing:border-box}
:root{--ink:#142c46;--slate:#455f76;--line:#d2dee8;--sea:#007064;--blue:#295ab0;--tint:#e7f4f2}
body{margin:0;background:#f2f6f8;color:var(--ink);font:16px/1.5 system-ui,sans-serif}
main,header>div,footer{max-width:1024px;margin:auto;padding:0 24px}
header{background:var(--ink);color:white;padding:22px 0 0}
.brand{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.logo{font-size:19px;letter-spacing:.1em;font-weight:800}
.logo:before{display:inline-block;content:'';width:13px;height:13px;border-left:6px solid #76dec7;border-top:6px solid #76dec7;margin-right:10px}
.brand time{font:500 13px/1.3 system-ui,sans-serif;color:#d1dee9}
h1,h2,p{margin:0}
h1{font-size:clamp(25px,4vw,36px);margin:17px 0 4px;line-height:1.2;letter-spacing:-.025em}
header p{color:#d3e3ef}
nav{display:flex;gap:24px;flex-wrap:wrap;margin-top:18px}
nav a{color:#98ecd8;text-decoration:none;display:block;padding:5px 0 9px;border-bottom:3px solid transparent;font-weight:600}
nav a:hover,nav a:focus{border-color:#98ecd8}
a{color:var(--blue);text-underline-offset:3px}
section{background:white;margin:20px 0;box-shadow:0 2px 6px #193c5809;border:1px solid var(--line);border-radius:14px;padding:24px;scroll-margin-top:12px}
h2{font-size:22px;line-height:1.25;letter-spacing:-.02em;margin-bottom:5px}
h2 span{font-size:14px;color:var(--sea);vertical-align:middle;margin-right:12px}
p,footer{color:var(--slate);font-size:15px}
p+p{margin-top:10px}
strong{color:var(--ink)}
.best{color:var(--sea);background:var(--tint);padding:3px 6px;border-radius:4px}
fieldset{margin:16px 0 0;min-width:0;padding:0;border:none}
legend,caption,input{position:absolute;clip-path:inset(50%);width:1px;height:1px;overflow:hidden}
:focus-visible,input:focus-visible+label{outline:3px solid #ca7000;outline-offset:2px}
label{display:inline-block;cursor:pointer;color:var(--slate);font-size:14px;padding:7px 12px;border-radius:7px;border:1px solid var(--line);font-weight:600}
input:checked+label{color:white;background:var(--ink);border-color:var(--ink)}
label:hover,summary:hover{background:#edf5fb}
.r0,.r1,.r2{display:none}
#r0:checked~.r0,#r1:checked~.r1,#r2:checked~.r2{display:block}
.scroll{overflow:auto;max-width:100%;margin:12px auto}
table{width:100%;font-variant-numeric:tabular-nums;border-collapse:collapse;font-size:14px;line-height:1.3;text-align:right}
th,td{padding:10px 12px;vertical-align:middle;border-bottom:1px solid #dde6ed}
thead th{font-size:13px;background:#eff4f8;color:var(--slate)}
th:first-child{text-align:left}
tbody th{font-weight:600}
tbody tr:hover{background:#f5f9fc}
fieldset table,#pilot > .scroll table{table-layout:fixed}
fieldset td:last-child,#pilot > .scroll td:last-child{font-weight:600}
fieldset th:nth-child(2),#pilot > .scroll th:nth-child(2){color:var(--blue)}
fieldset th:nth-child(3),#pilot > .scroll th:nth-child(3){color:var(--sea)}
fieldset th:nth-child(4),#pilot > .scroll th:nth-child(4){width:17%}
fieldset th:first-child,#pilot > .scroll th:first-child{width:22%}
.meter{display:block;color:var(--blue)}
.generated{color:var(--sea)}
.meter b{font-size:15px}
small{font-weight:450;font-size:12px;color:var(--slate)}
.meter small,summary small{margin-left:10px}
.meter i{display:block;height:5px;margin:5px 0 0;border-radius:3px;background:linear-gradient(to right,currentColor var(--fraction),#e4ebf0 var(--fraction))}
fieldset tbody tr:last-child,#pairs tbody tr:last-child,#revision > .scroll tbody tr:last-child,#audit tbody tr:last-child{background:var(--tint);font-weight:700}
details{margin:0;border-bottom:1px solid var(--line)}
summary{cursor:pointer;padding:13px 8px;font-weight:600;color:var(--ink);font-size:15px}
summary::marker{color:var(--sea)}
summary span{float:right;font-size:13px;font-weight:500;color:var(--slate)}
details[open]>summary{background:var(--tint)}
details>p{padding:10px 8px 14px}
.example{display:flex;gap:20px;align-items:center;margin:15px 0}
.tiles{display:grid;flex:none;grid-template-columns:repeat(2,1fr);gap:3px}
.tiles span{padding:9px;background:#e7eef6;color:var(--ink);border-radius:4px;text-align:center;font-size:14px}
.tiles .chosen{color:white;background:var(--sea);font-weight:700}
code{overflow-wrap:anywhere}
details[open] summary{color:var(--sea)}
details:last-child{border:0}
aside{padding:12px 15px;background:#eff8f7;border-left:3px solid var(--sea);font-size:14px;margin:13px 0;color:#224e51}
.fine{font-size:13px}
footer{padding-bottom:28px;font-size:13px}
footer a{margin-right:16px;display:inline-block}
@media(max-width:660px){
 main,header>div,footer{padding-inline:12px}
 section{padding:17px 12px;margin:12px 0}
 h2{font-size:19px}
 nav{gap:13px;font-size:14px}
 th,td{padding:9px 4px;font-size:12px}
 thead th,small{font-size:11px}
 label{padding:7px;font-size:12px}
 .meter b{font-size:13px}
 .meter small{display:block;margin:1px 0}
 p,summary{font-size:14px}
 #pairs table,#resources table,#revision table,#audit table{min-width:455px}
 summary span{float:none;display:block;margin:3px 0 0 16px;font-size:12px}
 .example{gap:12px;flex-wrap:wrap}
 .tiles span{padding:6px;font-size:12px}
 #pilot > .scroll th:last-child{width:22%}
}
@media(max-width:400px){
 fieldset th:first-child,#pilot > .scroll th:first-child{width:25%;overflow-wrap:anywhere}
 th,td,thead th{padding-inline:2px;font-size:10.5px}
 label{font-size:11px;padding-inline:5px}
 .meter b{font-size:12px}
}
@media print{
 body,header{background:white;color:#142c46}
 header p,.brand time{color:#455f76}
 section,table,details{break-inside:avoid}
 nav{display:none}
 label{display:none}
 input:checked+label{display:block;color:black;background:none}
}
"""

PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AIDEAL | Library readiness dashboard</title><style>{style}</style></head>
<body><header><div>
<div class="brand"><span class="logo">AIDEAL</span><time datetime="2026-12-27">Research snapshot · 27 December 2026</time></div>
<h1>How well can an agent use a library?</h1>
<p>Gemini 3.1 Flash-Lite · Six libraries · {count:,} eligible APIs</p>
<nav aria-label="Study sections"><a href="#docs">Documentation</a><a href="#resources">Eight conditions</a>
<a href="#revision">README revision</a><a href="#pilot">Fixed tasks</a><a href="#audit">Scoring audit</a></nav>
</div></header>
<main>
<section id="docs"><h2><span>01</span>Which documentation helps?</h2>
<p>In Study 1, the agent writes a program and its own checks for each named API. It can repair a failure twice.
The charts show <strong>passes after the final screening</strong>. A weak check can still pass.
<a href="#audit">Compare scoring choices</a>.</p>
<fieldset><legend>Compare cumulative acceptance by round</legend>
<input id="r0" type="radio" name="round"><label for="r0">Initial attempt</label>
<input id="r1" type="radio" name="round"><label for="r1">By repair 1</label>
<input id="r2" type="radio" name="round" checked><label for="r2">By repair 2</label>
{rounds}</fieldset>
<p class="fine">Each round includes earlier passes. Change is Generated minus Original in percentage points.
Bars span 0–100%. RDPro uses Scala. SedonaDB uses SQL over a Rust engine.</p>
<aside><strong>By repair 2</strong> · {pair[1]:,} APIs pass with both documents. Another {pair[2]:,} pass only with
Original and {pair[3]:,} only with the generated README. Neither version passes on {pair[4]:,} APIs.</aside>
<details id="pairs"><summary>Which libraries account for the difference?</summary>{paired}
<p>The generated README started 18 passes ahead. Original recovered 572 failures in two repairs and Generated recovered 558.
Original had more initial failures to repair. Among the 1,257 APIs where both failed and entered repair, Original recovered 379 and Generated 377.</p>
<p>For example, a generated imputer example in tslearn showed an unsupported argument.
The agent removed it and later restored it. The Original program passed a check for missing values
without verifying the exact replacement. This case shows why passing a self-written check can be misleading.</p></details>
</section>
<section id="resources"><h2><span>02</span>How do the eight conditions compare?</h2>
<p><strong>{reviewed} library and condition combinations.</strong> README means generated documentation.
Combined includes the generated README, aliases and hints. The remaining conditions keep Original unless they name the README.</p>
<p class="fine">Each column marked “New” counts first passes at that repair. Highlighting marks the highest rate, including ties.</p>
{detail}
<aside><strong>{outcomes[no_credit]:,} APIs</strong> received no credit in any condition.
Of these, {outcomes[failed_24]:,} failed all 24 attempts. The rest had at least one withheld or incomplete result.</aside>
<p>Combined gained 280 APIs and lost 261 compared with Original. The difference of 0.70 percentage points has a
95% paired bootstrap interval from −0.92 to +2.36. The evidence is compatible with a small decline or gain.</p>
<details><summary>How often did an embedded hint reach the agent?</summary>
<p>Execution returned the full guidance in {outcomes[delivered]:,} of {outcomes[hint_repairs]:,} repair requests
across {outcomes[distinct_trials]} trials. The next program passed {outcomes[next_pass]} times. Six of those APIs also
passed by repair 2 without hints. A compiler error can prevent the library from reaching the relevant exception.</p>
<p>In an RDPro example the hint described a nine-element vector. As the program changed, the required length grew
from 49 to 225 and then to 961. The fixed example no longer described the current inputs.</p></details>
<details><summary>How much did the model read and write?</summary>{usage}
<p>Across four conditions per document, generated documentation used 40.6% fewer input tokens and 8.2% more output tokens.
The corrected histories retain 43,494 requests including reused programs counted once.
The records include 43,597 program generations counting 103 superseded repairs. Replaying a program does not incur a new generation. Development and other studies are separate.</p></details>
</section>
<section id="revision"><h2><span>03</span>Did revising examples help?</h2>
<p>In Study 2, separate development trials identified examples to revise. AIDEAL froze the revised README after
85 edits passed development checks. The agent then wrote <strong>two fresh programs per API</strong>, one with
each document, with no repairs. Both programs supplied their own checks.</p>
{revision}
<p class="fine">Generated is D1. Revised is D2. Gains count passes only with D2. Losses count passes only with D1.
Net is gains minus losses. Each row compares the same APIs.</p>
<aside>On edited entries, 50 gains and seven losses added 43 passes.
Unchanged entries lost four on balance. Across the full set, the gain was 39 passes, or 1.44 percentage points.</aside>
<details><summary>See the initial attempts by library</summary>{libraries}
<p>Only 85 of 2,711 entries changed. These examples were selected after development failures.
Thumbnailator had no accepted edits. Its comparison measures repeatability alone.</p></details>
<p><strong>On 62 new tasks targeting edits, passes rose from 26 to 44.</strong> Each first program had to call the named API and return the required result on three inputs. Twenty tasks gained a pass and two lost one. These tasks cover selected edits. On five other tasks, checking the training input removed the apparent benefit of revision for Flash-Lite. <a href="../evidence/transfer-2026-12-27/README.md">Review the separate checks</a>.</p>
<p class="fine">Both documents solved the same 66 of 78 tasks with independent checks. None retrieved an edited entry. They cannot establish whether the edits helped on fixed tasks.</p>
</section>
<section id="pilot"><h2><span>04</span>Can aliases help the agent find an API?</h2>
<p>Study 3 uses 38 fixed tasks. Original and Generated each solved 27 by the second repair. Study 4 separately tests 31 puzzles. Discovery prompts leave the choice
of API open. Guided prompts suggest APIs. Aliases offer another name for a library operation.</p>
{discovery}
<p class="fine">Results include both repairs. Gains count puzzles solved only with aliases. Losses count puzzles solved
only without them. The puzzles cover 12 distinct alias targets.</p>
<details id="scala"><summary>RDPro Scala · A fixed task with three README versions</summary>
<p>A photo is stored in tiles. Given a pixel position, identify its tile and the first and last storage slots for that tile.</p>
<div class="example"><div class="tiles" aria-hidden="true"><span>Tile 0</span><span>Tile 1</span>
<span>Tile 2</span><span class="chosen">Tile 3</span></div>
<p>Suppose <code>getTileIDAtPixel</code> returns tile 3. With eight slots per tile, tile 3 uses
slots <strong>24 through 31</strong>. These numbers illustrate the task.</p></div>
<p>With Original, the program passed immediately. With generated documentation, all three attempts failed.
With the revision, a fresh program passed immediately.</p>
<p>This earlier replication includes 10 direct API tasks and 10 guided puzzles. The checker accepted
<strong>{scala[0]} of 20</strong> with Original, <strong>{scala[1]} of 20</strong> with generated documentation
and <strong>{scala[2]} of 20</strong> with a revision. It used different trials and repair limits from Study 2.</p></details>
</section>
<section id="audit"><h2><span>05</span>What changed after the audit?</h2>
<p>Study 1 totals span 21,688 API and condition trials. Each Study 2 column spans 2,711 fresh initial attempts.
All four rows keep the same denominators.</p>
{audit}
<p><strong>Worker corrected.</strong> In Study 1, 85 MDAnalysis trials needed missing dependencies.
Rerunning the affected programs and continuing repairs when feedback changed yielded 25 gains and 20 losses.
In Study 2, replaying 17 API pairs added two passes for each document.</p>
<p><strong>First screen.</strong> Review withheld 78 disputed Study 1 passes and nine per document in Study 2.
These programs had insufficient or inconclusive evidence of success. No hypothetical repairs receive credit.
The review did not certify every accepted program.</p>
<p><strong>Final screen.</strong> Study 1 lost another 61 passes. Sixteen involved contradictory decisions
on identical programs and 45 lacked sufficient evidence. Study 2 totals stayed fixed.</p>
</section>
</main>
<footer><strong>About this release</strong> · This fixed snapshot makes no model calls.
One trial per condition cannot establish how much outcomes would vary across repeated runs.</footer>
</body></html>
"""


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--evidence', type=Path, default=Path('evidence'))
    cli.add_argument('--output', type=Path, default=Path('public-dashboard.html'))
    args = cli.parse_args()
    # A local study may already have a private dashboard at this path.
    if args.output.resolve().name.casefold() in {'dashboard.html', 'dashboard-archive.html'}:
        cli.error('DASHBOARD.html belongs to the private study. Choose public-dashboard.html.')
    if args.output.resolve().suffix.lower() not in {'.htm', '.html'}:
        cli.error('Choose an HTML output file to keep the evidence files intact.')
    try:
        page = render(args.evidence)
    except (OSError, ValueError, KeyError, TypeError) as error:
        cli.error(str(error))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding='utf-8')
