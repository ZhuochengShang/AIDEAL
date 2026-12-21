"""Notebook presentation and step controls; execution stays in the native runner."""
from __future__ import annotations
from datetime import datetime, timezone
import difflib
import html
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import time


def panel(title, value, opened=False):
    from IPython.display import HTML, display
    text = value if isinstance(value, str) else json.dumps(value, indent=2, ensure_ascii=False)
    display(HTML('<details ' + ('open' if opened else '') + '><summary><b>' + html.escape(title)
                 + '</b></summary><pre style="white-space:pre-wrap;max-height:550px;overflow:auto;padding:12px;background:#f5f7fa;color:#172033">'
                 + html.escape(text) + '</pre></details>'))


def show_example(example):
    print(example['api'], '|', example['status'], '|', example.get('category'))
    print('Source attempt:', example['directory'])
    for name, artifact in example['artifacts'].items():
        panel(name + ' · SHA256 ' + artifact['sha256'][:12], artifact['text'])


def paired_rows(snapshot):
    """Pair identical target IDs only; incomplete/unmatched results are explicit."""
    rows = []
    banks = sorted({a['bank'] for a in snapshot['arms']})
    for bank in banks:
        arms = {a['arm']: a for a in snapshot['arms'] if a['bank'] == bank and a.get('available')}
        if not {'original', 'generated_d1'} <= arms.keys():
            rows.append({'bank': bank, 'state': 'missing arm'}); continue
        original = {t['api']: t for t in arms['original']['targets']}
        generated = {t['api']: t for t in arms['generated_d1']['targets']}
        matched = original.keys() & generated.keys()
        unclassified = sum(original[k]['status'] not in ('pass', 'fail') or generated[k]['status'] not in ('pass', 'fail') for k in matched)
        eligible = set(original) == set(generated) and not unclassified and all(a['complete'] and not a['issues'] for a in arms.values())
        gains = sum(original[k]['status'] == 'fail' and generated[k]['status'] == 'pass' for k in matched)
        losses = sum(original[k]['status'] == 'pass' and generated[k]['status'] == 'fail' for k in matched)
        rows.append({'bank': bank, 'state': 'matched' if eligible else 'incomplete or audit issue',
                     'matched_targets': len(matched), 'unmatched_targets': len(set(original) ^ set(generated)),
                     'unclassified_targets': unclassified, 'original_pass': arms['original']['passes'],
                     'd1_pass': arms['generated_d1']['passes'], 'gains': gains, 'losses': losses,
                     'delta_percentage_points': 100 * (gains - losses) / len(matched) if eligible and matched else None})
    return rows


def prompt_diff(first, second):
    return '\n'.join(difflib.unified_diff(first.splitlines(), second.splitlines(),
                                       fromfile='earlier prompt', tofile='later prompt', lineterm=''))


class TraceSession:
    """Advance the existing --pause CLI exactly one pause at a time.

    The child has no live-provider flag. Each session creates a fresh demo folder.
    A timed-out read leaves the process state intact; advance() can keep reading.
    """
    marker = b'Press Enter to continue. '

    def __init__(self, repo, output_parent, fail=False, python=None):
        self.repo = Path(repo).resolve()
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        self.output = Path(output_parent).resolve() / ('demo-' + stamp)
        self.output.parent.mkdir(parents=True, exist_ok=True)
        command = [python or sys.executable, '-u', str(self.repo / 'scripts/trace_original_micro.py'),
                   '--library', 'demo', '--repairs', '2', '--pause', '--output', str(self.output)]
        if fail: command.append('--fail')
        environment = {k: v for k, v in os.environ.items()
                       if not k.endswith(('_API_KEY', '_API_TOKEN', '_ACCESS_TOKEN', '_SECRET_ACCESS_KEY'))
                       and k != 'GOOGLE_APPLICATION_CREDENTIALS'}
        environment['PYTHONDONTWRITEBYTECODE'] = '1'
        self.process = subprocess.Popen(command, cwd=self.repo, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environment)
        self.paused = False
        self.done = False

    def advance(self, timeout=30, show=True):
        if self.done:
            text = 'Finished. Inspect the saved evidence at ' + str(self.output)
            if show: print(text)
            return text
        if self.paused:
            self.process.stdin.write(b'\n'); self.process.stdin.flush(); self.paused = False
        chunks = bytearray(); deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.process.stdout], [], [], min(.1, max(0, deadline-time.monotonic())))
            if ready:
                data = os.read(self.process.stdout.fileno(), 65536)
                if not data:
                    self.process.wait(timeout=5); self.done = True
                    self.process.stdin.close(); self.process.stdout.close(); break
                chunks.extend(data)
                if chunks.endswith(self.marker):
                    self.paused = True; break
        text = chunks.decode('utf-8', errors='backslashreplace')
        if not self.paused and not self.done:
            text += '\nStill working. Call advance() again to continue reading; no extra Enter is sent.'
        if show: print(text)
        if self.done and self.process.returncode:
            raise RuntimeError(f'Trace exited {self.process.returncode}; inspect {self.output}/trace.log\n{text}')
        return text

    def close(self):
        if not self.done:
            # EOF ends a paused demo without sending any further steps.
            self.process.stdin.close()
            try: self.process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.process.terminate(); self.process.wait(timeout=10)
            self.process.stdout.close(); self.done = True
