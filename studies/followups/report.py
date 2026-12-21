"""Create the private, offline comparison report from closed, audited records."""
import argparse
from html import escape as esc
import json
from pathlib import Path

from .audit import audit, require
from .paired import read


STYLE = """
:root{--ink:#122d3b;--muted:#47616d;--line:#d5e1e5;--blue:#12578e;--teal:#086657}
body{font:16px/1.5 system-ui,sans-serif;background:#f5f8f9;color:var(--ink);margin:auto;max-width:1050px;padding:24px}
a{color:var(--blue);text-underline-offset:3px}
header{padding:12px 0}
h1,h2{line-height:1.2;letter-spacing:-.025em;text-wrap:balance;margin:12px 0}
h1{font-size:clamp(26px,4vw,42px)}
h2{font-size:24px}
h3{font-size:17px;margin:10px 0}
p{max-width:82ch;margin:10px 0}
small,.eyebrow{color:var(--muted)}
.eyebrow{font-size:12px;font-weight:700;letter-spacing:.12em;text-transform:uppercase}
nav{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
nav a{background:var(--ink);color:#fff;font-weight:600;text-decoration:none;padding:8px 14px;border-radius:6px}
section{background:white;border:1px solid var(--line);margin:18px 0;padding:clamp(14px,3vw,30px);border-radius:12px}
.note{border-left:4px solid var(--teal);padding:6px 14px;background:#f2f9f7}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;margin:14px 0;font-variant-numeric:tabular-nums}
th,td{padding:10px;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}
th{font-size:14px;background:#edf3f6}
th:first-child,td:first-child{text-align:left}
summary{font-weight:600;color:var(--blue);cursor:pointer;padding:8px 0}
details{border-top:1px solid var(--line);margin-top:8px}
details details{margin-left:14px}
code,pre{font:14px/1.5 ui-monospace,monospace;overflow-wrap:anywhere}
pre{white-space:pre-wrap;background:#eef3f6;padding:12px;max-height:26em;overflow:auto}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,265px),1fr));gap:15px}
.grid div{min-width:0}
@media print{body{background:white;padding:0}nav,details,.links{display:none}section{break-inside:avoid;padding:12px;margin:10px 0}}
"""


def compare(s, labels):
    a = s['groups']['all']
    html = ('<div class="scroll"><table><thead><tr><th>Condition</th><th>First call</th>'
            '<th>By limit</th><th>Calls</th><th>Input tokens</th><th>Output tokens</th>'
            '<th>Model (s)</th><th>Checks (s)</th></tr></thead><tbody>')
    for label,key in zip(labels, (s['left'],s['right'])):
        b=a[key]
        html += (f"<tr><td>{esc(label)}</td><td>{b['first']}/{a['cases']}</td>"
                 f"<td><b>{b['passed']}/{a['cases']}</b></td><td>{b['calls']}</td>"
                 f"<td>{b['input_tokens']:,}</td><td>{b['output_tokens']:,}</td>"
                 f"<td>{b['model_seconds']:.1f}</td><td>{b['check_seconds']:.1f}</td></tr>")
    return (html+'</tbody></table></div>'
            f'<p class="note">Both passed <b>{a["both"]}</b> · {labels[0]} alone <b>{a["left_only"]}</b>'
            f' · {labels[1]} alone <b>{a["right_only"]}</b> · Neither passed <b>{a["neither"]}</b></p>')


def item_detail(label, attempt):
    code = esc(attempt['code'])
    status = esc(attempt['status'])
    return f'<div><h3>{esc(label)} · {status}</h3><pre>{code}</pre></div>'


def inspect_runs(folder, stage, data):
    """Link to raw requests locally. Never load a remote script, font or asset."""
    html = '<details><summary>Inspect individual pairs, model outputs and request files</summary>'
    if stage=='sql':
        pairs = {}
        for i,r in enumerate(data,1):
            pairs.setdefault(r['task'],{})[r['document']]=(i,r['initial'])
        cases = {t['id']:t for t in read(Path(__file__).with_name('sql_tasks.json'))['tasks']}
        for task, responses in pairs.items():
            t=cases[task]
            html+=f"<details><summary>{esc(t['api'])} · {esc(t['kind'])}</summary><p>{esc(t['goal'])}</p>"
            html+='<div class="grid">'+''.join(item_detail(k,responses[k][1]) for k in ('Original','Generated'))+'</div>'
            html+='<p>'+ ' · '.join(f'<a href="{folder}/case-{idx:03d}/initial-0/request.json">{esc(k)} prompt</a>'
                                      for k,(idx,_) in responses.items())+'</p>'
            html+='<details><summary>Public and withheld rows after scoring</summary><pre>'
            html+=esc(json.dumps({'public':t['public'],'withheld':t['hidden']},indent=2))+'</pre></details></details>'
    if stage=='hints':
        for i,r in enumerate(data,1):
            html+=f'<details><summary>{i}. {esc(r["bank"])} · {esc(r["api"].split(".")[-1])}</summary>'
            html+='<div class="grid">'+item_detail('Base diagnostic',r['without_hint'])+item_detail('With hint',r['with_hint'])+'</div>'
            html+=f'<p><a href="{folder}/case-{i:03d}/without_hint/request.json">Base request</a> · <a href="{folder}/case-{i:03d}/with_hint/request.json">Request with guidance</a></p></details>'
    if stage=='rdpro':
        for i,r in enumerate(data,1):
            html+=f'<details><summary>{esc(r["task"])}</summary>'+item_detail('Shared initial attempt',r['initial'])
            html+='<div class="grid">'
            for key in ('repair','regenerate'):
                html+='<div>'+''.join(item_detail(key.title()+' '+str(j),v) for j,v in enumerate(r['branches'][key],1))+'</div>'
            html+=f'</div><p><a href="{folder}/case-{i:03d}/regenerate-1/request.json">Original task and documentation</a></p></details>'
    return html+'</details>'


