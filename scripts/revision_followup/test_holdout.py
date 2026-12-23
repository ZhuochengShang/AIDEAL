"""Offline checks. Set AIDEAL_REVISION_REVIEW to include the local study audit."""

import hashlib
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from scripts.revision_followup import holdout

fingerprint = holdout.fingerprint


class HoldoutTests(unittest.TestCase):
    def test_public_fields_only(self):
        target = "python:lib.fn"
        task = dict(
            library="demo",
            goal="Calculate the sum",
            input_contract="Two numbers",
            output_contract="Their sum",
            named_apis=["lib.fn"],
        )
        row = dict(pair="demo", library="python")

        def contract(task, pair, library):
            return task

        self.assertIn("Required API: lib.fn", holdout._prompt(task, row, target, contract))
        with self.assertRaises(ValueError):
            holdout._prompt(dict(task, fixtures=[123]), row, target, contract)
        with self.assertRaises(ValueError):
            holdout._prompt(dict(task, named_apis=[]), row, target, contract)

    @unittest.skipUnless(holdout.HAS_WORKERS, "Study-owner discovery package required")
    def test_public_only(self):
        from studies.discovery.bank import LIBRARIES, expand, module

        count = 0
        for lib, title in LIBRARIES.items():
            cases = module(lib).cases()
            inventory = {(title, api) for case in cases for api in case["targets"]}
            public, private, index = expand(lib, cases, inventory)
            for row in index:
                if row["mode"] != "micro":
                    continue
                count += 1
                task, oracle = public[row["task"]], private[row["pair"]]
                (target,) = oracle["targets"]
                prompt = holdout._prompt(task, row, target, holdout.public_contract)
                self.assertIn(task["goal"], prompt)
                self.assertIn(task["named_apis"][0], prompt)
                self.assertNotIn(oracle["reference"], prompt)
                with self.assertRaises(ValueError):
                    holdout._prompt(
                        dict(task, fixtures=oracle["fixtures"]),
                        row,
                        target,
                        holdout.public_contract,
                    )
                with self.assertRaises(ValueError):
                    holdout._prompt(dict(task, named_apis=[]), row, target, holdout.public_contract)
        self.assertEqual(count, 120)

    def test_changed_inputs_stop(self):
        for key in holdout.PINS:
            with self.assertRaisesRegex(ValueError, "Changed " + key):
                holdout._check(key, {"changed": True})

    def test_history_uses_operation_not_substrings_or_scores(self):
        pilot = "pilot"
        private = {
            pilot: dict(
                kind="puzzle",
                targets=["python:d.Op"],
                fixtures=[{"input": [1], "expected": 314159}],
            )
        }
        prior = dict(bank="RDPro Scala", task="scale", required_APIs="RasterMetadata.rescale")
        dev = {"b": {"development": {"trials": [dict(id="dev", target="sql:ST_Y")]}}}
        pins = dict(
            pilot=fingerprint([pilot]),
            development=fingerprint([("b", "dev", "sql:ST_Y")]),
            prior=fingerprint([("RDPro Scala", "scale", "RasterMetadata.rescale")]),
        )
        with patch.dict(holdout.PINS, pins), patch.object(holdout, "read", return_value=dev):
            for score in ("passed", "failed"):
                with patch.object(
                    holdout,
                    "_rows",
                    side_effect=[[dict(problem_id=pilot)], [dict(prior, Revised=score)]],
                ):
                    blocked, inputs = holdout._history(Path("."), private)
                self.assertEqual(
                    set(blocked), {"python:d.Op", "scala:class:RasterMetadata.rescale", "sql:ST_Y"}
                )
                self.assertEqual(set(inputs), {fingerprint([1])})

    @unittest.skipUnless(
        holdout.HAS_WORKERS and os.environ.get("AIDEAL_REVISION_REVIEW"),
        "Study-owner review files required",
    )
    def test_local_study(self):
        root = Path(os.environ["AIDEAL_REVISION_REVIEW"])
        with TemporaryDirectory() as tmp:
            out = Path(tmp) / "audit"
            args = ["holdout", "--review", str(root), "--out", str(out)]
            with patch("sys.argv", args):
                holdout.main()
                with self.assertRaises(FileExistsError):
                    holdout.main()
            payload = (out / "public-tasks.json").read_bytes()
            tasks = json.loads(payload)
            audit = holdout.read(out / "holdout-audit.json")
            self.assertEqual(hashlib.sha256(payload).hexdigest(), audit["public_tasks_sha256"])
            self.assertEqual(
                audit["by_bank"],
                dict(
                    rdpro_scala=8,
                    sedonadb=12,
                    mdanalysis=17,
                    tslearn=18,
                    mir_eval=16,
                    thumbnailator=7,
                ),
            )
            self.assertFalse(audit["approved"])
            self.assertEqual(len(audit["decisions"]), 120)
            chosen = [r for r in audit["decisions"] if r["included"]]
            self.assertEqual(sum(bool(r["prior_pilot_inputs_reused"]) for r in chosen), 15)
            self.assertEqual(len({t["targets"][0] for t in tasks}), 78)
            self.assertEqual([r["task"] for r in chosen], [t["task"] for t in tasks])
            for task in tasks:
                self.assertEqual(set(task), {"bank", "task", "prompt", "targets"})


if __name__ == "__main__":
    unittest.main()
