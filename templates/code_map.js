'use strict';
const data = JSON.parse(document.getElementById('map-data').textContent);
const records = new Map(data.functions.map(f => [f.id, f]));
for (const [alias, target] of Object.entries(data.aliases || {})) {
  records.set(alias, records.get(target));
}
const stages = new Map((data.pipeline.stages || []).map(s => [s.id, s]));
const paths = data.review_paths || [];
let activePath = paths[0]?.id;
let selectedFunction = null;
const el = id => document.getElementById(id);
const make = (tag, text, cls) => {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (cls) node.className = cls;
  return node;
};
const values = value => value == null ? [] : Array.isArray(value) ? value : [value];
const human = value => String(value).replaceAll('_', ' ');
const needsReview = status => /pending|unfinished|partial|wip|planned|not_implemented|review|example_only|guidance_only|preparation|helper|validation|unvalidated/i.test(status);

function badge(status) {
  return make('span', human(status), 'badge' + (needsReview(status) ? ' pending' : ''));
}
function functionLink(id, compact = false) {
  const link = make('a', compact ? (records.get(id)?.name || id) : id);
  link.href = '#' + encodeURIComponent(id);
  return link;
}
function links(container, ids) {
  if (!ids.length) container.append(make('span', 'None resolved', 'path'));
  for (const id of ids) container.append(functionLink(id));
}
function show(view) {
  el('review').classList.toggle('hidden', view !== 'review');
  el('review-link').classList.toggle('active', view === 'review');
  el('guide').classList.toggle('hidden', view !== 'guide');
  el('functions').classList.toggle('hidden', view !== 'functions');
  el('guide-link').classList.toggle('active', view === 'guide');
  el('reference-link').classList.toggle('active', view === 'functions');
}
function stagePanel(id) {
  const stage = stages.get(id);
  const panel = make('details', undefined, 'stage-details');
  panel.dataset.stage = id;
  panel.append(make('summary', stage.title), badge(stage.status));
  for (const [key, label] of [['entry_points', 'Related functions'], ['prompts', 'Prompts'],
    ['harness', 'Harness / checker'], ['role', 'Model role'], ['outputs', 'Outputs'],
    ['limitations', 'Limits / work remaining']]) {
    const items = values(stage[key]);
    if (!items.length) continue;
    panel.append(make('div', label, 'label'));
    if (key === 'entry_points') {
      const group = make('div', undefined, 'links');
      for (const item of items) {
        group.append(records.has(item) ? functionLink(item) : make('span', item, 'path'));
      }
      panel.append(group);
    } else {
      for (const item of items) panel.append(make('p', String(item)));
    }
  }
  const downstream = (data.pipeline.relationships || []).filter(r => r.from === id);
  if (downstream.length) {
    panel.append(make('div', 'Related stages', 'label'));
    const group = make('div', undefined, 'links');
    for (const relation of downstream) {
      const link = make('a', stages.get(relation.to).title + ' · ' + human(relation.kind));
      link.href = '#stage-' + relation.to;
      group.append(link);
    }
    panel.append(group);
  }
  return panel;
}
function entryCard(entry) {
  const card = make('li', undefined, 'card entry');
  card.id = 'entry-' + entry.id;
  const heading = make('div', undefined, 'entry-main');
  const description = make('div');
  description.append(make('h3', entry.title), make('p', entry.summary));
  heading.append(description);
  if (entry.function) {
    const link = functionLink(entry.function, true);
    link.className = 'function-link';
    link.title = entry.function;
    heading.append(link);
  }
  card.append(heading);
  if (entry.status !== 'implemented') card.append(badge(entry.status));
  const io = make('div', undefined, 'io');
  for (const [label, text] of [['Input', entry.inputs], ['Output', entry.outputs]]) {
    const box = make('div');
    box.append(make('span', label, 'label'), make('p', text));
    io.append(box);
  }
  card.append(io);
  if (entry.function) {
    const helpers = make('details');
    helpers.append(make('summary', 'Helpers underneath · ' + entry.helper_ids.length + ' direct calls'));
    helpers.append(make('p', 'Resolved Python calls. Open a helper to follow its own dependencies.', 'path'));
    const list = make('ul', undefined, 'helper-list');
    for (const id of entry.helper_ids) {
      const row = make('li');
      const f = records.get(id);
      row.append(functionLink(id, true), make('small', f.summary || f.module));
      list.append(row);
    }
    helpers.append(list);
    card.append(helpers);
  }
  const evidence = make('details');
  evidence.append(make('summary', 'Prompts, harness and implementation status'));
  for (const id of entry.stage_ids) evidence.append(stagePanel(id));
  card.append(evidence);
  return card;
}
function renderPath(id) {
  const path = paths.find(p => p.id === id) || paths[0];
  if (!path) return;
  activePath = path.id;
  for (const link of el('paths').children) {
    if (link.dataset.path === path.id) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  }
  el('guide-link').href = '#path-' + path.id;
  el('path-intro').replaceChildren(badge(path.status), make('h2', path.subtitle),
    make('p', path.summary, 'intro'), make('p', path.note, 'notice'));
  el('entries').replaceChildren(...path.entries.map(entryCard));
  el('other-tools').replaceChildren();
  if (path.extra_stage_ids.length) {
    const extra = make('details', undefined, 'card');
    extra.append(make('summary', 'Other development tools and examples'));
    for (const stage of path.extra_stage_ids) extra.append(stagePanel(stage));
    el('other-tools').append(extra);
  }
}
function filter() {
  const query = el('query').value.trim().toLowerCase();
  const module = el('module').value;
  const matches = data.functions.filter(f => (!el('pending').checked || !isDone(f)) && (!module || f.module === module) &&
    (!query || [f.id, ...(f.aliases || []), f.summary, ...f.prompts].join(' ').toLowerCase().includes(query)));
  el('count').textContent = matches.length + ' of ' + data.functions.length + ' definitions in the full reference';
  el('results').replaceChildren();
  for (const f of matches) {
    const button = make('button', f.name);
    button.dataset.id = f.id;
    button.classList.toggle('selected', f.id === selectedFunction);
    button.append(make('small', f.module + ' · line ' + f.line));
    button.onclick = () => { location.hash = encodeURIComponent(f.id); };
    el('results').append(button);
  }
  if (!matches.length) el('results').append(make('p', 'No matching definitions.', 'intro'));
}
// Keep review state local. A source edit invalidates progress for that module.
const registry = data.review || {};
const sessions = registry.sessions || [];
const commands = registry.commands || {};
const modules = new Map(data.modules.map(m => [m.name, m]));
const reviewed = new Set();
const markKey = f => 'aideal-review:' + f.id + ':' + modules.get(f.module).sha256;
let storageOK = true;
function isDone(f) {
  try { return reviewed.has(f.id) || window.localStorage?.getItem(markKey(f)) === '1'; }
  catch { return reviewed.has(f.id); }
}
function checkButton(f) {
  const button = make('button', isDone(f) ? '✓ Reviewed' : 'Mark reviewed', 'mark');
  button.setAttribute('aria-pressed', String(isDone(f)));
  button.onclick = () => {
    const yes = !isDone(f);
    if (yes) reviewed.add(f.id); else reviewed.delete(f.id);
    try {
      if (yes) window.localStorage.setItem(markKey(f), '1');
      else window.localStorage.removeItem(markKey(f));
    } catch { storageOK = false; }
    if (el('pending').checked) filter();
    routeHash();
  };
  return button;
}
function sourceLink(path, line, label) {
  const link = make('a', label || path + ':' + line, 'path');
  const file = (data.source_root + '/' + path).split('/').map(encodeURIComponent).join('/');
  link.href = 'vscode://file' + file + ':' + line;
  link.title = 'Open ' + path + ':' + line + ' in VS Code';
  return link;
}
function cliHelp(key) {
  const group = commands[key].group;
  if (group === 'native') return 'python -m aideal.cli ' + key + ' --help';
  if (group !== 'utilities') return 'python scripts/aideal ' + key + ' --help';
  return key === 'run_study.py' ? 'python scripts/run_study.py --help'
    : 'python -m scripts.' + key.slice(0,-3) + ' --help';
}
function reviewKey(key) { return commands[key]?.entry || key; }
function chooser(menu, value, label) {
  const option = make('option',label);
  option.value = value;
  menu.append(option);
}
function setupReview() {
  if (!sessions.length) { el('review-link').className='hidden'; return; }
  sessions.forEach((s,i) => chooser(el('session'),i+1,(i+1)+' · '+s.title));
  chooser(el('command'),'','Choose one of '+Object.keys(commands).length+' commands');
  for (const [name,label] of Object.entries({controller:'Controller',native:'Native engine',
    utilities:'Study utilities',historical:'Historical commands'})) {
    const group = make('optgroup');
    group.label = label;
    for (const key of Object.keys(commands).sort()) {
      if (commands[key].group===name) chooser(group,key,key);
    }
    el('command').append(group);
  }
  el('session').onchange = () => {location.hash='review/'+el('session').value+'/1';};
  el('command').onchange = () => {
    location.hash=el('command').value ? 'cli/'+el('command').value : 'review/'+el('session').value+'/1';
  };
}
function renderReview(hash) {
  const [mode, part, index] = hash.split('/');
  const jump = mode==='cli' && Object.hasOwn(commands,part);
  const linkedSession = sessions.findIndex(x => x.steps.some(([key])=>key===part));
  const s = jump ? Math.max(0,linkedSession)
    : (sessions[Number(part)-1] ? Number(part)-1 : 0);
  const lesson = sessions[s];
  el('review').classList.toggle('single',jump && linkedSession < 0);
  const i = lesson.steps[Number(index)-1] ? Number(index)-1 : 0;
  const [key, note] = jump ? [part, 'Read the command boundary, then inspect its implementation.'] : lesson.steps[i];
  const cmd = commands[key];
  const f = records.get(reviewKey(key));
  const url = j => '#review/'+(s+1)+'/'+(j+1);
  show('review');
  el('review-link').href = '#' + hash;
  el('session').value=String(s+1);
  el('command').value=cmd ? key : '';
  const stops = el('stops');
  stops.replaceChildren();
  let done=0;
  lesson.steps.forEach(([target],j) => {
    const fn = records.get(reviewKey(target));
    const marked = isDone(fn);
    if (marked) done++;
    const a = make('a',(marked?'✓ ':j+1+'  ')+(commands[target] ? target : fn.name));
    a.href=url(j);
    if (!jump && i===j) a.setAttribute('aria-current','step');
    stops.append(a);
  });
  el('session-name').textContent = lesson.title;
  el('session-count').textContent = 'Session '+(s+1)+' / '+sessions.length+'   ·   '+done+' / '+lesson.steps.length+' reviewed';
  el('session-goal').textContent = lesson.goal;
  el('self-check').textContent = lesson.question;
  el('save-state').textContent = storageOK && windowHasStorage()
    ? 'Checks apply to this function wherever it appears. Saved in this browser for this file version.'
    : 'Checks last for this page session only.';
  const nav=el('step-nav');
  nav.replaceChildren();
  if (!jump) {
    if (i>0) { const prev=make('a','← Back'); prev.href=url(i-1); nav.append(prev); }
    nav.append(make('span','Stop '+(i+1)+' of '+lesson.steps.length));
    if (i+1<lesson.steps.length || s+1<sessions.length) {
      const last=i+1===lesson.steps.length;
      const next=make('a',last?'Next session →':'Next →');
      next.href=last?'#review/'+(s+2)+'/1':url(i+1);
      nav.append(next);
    }
  } else {
    const back=make('a','← Guided review');
    back.href=url(Math.max(0,lesson.steps.findIndex(([t])=>t===key)));
    nav.append(back);
  }
  nav.append(checkButton(f));
  const pane=el('review-source');
  pane.replaceChildren();
  if (cmd) {
    pane.append(make('div',cmd.group+'  /  '+key,'label'),make('div',cliHelp(key),'signature'));
    if (cmd.group==='native') pane.append(make('p','First export PYTHONPATH="$PWD/vendor/aideal_engine/src" in the project root.','path'));
    const io=make('div',undefined,'io');
    for (const [label, value] of [['Command input',cmd.inputs],['Command output',cmd.outputs]]) {
      const box=make('div');
      box.append(make('span',label,'label'),make('p',value));
      io.append(box);
    }
    pane.append(io);
    if (cmd.dispatch) {
      const [file,line]=cmd.dispatch.split(':');
      pane.append(make('span','Dispatch  →  ','minor'),sourceLink(file,line));
    }
  }
  pane.append(make('p',note,'notice'));
  if (s<2 && !jump && registry.example) pane.append(demoRounds());
  displayDefinition(f,pane);
  const jumpTo=make('a','Find this function in the full reference');
  jumpTo.href='#'+encodeURIComponent(f.id);
  pane.append(jumpTo);
}
function demoRounds() {
  const panel=make('details');
  panel.append(make('summary','Offline example · inspect each prompt, program and verdict'),
    make('p','Original README · synthetic grid · 9 × 5 pixels with 4 × 4 tiles. The checker tests three inputs. The numbers below refer to the first one.','minor'));
  const explanation=['12 · passes the area as a length','5 · adds the counts on both axes','6 · multiplies three columns by two rows'];
  registry.example.forEach(({request,response,verdict},i)=>{
    const row=make('details');
    row.append(make('summary','R'+i+' · '+explanation[i]),make('div',response.code,'signature'));
    for (const [heading,record] of [['Provider input',request],['Scripted reply',response],['Checker output',verdict]]) {
      row.append(make('div',heading,'label'),make('pre',JSON.stringify(record,null,2).replaceAll('\\n','\n'),'example-json'));
    }
    panel.append(row);
  });
  return panel;
}
function windowHasStorage() {
  try {return Boolean(window.localStorage);} catch {return false;}
}

