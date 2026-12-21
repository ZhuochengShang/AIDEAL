"""Checks for the offline discovery feedback comparison."""
import json
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts.preview_repair_feedback import compact_feedback, evaluate, LIMIT
from scripts.replay_discovery_jvm import method_body, SIGNATURE


SCALA = 'Candidate.scala:13: error: type mismatch;'
JAVA = 'Candidate.java:17: error: illegal start of expression'
TYPES = SCALA + '\n found   : Unit\n required: Array[Int]\n'


def worker(header, stderr=''):
    return dict(status='compile', diagnostic=header,
                detail=dict(returncode=1, stderr=stderr, stdout='private output'))


class CompactFeedbackTests(unittest.TestCase):
    def test_scala_body_with_import(self):
        msg = compact_feedback('import lib._\n\ndef solve(x: Int) = Array(x)', SCALA,
                               worker(SCALA, TYPES+'private test answers'))
        self.assertIn('line 3 declares solve', msg)
        self.assertIn('found Unit where Array[Int]', msg)
        self.assertNotIn('private', msg)
        self.assertLessEqual(len(msg), LIMIT)

    def test_no_assumed_cause_when_only_types_are_known(self):
        msg = compact_feedback('println(1)', SCALA, worker(SCALA, TYPES))
        self.assertNotIn('declares solve', msg)
        self.assertIn('found Unit', msg)
        self.assertEqual(compact_feedback('Array(1)', SCALA, worker(SCALA, 'Trial.scala:2: error: '+TYPES)), SCALA)

    def test_java_repeated_signature(self):
        msg = compact_feedback('static int[] solve(int w) { return new int[]{w}; }',
                               JAVA, worker(JAVA))
        self.assertIn('method body', msg)
        self.assertIn('return statement', msg)
        self.assertNotIn('Array[Int]', msg)

    def test_symbol_must_be_in_submitted_code_and_first_error(self):
        head = 'Candidate.java:5: error: cannot find symbol'
        err = head+'\n    a.lookup(x);\n    ^\n  symbol:   method lookup(int)\n  location: private'
        msg = compact_feedback('a.lookup(x);', head, worker(head, err))
        self.assertIn('method lookup', msg)
        self.assertNotIn('private', msg)
        self.assertEqual(compact_feedback('a.other(x);', head, worker(head, err)), head)
        self.assertEqual(compact_feedback('a.lookup(x);', head, worker(head, head+'\nTrial.java:1: error: other\n  symbol: method lookup')), head)

    def test_runtime_and_unrelated_records_are_untouched(self):
        for data in ({}, worker(JAVA, TYPES), dict(worker(SCALA, TYPES), status='checked'),
                     dict(worker(SCALA), detail={'returncode': 124, 'stderr': TYPES})):
            self.assertEqual(compact_feedback('def solve()', SCALA, data), SCALA)
        self.assertEqual(compact_feedback('def solve()', 'Failed checks', worker(SCALA, TYPES)), 'Failed checks')

    def test_no_truncation_of_existing_diagnostic(self):
        head = ('Candidate.scala:7: error: '+'x'*500)[:500]
        self.assertEqual(compact_feedback('def solve()', head, worker(head)),head)

    @unittest.skipUnless(importlib.util.find_spec('studies.discovery'), 'Requires the frozen study release')
    def test_only_change_feedback_on_compiler_failure(self):
        original = dict(passed=False, grade={'pass': False}, public_feedback=SCALA)
        def check(*args):
            if args[-1] is not None:
                receipt = dict(status=0, stdout=json.dumps(worker(SCALA, TYPES)))
                (args[-1]/'worker-0000.json').write_text(json.dumps(receipt))
            return original

        with TemporaryDirectory() as tmp, patch('studies.discovery.pilot_checks.evaluate', side_effect=check):
            folder = Path(tmp)
            result = evaluate(None, 'rdpro', {}, 'def solve()', False, folder)
            self.assertIn('declares solve', result['public_feedback'])
            self.assertEqual(original['public_feedback'], SCALA)
            self.assertEqual(dict(result, public_feedback=SCALA), original)
            self.assertIs(evaluate(None, 'tslearn', {}, '', False, None), original)

    def test_exact_outer_declaration_only(self):
        for lib, head in SIGNATURE.items():
            inner = 'Array(x)' if lib == 'rdpro' else 'return new int[]{w, h};'
            src = head + '\n  ' + inner + '\n}'
            self.assertEqual(method_body(lib, src), '\n  ' + inner + '\n')
            for text in (src+' \nfail()', src.replace('solve(', 'solve(extra, '), inner,
                         src + '\n' + src, src.replace(inner, '}\nother()\n{'), '/*comment*/\n'+src):
                self.assertEqual(method_body(lib, text), text)

    @unittest.skipUnless(importlib.util.find_spec('studies.discovery'), 'Requires the frozen study release')
    def test_interruption_preserves_old_receipt_and_reads_only_new_one(self):
        def new_worker(*args):
            receipt = dict(status=0, stdout=json.dumps(worker(SCALA, TYPES)))
            (args[-1]/'worker-0000.json').write_text(json.dumps(receipt))
            return dict(passed=False, public_feedback=SCALA)
        with TemporaryDirectory() as tmp, patch('studies.discovery.pilot_checks.evaluate', side_effect=new_worker):
            folder = Path(tmp)
            original = folder/'worker-0000.json'
            original.write_text('old incomplete log')
            (folder/'feedback-policy.json').write_text('original policy')
            result = evaluate(None, 'rdpro', {}, 'def solve()', False, folder)
            self.assertIn('found Unit', result['public_feedback'])
            self.assertEqual(original.read_text(), 'old incomplete log')
            self.assertEqual((folder/'feedback-policy.json').read_text(), 'original policy')
            self.assertEqual(len(list(folder.glob('recheck-*/feedback-policy.json'))), 1)

    @unittest.skipUnless(importlib.util.find_spec('studies.discovery'), 'Requires the frozen study release')
    def test_opt_in_format_change_precedes_grading(self):
        result = dict(passed=True, grade={'pass': True}, public_feedback='')
        code = SIGNATURE['rdpro']+'\nArray(x)\n}'
        for enabled in (True, False):
            with TemporaryDirectory() as tmp, patch('studies.discovery.pilot_checks.evaluate', return_value=result) as checker:
                folder = Path(tmp)
                actual = evaluate(None, 'rdpro', {}, code, True, folder, accept_matching_header=enabled)
                self.assertEqual(actual, result)
                self.assertEqual(checker.call_args.args[3], '\nArray(x)\n' if enabled else code)
                self.assertEqual(json.loads((folder/'feedback-policy.json').read_text())['removed_header'], enabled)

    def test_scala_keeps_imports_and_rejects_different_type(self):
        code = 'import pkg.ops._\n' + SIGNATURE['rdpro'] + '\nArray(k)\n}'
        self.assertEqual(method_body('rdpro', code), 'import pkg.ops._\n\nArray(k)\n')
        altered = code.replace('Array[Int]', 'Array[Double]')
        self.assertEqual(method_body('rdpro', altered), altered)
