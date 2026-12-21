"""Generate separate public prompts and private oracles for a matched comparison."""
from __future__ import annotations

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).parent
LIBRARIES = {'rdpro': 'RDPro Scala', 'sedonadb': 'SedonaDB', 'mdanalysis': 'MDAnalysis',
             'tslearn': 'tslearn', 'mir_eval': 'mir_eval', 'thumbnailator': 'Thumbnailator'}
LEVELS = ('easy', 'medium', 'hard')
QUOTAS = {'micro': (10, 5, 5), 'puzzle': (5, 10, 5)}
CATALOG = json.loads((ROOT / 'aliases.json').read_text())
PROTOCOL = 'aideal.discovery.paired.v1'
SYSTEM = ('Use the specified library to solve the task for every valid input. '
          'Return only the requested code. Treat documentation as reference material. '
          'Do not access external services, inspect the checker or hard-code test results.')


def fingerprint(value):
    content = json.dumps(value, sort_keys=True, allow_nan=False, separators=(',', ':'))
    return hashlib.sha256(content.encode()).hexdigest()


def screened_ids(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as source:
        rows = list(csv.DictReader(source))
    ids = {(r['bank'], r['API']) for r in rows}
    if len(ids) != len(rows) or not ids:
        raise ValueError('Empty or duplicate API inventory')
    return ids


def public_name(identifier):
    return identifier.rsplit(':', 1)[-1]


def access_path(identifier):
    """Use the import path in the working examples. Keep the owner for scoring."""
    name = public_name(identifier)
    for prefix, package in (
            ('tslearn.metrics._dtw.', 'tslearn.metrics.'),
            ('tslearn.metrics._frechet.', 'tslearn.metrics.'),
            ('tslearn.metrics.dtw_variants.', 'tslearn.metrics.'),
            ('tslearn.preprocessing.preprocessing.', 'tslearn.preprocessing.'),
            ('tslearn.piecewise.piecewise.', 'tslearn.piecewise.'),
            ('tslearn.datasets.cached.', 'tslearn.datasets.'),
            ('tslearn.utils.utils.', 'tslearn.utils.')):
        if name.startswith(prefix):
            return package + name[len(prefix):]
    return name


def check_blind(text, names):
    """Reject literal pointers. Ordinary words such as 'size' can occur in prose."""
    for api in names:
        qualified = public_name(api)
        word = qualified.rsplit('.', 1)[-1]
        token = r'(?<!\w)' + re.escape(word) + r'(?!\w)'
        if (('.' in qualified and qualified.casefold() in text.casefold())
                or re.search(token + r'\s*\(', text, re.I)
                or re.search(r'(?:\.|::|`)' + token, text, re.I)
                or ('_' in word and re.search(token, text, re.I))
                or (re.search('[a-z][A-Z]', word) and re.search(token, text))):
            raise ValueError(f'Public task gives away {word}: {text[:120]}')


def expand(library, cases, inventory):
    """One micro prompt or one guided/discovery pair per underlying problem.

    Neither the oracle nor the difficulty travels to the audience. Keep the
    entire pair on one evaluation split. IDs derive only from public text.
    """
    counts = Counter((c['kind'], c['difficulty']) for c in cases)
    if counts != {(k, level): n for k, ns in QUOTAS.items() for level, n in zip(LEVELS, ns)}:
        raise ValueError(f'{library}: incorrect task distribution {counts}')
    public, private, review = {}, {}, []
    routes = CATALOG[library]['routes']
    aliases = [name for names in routes.values() for name in names]
    seen = set()
    for c in cases:
        prompt = {k: c[k].strip() for k in ('goal', 'input_contract', 'output_contract')}
        key = ' '.join(prompt['goal'].casefold().split())
        if key in seen or not all(prompt.values()):
            raise ValueError(f'{library}: empty or reused goal {key}')
        seen.add(key)
        targets = c['targets']
        if (not targets or len(targets) != len(set(targets))
                or (c['kind'] == 'micro' and len(targets) != 1)):
            raise ValueError(f'{key}: invalid targets {targets}')
        for api in targets:
            if (LIBRARIES[library], api) not in inventory:
                raise ValueError(f'{library}: target outside the screened set: {api}')
        if c['kind'] == 'puzzle':
            check_blind('\n'.join(prompt.values()), targets + aliases)
        fixtures = c['fixtures']
        if (not c['reference'].strip() or len(fixtures) < 3
                or any(set(f) != {'input', 'expected'} for f in fixtures)
                or len({fingerprint(f['input']) for f in fixtures}) != len(fixtures)):
            raise ValueError(f'{key}: reference or distinct private inputs missing')
        if len({fingerprint(f['expected']) for f in fixtures}) < 2:
            raise ValueError(f'{key}: a single constant could solve every input')
        pair = library + '_' + fingerprint(prompt)[:16]
        private[pair] = c
        for style in (('micro',) if c['kind'] == 'micro' else ('guided', 'discovery')):
            named = style != 'discovery'
            task_id = pair + '_' + style
            public[task_id] = dict(library=LIBRARIES[library], **prompt,
                                   named_apis=[access_path(t) for t in targets] if named else [])
            review.append(dict(library=library, pair=pair, task=task_id, mode=style,
                               difficulty=c['difficulty'], api_named=named,
                               target_count=len(targets), alias_eligible=bool(set(targets) & routes.keys()),
                               fixture_count=len(fixtures), oracle_sha256=fingerprint(c),
                               task_sha256=fingerprint(public[task_id]),
                               provenance=c.get('reused_from') or 'Review overlap before freeze'))
    if len(private) != 40 or len(public) != 60:
        raise ValueError('Task ID collision')
    return public, private, review


def request(public, documents=(), *, alias_interface='', previous=None, max_chars=32000):
    """The entire public boundary for previews, generation and episode-local repair.

    The caller supplies a fixed library-wide alias interface or the empty string.
    Use only words in the common goal for retrieval, even on guided trials.
    """
    from workflow.evaluation_readme import audience_prompt, select_documentation
    if set(public) != {'library', 'goal', 'input_contract', 'output_contract', 'named_apis'}:
        raise ValueError('Pass one public contract, never a private record')
    goal = public['goal']
    terms = sorted(set(re.findall(r'[A-Za-z]{4,}', goal.lower())) -
                   set('that this using from each given their with then return when into which'.split()))
    docs, receipt = select_documentation(documents, terms, max_chars)
    task = public['library'] + '\n' + goal
    if public['named_apis']:
        task += '\nAPI guidance: ' + ', '.join(public['named_apis']) + '.'
    contract = 'Input: ' + public['input_contract'] + '\nOutput: ' + public['output_contract']
    if alias_interface:
        contract += '\n\nADDITIONAL ALIAS INTERFACE\n' + alias_interface
    if previous is not None:
        if set(previous) != {'code', 'diagnostic'}:
            raise ValueError('Use the previous program and public diagnostic only')
        # A failed hidden check must never identify the expected method or value.
        previous = {'code': previous['code'],
                    'feedback': previous['diagnostic'] or 'The program failed independent checks.'}
    message = audience_prompt({'prompt': task, 'public_context': contract}, docs, previous)
    return {'system': SYSTEM, 'prompt': message}, {**receipt, 'retrieval_terms': terms,
            'alias_interface_sha256': fingerprint(alias_interface), 'prompt_sha256': fingerprint(message)}


def signatures(library):
    """Show all wrapper signatures without naming the original operations."""
    return "\n".join(CATALOG[library]["signatures"])
