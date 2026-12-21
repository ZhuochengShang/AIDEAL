"""A responsive, self-contained review page. All numbers are also available in CSV."""
from html import escape as esc

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f5f7fa;color:#17293d;font:16px/1.48 system-ui,sans-serif}
main{max-width:1120px;padding:32px 24px 56px;margin:auto}header{border-top:5px solid #165a68;padding-top:22px}
.kicker{font-size:12px;font-weight:750;color:#166253;letter-spacing:1.6px}h1{font-size:clamp(28px,4vw,42px);line-height:1.15;letter-spacing:-.035em;margin:9px 0}
p{max-width:82ch;margin:10px 0;color:#475a70}h2{margin:0;font-size:23px}a{color:#075b73;text-underline-offset:3px}
nav,.legend,.downloads{display:flex;flex-wrap:wrap;gap:8px 18px;align-items:center;margin:18px 0}
nav a{border:1px solid #cad8e2;background:white;text-decoration:none;padding:6px 13px;border-radius:6px;font-weight:600}
section{background:#fff;border:1px solid #d9e2ea;border-radius:12px;margin:18px 0;padding:22px;scroll-margin:10px}
.legend,summary,.downloads{font-size:14px}i{display:inline-block;width:11px;height:11px;border-radius:2px;margin-right:6px}
.r0{background:#1a4a70}.r1{background:#087c72}.r2{background:#e89930}.other{background:#8053a1}
.bar{display:flex;background:#e8eef3;height:14px;overflow:hidden;border-radius:3px}.bar span{height:100%}
table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}th,td{text-align:right;border-bottom:1px solid #e7edf3;padding:10px 7px}
th{color:#415771;font-size:13px;font-weight:600}th:first-child,td:first-child{text-align:left;padding-left:0}
td:first-child{font-weight:600;min-width:140px}td:nth-last-child(2){white-space:nowrap}.plot{width:29%}
footer,small{font-size:13px;color:#53677e}summary{cursor:pointer;color:#155c71;font-weight:600;padding:14px 0 2px}
.good{color:#056557}.loss{color:#993f29}strong{font-weight:740}details{margin-top:7px}details[open] summary{margin-bottom:10px}
.scroll{overflow-x:auto}.selected{background:#eef8f4}section:target{border-color:#408f91}header .summary{font-size:17px}
@media(max-width:720px){main{padding:20px 12px}section{padding:14px}.primary thead{display:none}
.primary tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:10px 0;border-top:1px solid #d9e2ea;gap:5px}
.primary td{display:block;text-align:left;padding:2px 4px;border:0;width:auto;white-space:normal}
.primary td:before{content:attr(data-label);display:block;font-size:12px;color:#58687c}
.primary td:first-child,.primary .plot{grid-column:1/-1}.primary .score{grid-column:span 2}.scroll table:not(.primary){min-width:590px}}
@media print{body{background:white}main{padding:0}section{break-inside:avoid}nav,.downloads{display:none}.bar,i{print-color-adjust:exact}}
"""


def visual(row, rounds):
    parts = []
    for i in range(rounds):
        name = 'r'+str(i) if i<3 else 'other'
        width = 100*row['new_r'+str(i if 'new_r0' in row else 3)]/row['selected']
        parts.append(f'<span class="{name}" style="width:{width:.7f}%"></span>')
    return '<div aria-hidden="true" class="bar">'+''.join(parts)+'</div>'


def table(headings, lines, style=''):
    head = ''.join('<th scope="col">'+esc(k)+'</th>' for k in headings)
    return f'<div class="scroll"><table class="{style}"><thead><tr>{head}</tr></thead><tbody>'+''.join(lines)+'</tbody></table></div>'


def render(data):
    groups = list(dict.fromkeys(r['group'] for r in data['rows']))
    rounds = sum(k.startswith('new_r') for k in data['rows'][0])
    labels = ['Repair 3'] if data['mode']=='third' else ['Initial']+[f'Repair {i}' for i in range(1,rounds)]
    legend = ''.join(f'<span><i class="{("r"+str(i)) if i<3 else "other"}"></i>{name}</span>'
                     for i,name in enumerate(labels))
    native = data['mode']=='native'
    title = esc(data['title'])
    pages = [f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>AIDEAL · {title}</title>',
             f'<style>{STYLE}</style><main><header><div class="kicker">AIDEAL &nbsp; / &nbsp; EXPERIMENTS</div><h1>{title}</h1>',
             f'<p class="summary">{esc(data["scope"])}</p><p>{esc(data["note"])}</p></header>']
    pages.append('<nav aria-label="Results by group">'+''.join(f'<a href="#group-{i}">{esc(g)}</a>' for i,g in enumerate(groups))+'</nav>')
    pages.append('<p>Each color counts programs that first passed at that step. Each full bar represents the trials in that row. The best complete rate in each group is shaded.</p>')
    pages.append('<div class="legend">'+legend+'<span><i style="background:#e8eef3"></i>No pass recorded</span></div>')
    pages.append('<div class="downloads">Download '+ ' · '.join(f'<a href="{name}.csv">{name.capitalize()} CSV</a>'
                  for name in ['rounds','pairs','failures'] if name=='rounds' or data['comparisons' if name=='pairs' else name])
                  +'</div>')
    for i,group in enumerate(groups):
        records=[r for r in data['rows'] if r['group']==group]
        n=records[0]['selected']
        best=max((r['final_percent'] for r in records if not r['unresolved']),default=None)
        description = 'Eligible failures vary by document' if data['mode']=='third' else f'{n:,} scheduled per configuration'
        pages.append(f'<section id="group-{i}"><h2>{esc(group)}</h2><p>{description}'+
                     (f' · {len(records)} of 8 configurations complete' if native else '')+'</p>')
        lines=[]
        resources=[]
        for r in records:
            score=f'{r["accepted"]:,} / {r["selected"]:,}'
            score+=f' &nbsp; <strong>{r["final_percent"]:.1f}%</strong>' if not r['unresolved'] else f' · {r["unresolved"]:,} unresolved'
            style=' class="selected"' if r['final_percent']==best and not r['unresolved'] else ''
            parts=''.join(f'<td data-label="{label}">{r["new_r"+str(j if data["mode"]!="third" else 3)]:,}</td>' for j,label in enumerate(labels))
            arm=esc(r['condition'])
            lines.append(f'<tr{style}><td>{arm}</td>{parts}<td class="plot">{visual(r,rounds)}</td><td class="score" data-label="Accepted">{score}</td></tr>')
            values=[f'{r[k]:,}' if not r['missing_usage_calls'] else 'Unreported' for k in ['input_tokens','output_tokens']]
            resources.append(f'<tr><td>{arm}</td><td>{r["calls"]:,}</td><td>{values[0]}</td><td>{values[1]}</td><td>{r["recorded_seconds"]:,.1f}</td></tr>')
        pages.append(table(['Configuration',*labels,'Share of trials','Accepted'],lines,'primary'))
        pairs=[]
        for p in data['comparisons']:
            if p['group']!=group:
                continue
            diff=p['final_change_pp']
            delta='Pending' if diff is None else f'{diff:+.2f} pp'
            cls='' if not diff else 'good' if diff>0 else 'loss'
            pairs.append(f'<tr><td>{esc(p["baseline"])} → {esc(p["condition"])}</td><td>{p["matched"]:,}</td><td>{p["gained"]:,}</td><td>{p["lost"]:,}</td><td class="{cls}">{delta}</td></tr>')
        if pairs:
            pages.append('<details><summary>Gains and losses on the same tasks</summary>'+
                         table(['Comparison','Pairs','Gained','Lost','Net change'],pairs)+
                         '<small>Net change is 100 × (gained − lost) / scheduled pairs, in percentage points. Differences alone cannot identify a cause.</small></details>')
        pages.append('<details><summary>Time and token use</summary>'+
                     table(['Configuration','Calls','Input tokens','Output tokens','Seconds'],resources)+'</details></section>')
    pages.append('<footer>Generated from saved outcomes. No network connection is required.</footer></main></html>')
    return ''.join(pages)