// Output expressions and direct effects are possible paths in the source.
// Clicking a line brings its exact context into view without executing it.
function displayDefinition(f,pane) {
  pane.append(make('h2',f.name),sourceLink(f.path,f.line),
    make('p',f.summary || 'Read the definition and follow its callers below.'),
    make('div',f.kind==='class'?'Class definition':'Inputs · signature','label'),
    make('div',f.signature,'signature'));
  const source=make('details');
  source.open=true;
  source.append(make('summary','Source · lines '+f.line+'–'+f.end_line+' · select a number for VS Code'));
  const pre=make('pre',undefined,'source');
  const lines=new Map();
  f.source.split('\n').forEach((text,i)=>{
    const n=f.line+i;
    const row=make('span');
    const num=sourceLink(f.path,n,String(n));
    num.className='line-no';
    row.append(num,document.createTextNode(text));
    lines.set(n,row);
    pre.append(row);
  });
  source.append(pre);
  const lineButton=(n,label)=>{
    const btn=make('button','L'+n+'  '+label,'jump');
    btn.onclick=()=>{
      source.open=true;
      for (const [line,row] of lines) row.classList.toggle('highlight',line===n);
      lines.get(n)?.scrollIntoView({block:'center'});
    };
    return btn;
  };
  if (f.kind!=='class') {
    const exits=f.exits || [];
    const results=exits.filter(([,op])=>op!=='raise');
    const exceptions=exits.filter(([,op])=>op==='raise');
    const outputs=make('div',undefined,'output-list');
    outputs.append(make('div','Outputs · select a line to inspect','label'));
    if (!results.length) outputs.append(make('p','No explicit return or yield. Normal completion returns None. Check for in-place changes or files.'));
    for (const [n,op,expr] of results) outputs.append(lineButton(n,op+' '+expr));
    if (results.length>3) {
      const box=make('details');
      box.append(make('summary','Return and yield sites · '+results.length),outputs);
      pane.append(box);
    } else pane.append(outputs);
    for (const [label,items] of [['Explicit raises',exceptions.map(([n,,expr])=>[n,expr])],
                                  ['Possible writes, mutations and other effects',f.effects||[]]]) {
      if(!items.length)continue;
      const box=make('details');
      box.append(make('summary',label+' · '+items.length));
      for(const [n,expr] of items)box.append(lineButton(n,expr));
      pane.append(box);
    }
  }
  const callers=make('details');
  callers.append(make('summary','Direct calls ('+f.calls.length+') and callers ('+f.called_by.length+')'));
  for(const [n,id] of f.sites||[]) {
    const row=make('div',undefined,'call-row');
    row.append(lineButton(n,'↳'),functionLink(id));
    callers.append(row);
  }
  const group=make('div',undefined,'links');
  links(group,f.called_by);
  callers.append(make('h3','Called by'),group);
  pane.append(callers);
  if (f.prompts.length) pane.append(make('div','Prompt keys','label'),make('p',f.prompts.join(', ')),
    make('p','Configured prompt directory, then default_prompts.','path'));
  if (f.unresolved_calls.length) {
    const unresolved=make('details');
    unresolved.append(make('summary','External or dynamic calls · '+f.unresolved_calls.length),
      make('p',f.unresolved_calls.join(' · '),'unresolved'));
    pane.append(unresolved);
  }
  pane.append(source,make('p','Static reading guide. Return expressions are possible outcomes. A name alone cannot confirm a write, exception or runtime call.','minor'));
}


