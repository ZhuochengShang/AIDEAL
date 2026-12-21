#!/usr/bin/env python3
"""Separate numeric check of the saved notebook example; zero model calls.

Invoke through the spec's bound mir_runtime.py so the library source is checked.
This diagnostic observes the saved program's local arrays without modifying it.
It does not change the native result or certify other APIs.
"""
import hashlib
import json
from pathlib import Path
import runpy
import sys
from datetime import datetime, timezone


def main():
    # This script is copied beside spec.json in the isolated lab diagnostic root.
    root = Path(__file__).resolve().parent
    result = json.loads((root / 'run/completion.json').read_text())
    rows = result['rows']['python:mir_eval.util.intervals_to_durations']
    last = rows[-1]
    if last['outcome'] != 'pass':
        raise ValueError('The saved program did not pass native execution')
    attempt = Path(last['metrics']['attempt_evidence'][-1])
    program = attempt / 'api_test.py'
    captures = []

    def observe(frame, event, _argument):
        if event == 'return' and frame.f_code.co_filename == str(program) and frame.f_code.co_name == 'api_test':
            captures.append((frame.f_locals['ref_intervals'].copy(), frame.f_locals['durations'].copy()))

    previous = sys.getprofile()
    try:
        sys.setprofile(observe)
        runpy.run_path(str(program), run_name='__main__')
    finally:
        sys.setprofile(previous)
    import numpy as np
    import mir_eval.util
    if len(captures) != 1:
        raise AssertionError('Expected exactly one observed api_test call')
    intervals, actual = captures[0]
    expected = intervals[:, 1] - intervals[:, 0]
    np.testing.assert_allclose(actual, expected, rtol=0, atol=1e-12)
    # Unequal durations supplement the generated example's uniform data.
    edge_inputs = np.array([[0., .1], [1., 1.25], [2., 4.5]])
    edge_expected = np.array([.1, .25, 2.5])
    edge_actual = mir_eval.util.intervals_to_durations(edge_inputs)
    np.testing.assert_allclose(edge_actual, edge_expected, rtol=0, atol=1e-12)
    try:
        np.testing.assert_allclose(edge_actual[::-1], edge_expected, rtol=0, atol=1e-12)
    except AssertionError:
        wrong_output_rejected = True
    else:
        raise AssertionError('Numeric checker accepted intentionally wrong output')
    try:
        mir_eval.util.intervals_to_durations(np.array([[0., 0.]]))
    except ValueError as exc:
        invalid_input_rejected = str(exc)
    else:
        raise AssertionError('Library accepted a zero-length interval')
    proof = {
        'status': 'pass', 'checked_at': datetime.now(timezone.utc).isoformat(),
        'scope': 'Observed arrays from this saved program plus three supplemental library intervals; not a held-out benchmark',
        'model_calls': 0, 'program_sha256': hashlib.sha256(program.read_bytes()).hexdigest(),
        'verifier_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'library_source': str(Path(mir_eval.util.__file__).resolve()),
        'input': intervals.tolist(), 'actual': actual.tolist(), 'expected': expected.tolist(),
        'supplemental_input': edge_inputs.tolist(), 'supplemental_actual': edge_actual.tolist(),
        'supplemental_expected': edge_expected.tolist(), 'wrong_output_rejected': wrong_output_rejected,
        'invalid_input_rejected': invalid_input_rejected,
    }
    (root / 'numeric-check.json').write_text(json.dumps(proof, indent=2) + '\n')
    print(json.dumps(proof, indent=2))


if __name__ == '__main__':
    main()
