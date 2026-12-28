"""Offline checks of the study controller. No provider access or library execution."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'studies' / 'matched_repairs'
CONTROLLER = ROOT / 'scripts' / 'sedonadb'


def isolated(*args):
    """Keep historical imports and the process-local prompt hook out of other tests."""
    return subprocess.run(
        [sys.executable, '-B', *args], cwd=ROOT, text=True, capture_output=True,
        check=True, timeout=60,
    ).stdout


class MeasuredApiRepairs(unittest.TestCase):
    def test_messages_include_only_preceding_snippet_and_feedback(self):
        output = isolated(str(STUDY / 'trace.py'), '--show-prompts')
        self.assertEqual(re.findall(r'^R\d (\w+)$', output, re.M), ['fail', 'fail', 'pass'])
        _, *rounds = re.split(r'^R\d \w+\n', output, flags=re.M)
        prompts, replies = zip(*(r.split('Scripted reply\n', 1) for r in rounds))
        self.assertIn('(none; fresh initial attempt)', prompts[0])
        self.assertNotIn('previous_complete_snippet', prompts[0])
        for i in (1, 2):
            feedback = json.loads(next(line for line in prompts[i].splitlines()
                                       if line.startswith('{"logical_round":')))
            self.assertEqual(feedback['api'], 'python:example.total')
            self.assertEqual(feedback['logical_round'], i)
            self.assertEqual(feedback['previous_complete_snippet'], replies[i - 1].rstrip('\n'))
            self.assertEqual(feedback['previous_exit_code'], 1)
        self.assertIn('[AIDEAL fix:array]', prompts[1])
        self.assertIn('AssertionError: expected 11, observed 10', prompts[2])
        self.assertNotIn('[AIDEAL fix:array]', prompts[2])
        self.assertNotIn('total(3, 7)', prompts[2])

    def test_resume_input_binding_and_wrong_target(self):
        isolated('-c', """
from pathlib import Path
from tempfile import TemporaryDirectory
from studies.matched_repairs import trace as t
from unittest import TestCase
test = TestCase()
with TemporaryDirectory() as path:
    root = Path(path)
    rows = t.trace(root)
    def forbid(*args):
        test.fail('stable attempts must never execute again')
    test.assertEqual(rows, t.trace(root, forbid))
    wrong = {'metrics': {'other': rows[0]['metrics']}}
    with test.assertRaisesRegex(ValueError, 'another API'):
        t.runner.feedback(wrong, 'other', 1, t._strip_fences)
    (root / 'round_00' / 'response.txt').write_text('changed')
    with test.assertRaisesRegex(ValueError, 'Bound input changed'):
        t.trace(root, forbid)
""")

    def test_measured_sources(self):
        pins = {
            CONTROLLER / 'matched_alias_repairs_v3.py': '318d3ee81ec3df2506b880ba8989e275581ddcb3e3305293c62c09a0bb7f227d',
            CONTROLLER / 'matched_treatment_repairs.py': '3baee6e9581289c99426f5788cbe5c617b070368dc475637235e055a15cbddbf',
            CONTROLLER / 'repair_context.py': 'a98270220327a01a1ff03ae60074b09ae05dc4518c6ba0cc4f75225a27396f4a',
            CONTROLLER / 'generated_readme_r0.py': 'acc93e0e47f43efbb5151776ecb62f69c1d811bdfd98e7b4f46bf91692325ff9',
            STUDY / 'prompts/aideal/comprehension_write_exec.md': 'f557fcc5d4534cdfa6e596066b2106fd4d9f1ed459be8afccb8676070275c501',
        }
        for path, expected in pins.items():
            with self.subTest(file=path.name):
                self.assertEqual(sha256(path.read_bytes()).hexdigest(), expected)

    def test_audit_arithmetic(self):
        with (STUDY / 'audit.csv').open(newline='') as rows:
            cells = list(csv.DictReader(rows))
        libs = {'RDPro Scala', 'Thumbnailator', 'SedonaDB', 'mir_eval', 'MDAnalysis', 'tslearn'}
        conds = {'O', 'R', 'A', 'H', 'RA', 'RH', 'AH', 'RAH'}
        self.assertEqual(len(cells), 48)
        self.assertEqual({(c['library'], c['condition']) for c in cells},
                         {(lib, cond) for lib in libs for cond in conds})
        for c in cells:
            count = int(c['archive_repairs']) - int(c['superseded']) + int(c['replacement_repairs'])
            self.assertEqual(count, int(c['final_repairs']))
            self.assertEqual(count, int(c['snippet_matches']))
        for column, total in [('archive_repairs', 21813), ('superseded', 103),
                              ('replacement_repairs', 96), ('final_repairs', 21806)]:
            self.assertEqual(sum(int(c[column]) for c in cells), total)
        self.assertEqual(sum(int(c['final_repairs']) for c in cells if 'H' in c['condition']), 10901)
        self.assertEqual(sum(c['controller_sha12'].startswith('318d3ee81ec3') for c in cells), 22)
        self.assertEqual(sum(c['formatter_sha12'] == 'a98270220327' for c in cells), 39)