def build(root):
    sections = []
    counts = 0
    specs = [
        ('sql','sql-study','01','Does the README change SQL correctness?',('Original','Generated')),
        ('hints','hint-study','02','Does the same failure benefit from a hint?',('Base diagnostic','Added guidance')),
        ('rdpro','rdpro-study','03','Does feedback beat another try?',('Repair','Regenerate'))]
    for stage,folder,num,title,labels in specs:
        run=root/folder
        audited, rows=audit(run)
        published=read(root/'reports'/f'{stage}.json')
        require(audited['groups']==published['groups'] and published['manifest']==audited['manifest'],
                'Review report and evidence differ')
        counts+=audited['fresh_calls']
        data=read(run/'results.json')
        s=audited['groups']['all']
        if stage=='sql':
            require(published['replayed'] and s['both']==16,'SQL follow-up or offline replay incomplete')
            lead=('SedonaDB · 8 single calls and 8 compositions. The agent received the function names, '
                  'a typed input schema, a worked row and the SQL form. AIDEAL checked the required operations '
                  'and the result on that row and three withheld rows. Each condition used one fresh trial per task.')
            take=('Both documents reached the ceiling. Fifteen pairs returned identical SQL. The generated README '
                  'used 72.9% fewer input tokens. Original included the shared README and a reference page. '
                  'Generated used one API entry. Retrieval and content changed together. No SQL trial needed a repair.')
        elif stage=='hints':
            lead=('15 previously observed deliveries from seven APIs and ten distinct failing snippets. '
                  'Two fresh requests per delivery reused the same program, error and model settings. '
                  'We removed all copies of the appended guidance from one side. Eight pairs retain separate README advice in both prompts. The native score checks execution '
                  'and a target-specific result printed by the agent. It does not verify the answer independently.')
            take=('The sample contains three different hint messages. Multiple deliveries can concern the same '
                  'failure. Results describe the next repair after delivery. They cannot establish how much '
                  'adding hints helps a library overall.')
        else:
            lead=('RDPro · All 13 checked initial failures from 20 Original tasks. We replayed 38 saved programs '
                  'and compared the verified repairs with fresh calls using the exact original request. '
                  'Each policy stops after a pass or two extra calls. Each program must use the target API '
                  'and produce the expected values on three inputs.')
            repeats=sum(r['branches']['regenerate'][0]['code']==r['branches']['regenerate'][1]['code']
                        for r in data if len(r['branches']['regenerate'])==2)
            repeated_initial=sum(a['code']==r['initial']['code'] for r in data for a in r['branches']['regenerate'])
            take=(f'The two new answers were identical on {repeats} tasks. {repeated_initial} of the '
                  f'{s["regenerate"]["calls"]} new programs matched the original failure exactly. '
                  'On inferSchema, feedback prompted the agent to change the package from indexing to geolite. '
                  'Counts exclude the shared initial program. The repairs ran earlier. These results describe '
                  'repeated calls at temperature zero. Sampling diverse candidates could give a different result.')
        sections.append(f'<section id="{stage}"><div class="eyebrow">{num} / {stage}</div><h2>{title}</h2>'
                        f'<p>{lead}</p>'+compare(audited,labels)+f'<p>{take}</p>'
                        f'<p class="links"><a href="reports/{stage}.csv">Paired outcomes CSV</a> · '
                        f'<a href="reports/{stage}.json">Results by group</a></p>'
                        +inspect_runs(folder,stage,data)+'</section>')
    html = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>AIDEAL | Three controlled comparisons</title><style>'+STYLE+'</style><body>'
            '<header><div class="eyebrow">AIDEAL · December 2026 · Gemini 3.1 Flash Lite</div>'
            '<h1>Three controlled comparisons</h1>'
            f'<p>{counts} fresh calls. Compare each pair within its study. SQL accuracy, accepted repairs and task recovery use different checks.</p>'
            '<nav><a href="#sql">SQL results</a><a href="#hints">Hint delivery</a><a href="#rdpro">Repair or regenerate</a></nav>'
            '<small>Model and check times are summed seconds, excluding queueing. Keep this review private. It links to full prompts and withheld answers.</small></header>'
            +''.join(sections)+'</body></html>')
    (root/'RESULTS.html').write_text(html)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    build(parser.parse_args().root)
