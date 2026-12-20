"""Join a reviewed native failure catalogue to the matching read-only lab logs.

One row represents one unsuccessful attempt. Never infer a cause or invent
expected/observed values for a bare AssertionError. Keep the original scores.
"""
import argparse
from collections import Counter
from contextlib import ExitStack
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile


def rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        yield from csv.DictReader(f)


def protect(value):
    """Keep arbitrary output inert in spreadsheets. Do not evaluate content as formulas."""
    s = str(value) if value is not None else ''
    return "'" + s if s.lstrip().startswith(('=', '+', '-', '@')) else s


def diagnostic(row, log):
    """Return a verbatim diagnostic line when present, with its source.

    Use only the bounded material collected from the lab. Retain the
    relative locator for full stack traces on the original machine.
    """
    group, excerpt = row['Diagnostic group'], row['Diagnostic excerpt']
    if group == 'Model output':
        return excerpt, 'Generation stopped before execution'
    if group == 'Assertion':
        pattern = r'(?:^|\s)(?:java\.lang\.)?AssertionError(?:$|:)'
    elif group == 'Compilation':
        pattern = r'\.(?:java|scala):\d+: error:'
    elif group == 'SQL':
        pattern = r'SedonaError:'
    else:
        # Require the recorded exception type. Avoid selecting a warning,
        # nested cause, or a generic nonzero exit from an unrelated frame.
        match = re.match(r'([\w.]+(?:Error|Exception))(?::|$)', excerpt)
        if not match:
            return excerpt, 'Catalogue excerpt'
        pattern = r'(?:^|[\s.])' + re.escape(match[1].split('.')[-1]) + r'(?::|$)'
    line = log.get('diagnostic','')
    if line and re.search(pattern, line):
        return line, 'stderr'
    return excerpt, 'Catalogue excerpt'


def file_signal(row):
    """Classify the observed path pattern only. File suitability requires review."""
    if row['Symptom'] not in ('FileNotFoundError', 'FileNotFoundException'):
        return ''
    d = row['Diagnostic excerpt']
    if 'X3DNA binary' in d:
        return 'Executable unavailable'
    if '/thumbnail.png/' in d:
        return 'Output filename used as directory'
    if 'file:output/' in d:
        return 'File URI in output path'
    if 'mdanalysis/fixtures/' in d:
        return 'Requested name under fixture folder'
    if row['Bank'] == 'mir_eval':
        return 'Requested audio annotation file'
    if 'grid.png' in d:
        return 'Image filename used without bound path'
    return 'Other missing path'


def records(folder, archive):
    audit = json.loads((folder/'Audit.json').read_text())
    withheld = {(r['bank'], r['condition'], r['api']) for r in rows(folder/'passes/verified.csv')}
    indexed = {r['Lab attempt directory']: (i, r) for i,r in enumerate(rows(folder/'Failures.csv'), 1)}
    if len(indexed) != audit['native_nonpasses']:
        raise ValueError('Missing rows or duplicate lab paths in the failure catalogue')
    counts = Counter()
    with gzip.open(archive, 'rt', encoding='utf-8') as source:
        for raw in source:
            log = json.loads(raw)
            hit = indexed.pop(log['path'], None)
            if not hit:
                raise ValueError('Duplicate or unrelated attempt in the log archive')
            number, r = hit
            if any(log.get(k) for k in ('code','stderr','stdout')):
                raise ValueError('Use the diagnostic-only collector')
            group = r['Diagnostic group']
            counts[group] += 1
            msg, origin = diagnostic(r, log)
            if group == 'Assertion' and msg.rstrip(' :').endswith('AssertionError'):
                origin += ' · no assertion message'
            key = r['Bank'], r['Code'], r['API']
            correction = 'Withheld in skip audit' if key in withheld else r['Outcome by R2']
            line = log.get('line')
            if group != 'Model output' and not log['sha256'].get('execution.json'):
                raise ValueError('Missing execution receipt')
            if group == 'Model output' and log['exit'] is not None:
                raise ValueError('An incomplete answer cannot have an exit code')
            location = f"{log['source']}:{line}" if line else ''
            # Sequence identifiers correspond to the immutable Failures.csv order.
            out = {'Example': number, **{k:r[k] for k in ('Bank','Condition','Code','API','Round',
                    'Diagnostic group','Symptom')}, 'File signal':file_signal(r),
                   'Program location':location, 'Check expression':log.get('statement') or '',
                   'Diagnostic line':msg, 'Diagnostic source':origin,
                   'Recorded excerpt':r['Diagnostic excerpt'], 'Next attempt':r['Next attempt'],
                   'Recorded by R2':r['Outcome by R2'], 'After skip audit':correction,
                   **{k:r[k] for k in ('R0','R1','R2','Separate R3','Exact hint in request',
                                    'Review flag','Target definition','Lab attempt directory','Completion SHA256')},
                   'Exit code':log.get('exit'), 'Log notes':', '.join(log.get('flags') or []),
                   'Stderr SHA256':log['sha256'].get('stderr.txt','')}
            yield out
    if indexed or counts != Counter(audit['groups']):
        raise ValueError(f'Incomplete archive or category mismatch. Missing {len(indexed)} attempts')


def export(folder, archive, output):
    """Validate every join before publishing. No model calls or program execution."""
    output.mkdir(parents=True, exist_ok=True)
    totals = Counter()
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        base = Path(tmp)
        with ExitStack() as files:
            writers = {}
            for rec in records(folder, archive):
                selected = ['All-errors']
                if rec['Diagnostic group'] == 'Assertion':
                    selected.append('Assertions')
                if rec['File signal']:
                    selected.append('Missing-files')
                for name in selected:
                    if name not in writers:
                        f = files.enter_context((base/(name+'.csv')).open('w', encoding='utf-8-sig', newline=''))
                        writers[name] = csv.writer(f)
                        writers[name].writerow(rec)
                    writers[name].writerow(map(protect, rec.values()))
                    totals[name] += 1
        receipt = dict(counts=totals, catalogue_sha256=sha256((folder/'Failures.csv').read_bytes()).hexdigest(),
                       csv_sha256={p.name:sha256(p.read_bytes()).hexdigest() for p in base.glob('*.csv')})
        (base/'Index.json').write_text(json.dumps(receipt,indent=2)+'\n')
        for path in sorted(base.iterdir(),key=lambda p:p.suffix=='.json'):
            path.replace(output/path.name)
    return totals


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('catalogue', type=Path)
    cli.add_argument('logs', type=Path, help='JSONL.gz from collect_attempt_logs.py')
    cli.add_argument('--output', type=Path)
    args = cli.parse_args()
    print(dict(export(args.catalogue, args.logs, args.output or args.catalogue/'error-examples')))
