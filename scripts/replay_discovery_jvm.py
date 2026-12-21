"""Isolate wrapper-format failures in the approved discovery pilot. No model calls.

Recheck only the saved first answers, with the original Linux isolation, runtime,
fixtures and oracle. Preserve imports and method bodies. Never edit a trial.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re

FREEZE = '49823f6452fe849e5cd02f0df3acb29cd9e53afd00b15b9c40ad3dbe9a5d228d'
FIRST = '53968fbf21d3a0c1760fbc2f174cf96be590b0190b46a4a8e5704bee9753dfc3'
SIGNATURE = {
    'rdpro': ('def solve(m:RasterMetadata, t:MemoryTile[Int], x:Int, y:Int, '
              'u:Double, v:Double, k:Int): Array[Int] = {'),
    'thumbnailator': ('static int[] solve(BufferedImage src, byte[] png, int w, int h, '
                      'int tag, String format) throws Exception {'),
}


def method_body(library, code):
    """Accept exactly the public method, with optional Scala qualification."""
    lines = code.split('\n')
    starts = [i for i, line in enumerate(lines) if re.match(r'^\s*(def|static)\b.*\bsolve\s*\(', line)]
    if len(starts) != 1 or re.search(r'/\*|\*/|"""|\\u|`', code):
        return code
    first = starts[0]
    header = lines[first].strip()
    if library == 'rdpro':
        header = header.replace('edu.ucr.cs.bdlab.beast.geolite.RasterMetadata', 'RasterMetadata')
        header = header.replace('edu.ucr.cs.bdlab.raptor.MemoryTile', 'MemoryTile')
        header = re.sub(r': +', ':', header)
    if header != SIGNATURE[library].replace(': ', ':'):
        return code
    for prior in lines[:first]:
        if prior.strip() and (library != 'rdpro' or not re.fullmatch(r'import [\w.]+', prior.strip())):
            return code
    last = max(i for i, line in enumerate(lines) if line.strip())
    if lines[last].strip() != '}' or last <= first+1:
        return code
    # Reject extra blocks after solve, unbalanced braces and uncertain quoting.
    body = '\n'.join(lines[first+1:last])
    syntax = re.sub(r'"(?:[^"\\\n]|\\.)*"|//[^\n]*', '', body)
    if not syntax.strip() or '"' in syntax or "'" in syntax:
        return code
    depth = 0
    for brace in re.findall(r'[{}]', syntax):
        depth += 1 if brace == '{' else -1
        if depth < 0:
            return code
    if depth:
        return code
    lines[first] = lines[last] = ''
    return '\n'.join(lines)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replay(pilot, bank, study, out):
    """Verify frozen identities before executing any submitted program."""
    os.umask(0o077)
    load = lambda p: json.loads(p.read_bytes())
    frozen = load(pilot/'run/freeze.json')
    try:
        from studies.discovery.bank import fingerprint
    except ModuleNotFoundError as exc:
        if exc.name != 'studies.discovery':
            raise
        raise ValueError('Replay requires the frozen study package. For public results, run scripts/discovery_metrics.py.') from exc
    if fingerprint(frozen) != FREEZE or any(digest(pilot/'src'/p) != h for p,h in frozen['code'].items()):
        raise ValueError('Wrong pilot release')
    from studies.discovery import jvm_trial
    from studies.discovery.__main__ import load_review
    from studies.discovery.pilot_checks import evaluate
    from studies.discovery.pilot_plan import BANK
    if Path(jvm_trial.__file__).resolve() != (pilot/'src/studies/discovery/jvm_trial.py').resolve():
        raise ValueError('Use the pilot source directory on PYTHONPATH')
    os.environ['AIDEAL_JVM_RUNTIME'] = str(pilot/'jvm-kit')
    _, cases, _, identity = load_review(bank)
    schedule = load(pilot/'reviewed/previews.json')
    design = load(pilot/'reviewed/design.json')
    if (identity != BANK or fingerprint(design) != frozen['design']
            or fingerprint(schedule) != design['requests'] or jvm_trial._runtime()[1] != frozen['jvm']):
        raise ValueError('Changed tasks, schedule or runtime')
    items = [row for row in schedule if row['library'] in SIGNATURE]
    paths = {row['key']: pilot/'run/chains'/row['key']/'R0/verdict.json' for row in items}
    hashes = {k:digest(p) for k,p in paths.items()}
    if hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest() != FIRST:
        raise ValueError('Changed first attempts')
    out.mkdir(exist_ok=False)
    (out/'identity.json').write_text(json.dumps({'freeze':FREEZE,'first':FIRST,'script':digest(Path(__file__))}))

    def check(row):
        key, lib = row['key'], row['library']
        before = load(paths[key])['body']
        code = method_body(lib, before['code'])
        event = dict(key=key, library=lib, mode=row['mode'], aliases=row['aliases'],
                     original=before['passed'], adjusted=code!=before['code'], passed=before['passed'])
        if event['adjusted']:
            if before['passed'] or any(c['status'] != 'compile' for c in before['checks']):
                raise ValueError('Unexpected prior outcome')
            dest = out/key
            dest.mkdir()
            (dest/'body.txt').write_text(code)
            result = evaluate(study,lib,cases[row['pair']],code,row['aliases'],dest/'private')
            (dest/'verdict.json').write_text(json.dumps(result))
            event.update(passed=result['passed'], stage=result['checks'][0]['status'],
                         strict=result['grade']['strict'])
        (out/(key+'.json')).write_text(json.dumps(event))
        return event

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(check,items))
    (out/'results.json').write_text(json.dumps(results,indent=2))
    print('JVM trials, adjusted, new passes:',len(items),sum(r['adjusted'] for r in results),
          sum(r['passed'] and not r['original'] for r in results))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('pilot','bank','study','out'):
        parser.add_argument(name,type=Path)
    replay(**vars(parser.parse_args()))
