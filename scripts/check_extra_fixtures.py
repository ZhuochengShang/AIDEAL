#!/usr/bin/env python3
"""Validate additional inputs before freezing a new study.

Run in the study's scientific environment:
    python -B scripts/check_extra_fixtures.py /path/to/study

The default only prints JSON. --stage creates a new directory outside the
study, with verified files and explicit input bindings. No active settings change.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def molecular(root):
    import MDAnalysis
    import numpy as np
    from MDAnalysis.lib.formats.libmdaxdr import TRRFile
    from MDAnalysis.topology.TPRParser import TPRParser

    data = root / 'sources/mdanalysis/testsuite/MDAnalysisTests/data'
    tpr, trr = data / 'adk_oplsaa.tpr', data / 'adk_oplsaa.trr'
    with TPRParser(str(tpr)) as parser:
        topology = parser.parse()
    # The high-level trajectory reader writes offset/lock files next to its
    # input. Read sequentially through the native TRR reader to avoid this.
    frames = 0
    with TRRFile(str(trr)) as trajectory:
        require(trajectory.n_atoms == topology.n_atoms > 0, 'TPR/TRR atom count mismatch')
        for frame in trajectory:
            require(frame.hasx and frame.x.shape == (topology.n_atoms, 3)
                    and np.isfinite(frame.x).all(), 'Invalid TRR coordinates')
            require(np.isfinite(frame.box).all() and np.linalg.det(frame.box) > 0,
                    'Missing or invalid periodic box')
            frames += 1
    require(frames, 'Empty TRR trajectory')
    return MDAnalysis.__version__, dict(atoms=int(topology.n_atoms), frames=frames), {
        'tpr_path': tpr, 'trr_path': trr}


def intervals_only(source):
    """Project labeled reference data to the two columns load_intervals reads."""
    return ''.join('\t'.join(line.split()[:2]) + '\n'
                   for line in source.read_text(encoding='utf-8').splitlines()).encode()


def music(root):
    import mir_eval
    import numpy as np

    data = root / 'sources/mir_eval/tests/data'
    ref, est, lab = data / 'pattern/ref00.txt', data / 'pattern/est00.txt', data / 'segment/ref00.lab'
    a, b = (mir_eval.io.load_patterns(str(p)) for p in (ref, est))
    require(a and b, 'Empty pattern set')
    scores = mir_eval.pattern.evaluate(a, b)
    require(scores and np.isfinite(list(scores.values())).all(), 'Invalid pattern scores')
    labeled, labels = mir_eval.io.load_labeled_intervals(str(lab))
    # The source has a third label column. Never bind it directly to load_intervals.
    intervals = mir_eval.io.load_intervals(io.StringIO(intervals_only(lab).decode()))
    mir_eval.util.validate_intervals(intervals)
    require(len(labels) == len(intervals) > 0 and np.array_equal(labeled, intervals),
            'Segment boundaries differ after stripping labels')
    return mir_eval.__version__, dict(reference_patterns=len(a), estimate_patterns=len(b),
                                      intervals=len(labels), finite_pattern_metrics=len(scores)), {
        'pattern_reference_file': ref, 'pattern_estimate_file': est,
        'segment_reference_file': lab, 'interval_reference_file': lab}


def proposal(root, library):
    version, checks, files = CHECKS[library](root)
    additions, manifest = {}, {}
    for name, source in files.items():
        derived = name == 'interval_reference_file'
        filename = 'ref00.intervals.txt' if derived else source.name
        content = intervals_only(source) if derived else source.read_bytes()
        additions[name] = f'${{NEW_FIXTURE_ROOT}}/{library}/{filename}'
        manifest[name] = dict(source=str(source.relative_to(root)),
                              prepare='intervals_only' if derived else 'copy',
                              sha256=hashlib.sha256(content).hexdigest())
    return dict(status='validated', version=version, checks=checks, staging=manifest,
                proposed_sample_data_additions=additions)


def stage(root, target, report):
    """Never replace existing inputs. Publish bindings only after all hashes match."""
    root, target = root.resolve(), target.resolve()
    require(not target.is_relative_to(root), 'Choose a separate location outside the study')
    require(report and all(item['status']=='validated' for item in report.values()),
            'All requested readers must pass before staging')
    target.mkdir(parents=True, exist_ok=False)
    bindings = {}
    for library, item in report.items():
        directory = target / library
        directory.mkdir()
        bindings[library] = {}
        for role, entry in item['staging'].items():
            source = root / entry['source']
            dest = directory / Path(item['proposed_sample_data_additions'][role]).name
            data = intervals_only(source) if entry['prepare']=='intervals_only' else source.read_bytes()
            with dest.open('xb') as f:
                f.write(data)
            require(hashlib.sha256(dest.read_bytes()).hexdigest()==entry['sha256'],
                    f'Changed input for {role}')
            dest.chmod(0o444)
            bindings[library][role] = str(dest)
        directory.chmod(0o555)
    with (target / 'sample_data.json').open('x') as f:
        json.dump(bindings, f, indent=2)
    return bindings


CHECKS = {'mdanalysis': molecular, 'mir_eval': music}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study', type=Path)
    parser.add_argument('--library', choices=CHECKS)
    parser.add_argument('--stage', type=Path, help='Create a new directory outside the study')
    args = parser.parse_args()
    report = {}
    for library in [args.library] if args.library else CHECKS:
        try:
            report[library] = proposal(args.study, library)
        except Exception as exc:
            report[library] = dict(status='blocked', error=f'{type(exc).__name__}: {exc}')
    blocked = any(r['status'] != 'validated' for r in report.values())
    bindings = stage(args.study, args.stage, report) if args.stage and not blocked else {}
    print(json.dumps(dict(staged=bool(bindings), scope='future study only',
                          python=sys.version.split()[0], libraries=report,
                          sample_data=bindings), indent=2))
    return int(blocked)


if __name__ == '__main__':
    raise SystemExit(main())
