"""Generate the standalone AIDEAL dashboard from public counts, never from trial logs.

From the repository root, run
    python3 scripts/public_dashboard.py --evidence evidence --output public-dashboard.html
The default output is public-dashboard.html to protect private dashboards.
Only the fixed field names and validated counts below reach the HTML.
"""
import argparse
import csv
from pathlib import Path

BANKS = ('RDPro Scala', 'SedonaDB', 'MDAnalysis', 'tslearn', 'mir_eval', 'Thumbnailator')
FULL = ('SedonaDB', 'MDAnalysis', 'mir_eval', 'Thumbnailator')
TOTAL = 'Four complete banks'
LABEL = {'O': 'Original', 'R': 'Generated README', 'A': 'Aliases', 'H': 'Hints',
         'RA': 'Generated + aliases', 'RH': 'Generated + hints', 'AH': 'Aliases + hints',
         'RAH': 'Generated + aliases + hints'}
ABSENT = {'tslearn': 'Prepared', 'RDPro Scala': 'In progress'}
FIELDS = ('both', 'original_only', 'generated_only', 'neither')
MODES = ('discovery', 'guided')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def records(file, *keys):
    rows = {}
    with file.open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            key = tuple(row[k] for k in keys)
            check(key not in rows, f'Duplicate key in {file.name}')
            rows[key] = row
    return rows


def native_records(file, *keys):
    """Keep the six study interfaces when reading either version of the export."""
    rows = records(file, *keys)
    # Ignore only this retired interface. Other unknown names must fail the checks.
    return {key: row for key, row in rows.items() if key[0] != 'RDPro Java'}


def read_native(folder):
    """Validate the December snapshot. Missing treatments never become zeros."""
    rows = native_records(folder/'screened.csv', 'API set or subtotal', 'ID')
    wanted = {(b, c) for b in (*BANKS, TOTAL) for c in LABEL
              if b in (*FULL, TOTAL) or 'H' not in c or b == 'RDPro Scala' and c != 'RAH'}
    check(rows.keys() == wanted, 'Unexpected set of completed conditions. Check the release date.')
    n, passed = {}, {}
    for (b, c), row in rows.items():
        size = int(row['Screened APIs'])
        first = tuple(int(row[k]) for k in ('R0', 'R1 first pass', 'R2 first pass'))
        check(row['Condition'] == LABEL[c] and size == n.setdefault(b, size) and size > 0
              and min(first) >= 0 and sum(first) == int(row['Screened passes by R2']) <= size,
              f'Inconsistent screened counts for {b}, {c}')
        passed[b, c] = first
    check(n[TOTAL] == sum(n[b] for b in FULL), 'Incorrect four library subtotal')
    for c in LABEL:
        check(passed[TOTAL, c] == tuple(sum(passed[b, c][r] for b in FULL) for r in range(3)),
              'Incorrect four library passes')
    paired = native_records(folder/'coverage.csv', 'bank', 'match')
    check(paired.keys() == {(b, m) for b in BANKS for m in ('yes', 'no')}, 'Incomplete API pair table')
    wins = {}
    for b in BANKS:
        for match in ('yes', 'no'):
            p = paired[b, match]
            check(min(int(p[k]) for k in FIELDS) >= 0 and
                  sum(int(p[k]) for k in FIELDS) == int(p['apis']), 'Incorrect coverage counts')
        wins[b] = tuple(int(paired[b, 'yes'][k]) + int(paired[b, 'no'][k]) for k in FIELDS)
        both, o, g, neither = wins[b]
        check(sum(wins[b]) == n[b] and both + o == sum(passed[b, 'O'])
              and both + g == sum(passed[b, 'R']), f'Incorrect pair totals for {b}')
    return n, passed, wins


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
    rows = []
    for c, title in LABEL.items():
        label = {'O':'Original only', 'A':'Original + aliases', 'H':'Original + hints',
                 'AH':'Original + aliases + hints'}.get(c, title)
        if (b, c) in passed:
            x, y, z = passed[b, c]
            rows.append([label, x, y, z, f'{x+y+z:,}', f'{(x+y+z)/n[b]:.1%}'])
        else:
            rows.append([label, '—', '—', '—', '—', ABSENT[b]])
    title = 'Four libraries with all results' if b == TOTAL else b
    reviewed = sum((b, c) in passed for c in LABEL)
    progress = f'{reviewed} of {len(LABEL)} scored' if b != TOTAL else 'Matched comparison'
    content = table(title, ['Resources', 'Initial', 'New at 1', 'New at 2', 'Total', 'Accepted'], rows)
    return (f'<details><summary>{title} <small>{n[b]:,} APIs</small>'
            f'<span>{progress}</span></summary>{content}</details>')


