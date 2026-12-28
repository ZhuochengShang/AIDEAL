"""Rebuild each measured repair source in isolation and check its public digest."""
import argparse
import csv
import hashlib
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
STUDY = HERE.parent
BASE = STUDY.parents[1] / 'scripts' / 'sedonadb'


def source_bytes(row, tmp):
    source, name = row['source'], row['filename']
    if source == 'release':
        return (BASE / name).read_bytes()
    if source.endswith('.py.txt'):
        return (HERE / source).read_bytes()
    base = 'repair_context.py' if name == 'repair_context.py' else 'matched_alias_repairs_v3.py'
    # Always patch a temporary copy. Never edit a source in the checkout.
    work = tmp / row['launch_sha256'][:12]
    work.mkdir()
    (work / base).write_bytes((BASE / base).read_bytes())
    subprocess.run(['patch', '-s', '-o', 'recovered.py', base], cwd=work,
                   input=(HERE / source).read_bytes(), check=True)
    return (work / 'recovered.py').read_bytes()


def verify(output):
    """Check every identity, then assemble one directory per distinct file set."""
    with (HERE / 'manifest.csv').open(newline='') as fp:
        sources = list(csv.DictReader(fp))
    with (STUDY / 'audit.csv').open(newline='') as fp:
        cells = list(csv.DictReader(fp))
    files, redacted = {}, set()
    with tempfile.TemporaryDirectory() as tmp:
        for row in sources:
            short = row['launch_sha256'][:12]
            data = source_bytes(row, Path(tmp))
            expected = row['redacted_sha256'] or row['launch_sha256']
            if short in files or hashlib.sha256(data).hexdigest() != expected:
                raise ValueError(f"Duplicate or mismatched source {short}")
            compile(data, row['filename'], 'exec')
            files[short] = (row['filename'], data)
            if row['redacted_sha256']:
                redacted.add(short)

    groups = {}
    for cell in cells:
        key = cell['controller_sha12'] + '+' + cell['formatter_sha12']
        groups.setdefault(key, []).append(cell['library'] + ' ' + cell['condition'])
    if {short for group in groups for short in group.split('+')} != files.keys():
        raise ValueError('The launch audit and source manifest refer to different operators')
    if output:
        output.mkdir(parents=True, exist_ok=False)
    count = 0
    for group, labels in sorted(groups.items()):
        keys = group.split('+')
        if redacted.intersection(keys):
            count += len(labels)
        if output:
            directory = output / group
            directory.mkdir()
            for key in keys:
                name, data = files[key]
                with (directory / name).open('xb') as fp:
                    fp.write(data)
        print(group, ', '.join(labels))
    print(f'{len(files) - len(redacted)} exact source identities, {len(redacted)} redacted')
    print(f'{len(cells) - count} exact file sets, {count} with a redacted wrapper')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Write source groups to a new directory.')
    verify(parser.parse_args().output)
