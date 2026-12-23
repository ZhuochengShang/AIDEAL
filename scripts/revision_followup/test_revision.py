"""Regression tests for split, stopping, and validation logic without a model."""

import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import revise as r

API = "python:lib.foo"
item = {"api": API, "key": "example", "reference": None}


class TestStudy(unittest.TestCase):
    def develop(self, attempts, responses=("first", "second", "third")):
        with (
            patch.object(r.n, "directory", return_value=Path("grounding")),
            patch.object(r, "render", return_value={"system": "sys", "user": "D1"}),
            patch.object(r.meter, "ask", side_effect=responses) as ask,
            patch.object(r, "check", side_effect=attempts) as check,
            patch.object(r.n.grounding, "reference", return_value=None),
            patch.object(r, "author", return_value=("no_source", None)) as author,
        ):
            outcome = r.develop(None, "tslearn", item, "D1")
            return outcome, ask.call_args_list, check.call_count, author.call_count

    def test_stop_at_first_pass(self):
        outcome, calls, checks, authors = self.develop([dict(passed=True, category="pass")])
        self.assertEqual((len(calls), checks, authors), (1, 1, 0))

    def test_feedback_is_per_attempt(self):
        problem = dict(passed=False, category="compile", diagnostic="public error")
        outcome, calls, checks, authors = self.develop([problem] * 3)
        self.assertEqual((len(calls), checks, authors), (3, 3, 1))
        self.assertIn("second", calls[2].args[5])
        self.assertNotIn('"program": "first"', calls[2].args[5])
        self.assertEqual(calls[0].args[5], "D1" + r.DEV)

    def test_provider_and_infrastructure(self):
        self.assertEqual(self.develop([], [""])[2:], (0, 0))
        failure = dict(passed=False, category="timeout", diagnostic="timeout")
        self.assertEqual(self.develop([failure] * 3)[3], 0)

    def test_unchanged_text_and_sections(self):
        txt = "Head\n## API Test: `foo`\nx\n\n## API Test: `bar`\ny\n"
        h, entries = r.n.sections(txt)
        self.assertEqual(h + "".join(entries.values()), txt)
        with self.assertRaises(RuntimeError):
            r.n.sections(txt + txt)

    def test_screen_examples(self):
        e = [f'x=foo({k})\nassert x=={k}\nprint("__CHECK__ python:lib.foo x=",x)' for k in range(3)]

        def test(ex):
            return r.clean_response(
                json.dumps(dict(examples=ex, guidance="Use integers.", diagnosis="typed")),
                "tslearn",
                API,
            )

        self.assertTrue(test(e))
        self.assertIsNone(test(e[:1] * 3))
        self.assertIsNone(test([s.replace("foo(", "fake(") for s in e]))
        self.assertIsNone(test([s.replace("assert x", "assert True or x") for s in e]))

    def test_paths(self):
        self.assertNotIn("/home/", r.public("root /home/name/private/files/example.csv"))
        with self.assertRaises(RuntimeError):
            r.public("GOOGLE_API_KEY")


class PairedStudy(unittest.TestCase):
    def test_one_entry_changes_only(self):
        from evaluate import variant

        template = {"system": "a", "user": "Documentation:\nold entry\nTASK"}
        self.assertEqual(variant(template, "old entry", "old entry"), template)
        self.assertEqual(
            variant(template, "old entry", "new entry"),
            {"system": "a", "user": "Documentation:\nnew entry\nTASK"},
        )
        with self.assertRaises(RuntimeError):
            variant(template, "other", "new")

    def test_no_unknown_entries(self):
        from tempfile import TemporaryDirectory

        import evaluate
        from evaluate import validate_bank

        with TemporaryDirectory() as tmp, patch.object(evaluate, "ROOT", Path(tmp)):
            base = Path(tmp) / "test"
            r.save(base / "eligible.json", [API])
            base.joinpath("D1.md").write_text(f"## API Test: `{API}`\nx\n")
            base.joinpath("D2.md").write_text(f"## API Test: `{API}`\ny\n")
            r.save(
                base / "verified.json",
                dict(
                    complete=True, bank="test", document=r.fingerprint(base / "D2.md"), changes=[]
                ),
            )
            with self.assertRaisesRegex(RuntimeError, "Unverified changes"):
                validate_bank("test")

    def test_order_and_gates(self):
        from evaluate import order

        self.assertEqual(set(order(API)), {"eval_d1", "eval_d2"})
        self.assertEqual(len({order(str(i)) for i in range(30)}), 2)