def render(evidence):
    n, passed, wins = read_native(evidence/'native-2026-12-21')
    pilot = read_pilot(evidence/'discovery-31')
    scala = read_replication(evidence/'rdpro-scala'/'tasks.csv')
    all_wins = tuple(map(sum, zip(*wins.values())))
    paired = table('Same API after two repairs', ['Library', 'Both', 'Original only', 'Generated only', 'Neither'],
                   [[b, *wins[b]] for b in BANKS] + [['All APIs', *all_wins]])
    trials = []
    for m, name in zip(MODES, ('Discovery', 'Guided')):
        off, on = pilot[m,'0'], pilot[m,'1']
        trials.append([name, measures(len(off), 31, 'original'), measures(len(on), 31, 'generated'),
                       f'+{len(on-off)} / −{len(off-on)}'])
    discovery = table('Corrected pilot by repair 2', ['Prompt', 'No aliases', 'Aliases', 'Gains / losses'], trials)
    rounds = ''.join(f'<div class="r{i}">{comparison(n, passed, i)}</div>' for i in range(3))
    detail = ''.join(condition_detail(b, n, passed) for b in (*BANKS, TOTAL))
    count = sum(n[b] for b in BANKS)
    reviewed = sum((b, c) in passed for b in BANKS for c in LABEL)
    return PAGE.format(scala=scala, style=STYLE, rounds=rounds, detail=detail,
                       paired=paired, discovery=discovery, count=count, reviewed=reviewed,
                       planned=len(BANKS)*len(LABEL), both=all_wins[0], o=all_wins[1],
                       g=all_wins[2], none=all_wins[3])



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
fieldset table,#pilot table{table-layout:fixed}
fieldset td:last-child,#pilot td:last-child{font-weight:600}
fieldset th:nth-child(2),#pilot th:nth-child(2){color:var(--blue)}
fieldset th:nth-child(3),#pilot th:nth-child(3){color:var(--sea)}
fieldset th:nth-child(4),#pilot th:nth-child(4){width:17%}
fieldset th:first-child,#pilot th:first-child{width:22%}
.meter{display:block;color:var(--blue)}
.generated{color:var(--sea)}
.meter b{font-size:15px}
small{font-weight:450;font-size:12px;color:var(--slate)}
.meter small,summary small{margin-left:10px}
.meter i{display:block;height:5px;margin:5px 0 0;border-radius:3px;background:linear-gradient(to right,currentColor var(--fraction),#e4ebf0 var(--fraction))}
fieldset tbody tr:last-child,#pairs tbody tr:last-child{background:var(--tint);font-weight:700}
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
 #pairs table,#resources table{min-width:455px}
 summary span{float:none;display:block;margin:3px 0 0 16px;font-size:12px}
 .example{gap:12px;flex-wrap:wrap}
 .tiles span{padding:6px;font-size:12px}
 #pilot th:last-child{width:22%}
}
@media(max-width:400px){
 fieldset th:first-child,#pilot th:first-child{width:25%;overflow-wrap:anywhere}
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
<div class="brand"><span class="logo">AIDEAL</span><time datetime="2026-12-21">Research snapshot · 21 December 2026</time></div>
<h1>Library readiness for coding agents</h1>
<p>Six libraries · {count:,} screened APIs · 31 discovery puzzles</p>
<nav aria-label="Study sections"><a href="#docs">Documentation</a><a href="#resources">Configurations</a><a href="#scala">Scala example</a><a href="#pilot">Discovery</a></nav>
</div></header>
<main>
<section id="docs"><h2><span>01</span>Which documentation helps?</h2>
<p>For each API, an agent writes a program and its own checks. After a failure, the agent can revise the
program twice using execution feedback. Each round includes earlier passes. Change shows the generated
README rate minus the original rate, in percentage points.</p>
<fieldset><legend>Compare cumulative acceptance by round</legend>
<input id="r0" type="radio" name="round"><label for="r0">Initial attempt</label>
<input id="r1" type="radio" name="round"><label for="r1">By repair 1</label>
<input id="r2" type="radio" name="round" checked><label for="r2">By repair 2</label>
{rounds}</fieldset>
<p class="fine">Each bar spans 0–100%. This revision uses the Scala interface for RDPro.
Earlier exports also included a separate Java interface.</p>
<aside><strong>By repair 2</strong> · {both:,} APIs pass with both documents. Another {o:,} pass only with the
original documentation and {g:,} only with the generated README. Neither version passes on {none:,} APIs.</aside>
<details id="pairs"><summary>See where the two documents lead to different outcomes</summary>{paired}
<p class="fine">Each API appears in exactly one outcome column. Screening excludes ineligible targets and withholds
credit from programs that report a skipped or unverifiable check.</p></details>
</section>
<section id="resources"><h2><span>02</span>What changes across the eight configurations?</h2>
<p><strong>{reviewed} of {planned} configurations scored.</strong> Open a library to compare the original documentation
and the generated README, each with four choices for aliases and error hints. The repair columns count new passes only.</p>
<aside><strong>In progress</strong> · RDPro Scala with the generated README, aliases and hints.<br>
<strong>Prepared</strong> · All four tslearn setups with hints passed offline checks. Evaluation has yet to begin.
Dashes indicate missing scores.</aside>
{detail}
<p class="fine">The shared comparison includes SedonaDB, MDAnalysis, mir_eval and Thumbnailator.
A configured hint can reach an agent only if the program triggers the corresponding exception.</p>
<details><summary>tslearn · Why is the hint still a separate development result?</summary>
<p>Training series had 40 observations and queries had 32. The automatic correction appended eight zeros.
All four checks passed on both versions. A separate distance check confirmed the computation on the padded data.
Extending each series with its last observed value instead changed the closest neighbor for three of four queries.
Both choices satisfy the shape requirement. Only the task can establish whether zeros are appropriate.</p></details>
</section>
<section id="scala"><h2><span>03</span>RDPro in Scala · Which tile contains this pixel?</h2>
<p>Imagine a photo stored in smaller rectangles called tiles. The task gives the agent a pixel position
and asks for the tile number and the first and last storage slots for that tile.</p>
<div class="example"><div class="tiles" aria-hidden="true"><span>Tile 0</span><span>Tile 1</span>
<span>Tile 2</span><span class="chosen">Tile 3</span></div>
<p><strong>Example</strong> · Suppose <code>getTileIDAtPixel</code> returns tile 3.
If each tile gets eight slots, the first three tiles occupy slots 0 through 23.
Tile 3 uses slots <strong>24 through 31</strong>. This illustration uses sample numbers.</p></div>
<aside><strong>Recorded task result</strong> · With the original documentation, the program passed immediately.
With the generated README, all three attempts failed. With the revised README, a fresh program passed immediately.</aside>
<p>AIDEAL used separate development failures to revise the README. In a replication with 10 direct API tasks
and 10 guided puzzles, the independent checker accepted <strong>{scala[0]} of 20</strong> with the original documentation,
<strong>{scala[1]} of 20</strong> with the generated README and <strong>{scala[2]} of 20</strong> with the revision.</p>
<p class="fine">Each version started with a fresh program. A single trial per version cannot establish which edit caused the difference.</p></section>
<section id="pilot"><h2><span>04</span>Do aliases help the agent find an API?</h2>
<p>An alias gives a library operation an alternative name. This pilot uses 31 puzzles with applicable aliases. Discovery prompts leave the choice of API open.
Guided prompts suggest APIs. The checker verifies expected outputs and evidence of library use.</p>
{discovery}
<p class="fine">Results include both repairs. Gains count puzzles solved only with aliases. Losses count puzzles solved
only without them. These 31 puzzles cover 12 distinct alias targets, so several puzzles exercise the same operation.</p>
</section>
</main>
<footer><strong>About this release</strong> · The dashboard uses a fixed public snapshot. It makes no model calls.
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
    page = render(args.evidence)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(page, encoding='utf-8')
