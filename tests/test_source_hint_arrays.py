"""An opt-in fixture probe must never turn a shape edit into a new test."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

from scripts.prepare_array_hint import measure
from workflow.ablation import bind, bytes_sha256
from workflow.source_hint_arrays import attach, PROTOCOL
from workflow.source_hint_authoring import REQUEST_SCHEMA, validate_authoring_response


class ArrayHints(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root = Path(root.name)
        self.source = self.root / "fixture.py"
        self.source.write_text("class Input:\n    shape = (7, 8, 1)\nref = Input()\n__PROGRAM__\n")
        program = ("import numpy as np\nmodel.fit(ref)\n"
                   "a = model.predict(query)  # keep\nassert a.shape == (3,)\n")
        caller = bytes_sha256(program.encode())
        self.case = {"case_id": "id", "requested_target": {"api_id":"python:lib.Model"},
                     "failed_program_sha256": caller, "failed_program_excerpt": program,
                     "source_window": "raise ValueError('axes mismatch')"}
        self.record = {"case_id": "id", "protocol": PROTOCOL, "source_revision": "a",
                       "split": "development", "caller_sha256": caller,
                       "shapes": {"ref": [7, 8, 1], "query": [3, 5, 1]},
                       "artifacts": [bind(self.source)]}
        self.attach()

    def attach(self):
        p = self.root / "observation.json"
        p.write_text(json.dumps(self.record))
        attach([self.case], bind(p), "a")

    def check(self, expression, **changes):
        request = {"schema": REQUEST_SCHEMA, "sent":False, "provider_calls":0, "case_ids":["id"],
                   "user":json.dumps({"cases":[self.case]})}
        row = {"case_id":"id", "requirement_id":"bad_axes", "decision":"propose",
               "action":"Pad the time axis to the fitted length.",
               "source_quote":"axes mismatch", "violated_requirement":"Axes differ.",
               "argument_expression":expression, **changes}
        return validate_authoring_response(request, {"schema_version":1, "proposals":[row]})[0]

    def test_probe_emits_only_named_shapes(self):
        result = measure({"scaffold": bind(self.source), "interpreter": {"path":sys.executable},
                          "scaffold_marker":"__PROGRAM__"}, ("ref",), self.root)
        self.assertEqual(result, {"ref":[7, 8, 1]})

    def test_reconstructs_one_argument(self):
        expr = "np.pad(query, ((0,0),(0,ref.shape[1]-query.shape[1]),(0,0)), mode='edge')"
        row = self.check(expr)
        self.assertEqual(row["corrected_program"], self.case["failed_program_excerpt"].replace(
            "predict(query)", "predict(" + expr + ")"))
        self.assertEqual(row["status"], "unvalidated")

    def test_rejects_impossible_reshape_or_wrong_fixture(self):
        for expr in ["np.reshape(query,(3,8,1))", "np.reshape(query,(3,5,1))",
                     "np.pad(query,((0,1),(0,3),(0,0)))", "np.pad(query,((0,0),(0,2),(0,0)))",
                     "np.pad(query[:0],((0,0),(0,3),(0,0)))", "np.random.rand(3,8,1)",
                     "np.pad(ref,((0,0),(0,3),(0,0)))", "f(query)", "np.pad(query,x())",
                     "np.pad(query, ((0,0),(0,3),(0,0)), mode=f())", "query); x() #"]:
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                self.check(expr)

    def test_full_program_and_contradictory_action_are_rejected(self):
        for changes in ({"corrected_program":"pass"}, {"action":"Reshape the arrays."},
                        {"action":"Pad query to match ref."}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.check("np.pad(query, ((0,0),(0,3),(0,0)))", **changes)

    def test_refuses_changed_caller_split_and_data(self):
        for key in ["caller_sha256", "split", "source_revision", "case_id"]:
            value = self.record[key]
            self.record[key] = "changed"
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.attach()
            self.record[key] = value
        self.source.write_text("different")
        with self.assertRaises(ValueError):
            self.attach()