function selectFunction(id) {
  const f = records.get(id);
  if (!f) {
    show('functions');
    el('detail').replaceChildren(make('h2', 'Function not found'),
      make('p', 'This link may refer to a removed private helper or an older map. Search the current reference or return to the guided workflow.'));
    return;
  }
  selectedFunction = f.id;
  show('functions');
  const detail = el('detail');
  detail.replaceChildren();
  displayDefinition(f, detail);
  detail.append(checkButton(f));
  for (const button of el('results').children) {
    button.classList.toggle('selected', button.dataset.id === f.id);
  }
}
function revealStage(id) {
  const owns = p => p.extra_stage_ids.includes(id) || p.entries.some(e => e.stage_ids.includes(id));
  const path = paths.find(p => p.id === activePath && owns(p)) || paths.find(owns);
  if (path) renderPath(path.id);
  show('guide');
  const panel = [...document.querySelectorAll('[data-stage]')].find(p => p.dataset.stage === id);
  if (panel) {
    for (let node = panel; node; node = node.parentElement) {
      if (node.tagName === 'DETAILS') node.open = true;
    }
    panel.scrollIntoView({block: 'start'});
  }
}
function routeHash() {
  let id;
  try { id = decodeURIComponent(location.hash.slice(1)); } catch (_) { return; }
  if (sessions.length && /^(review|cli)(\/|$)/.test(id)) renderReview(id);
  else if (!id || id.startsWith('path-')) {
    renderPath(id ? id.slice(5) : paths[0]?.id);
    show('guide');
  } else if (id === 'functions') show('functions');
  else if (id.startsWith('stage-')) revealStage(id.slice(6));
  else selectFunction(id);
}
for (const path of paths) {
  const link = make('a');
  link.href = '#path-' + path.id;
  link.dataset.path = path.id;
  link.append(make('strong', path.title), make('span', path.subtitle));
  el('paths').append(link);
}
for (const module of data.modules) {
  const option = make('option', module.name + ' · ' + module.lines + ' lines');
  option.value = module.name;
  el('module').append(option);
}
if (stages.has('operator_guidance')) el('operator-details').append(stagePanel('operator_guidance'));
el('limitations').textContent = data.limitations;
el('query').oninput = filter;
el('module').onchange = filter;
el('pending').onchange = filter;
window.addEventListener('hashchange', routeHash);
setupReview();
renderPath(activePath);
filter();
routeHash();
