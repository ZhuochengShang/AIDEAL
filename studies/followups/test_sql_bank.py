"""Portable contract tests plus an optional integration test on the measured runtime."""
import copy
import importlib.metadata
import json
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import sql_bank as bank
else:
    import sql_bank as bank


@unittest.skipUnless(bank.BANK.is_file(), "Requires the separate held-out SQL fixtures")
class SqlBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = bank.tasks()

    def test_coverage_and_fresh_targets(self):
        prior = {"st_area", "st_distance", "st_length", "st_contains", "st_isclosed",
                 "st_numinteriorrings", "st_xmin"}
        self.assertEqual(len(self.tasks), 16)
        self.assertEqual(sum(t["kind"] == "micro" for t in self.tasks), 8)
        self.assertEqual(len({t["api"].lower() for t in self.tasks}), 16)
        for task in self.tasks:
            with self.subTest(task=task["id"]):
                self.assertFalse(prior.intersection(api.lower() for api in task["required_apis"]))
                rows = [task["public"], *task["hidden"]]
                self.assertEqual(len({json.dumps(r["input"]) for r in rows}), 4)
                self.assertGreater(len({r["expected"] for r in rows}), 1)
                self.assertTrue(bank._parse(task, task["reference_sql"] + ";")[1])

    def test_no_private_prompt_fields(self):
        for task in self.tasks:
            before = bank.public_prompt(task)
            changed = dict(task, hidden=[{"input": ["SECRET"], "expected": "SECRET"}],
                           reference_sql="SECRET", internal_note="SECRET")
            self.assertEqual(before, bank.public_prompt(changed))
            self.assertNotIn(task["reference_sql"], before)
            self.assertIn(task["goal"], before)
            self.assertIn(bank.FORMAT, before)

    def test_rejects_unsafe_or_unparseable_text_before_launch(self):
        task = self.tasks[0]
        sql = task["reference_sql"]
        for candidate in [
            sql + "; SELECT 1", sql + " -- extra", sql + " UNION SELECT TRUE",
            "SELECT TRUE AS value FROM inputs /*ST_Touches(path_a,path_b)*/",
            "SELECT 'ST_Touches(path_a,path_b)' AS value FROM inputs",
            "SELECT ST_Touches(path_a, path_b) AS value FROM inputs WHERE 1=0",
            "SELECT ST_Touches(path_a, (SELECT path_b FROM inputs)) AS value FROM inputs",
            "SELECT ST_Touches(path_a, path_b) AS value FROM information_schema.tables",
            "SELECT ST_Touches(path_a, path_b) AS value FROM read_csv('path')",
            "SELECT RS_FromPath(path_a) AS value FROM inputs",
            "SELECT ST_Equals(path_a, path_b) AS value FROM inputs",
            "SELECT ST_Touches(path_a,path_b), TRUE AS value FROM inputs",
            "SELECT CASE WHEN FALSE THEN ST_Touches(path_a,path_b) ELSE TRUE END AS value FROM inputs",
            "SELECT ST_Touches(missing, path_b) AS value FROM inputs",
            "SELECT " + "ST_Touches(" * 10 + "path_a" + ")" * 10 + " AS value FROM inputs",
            "SELECT TRUE AS value FROM inputs\x00", "x" * 3000, "", None,
            "import os", "Here is your SQL\n" + sql, "```sql\n" + sql + "\n```",
        ]:
            with self.subTest(candidate=str(candidate)[:70]), patch.object(bank, "_run") as run:
                verdict = bank.check(task, candidate)
                self.assertEqual(verdict["status"], "invalid_sql")
                self.assertFalse(verdict["forbidden_api_ok"])
                run.assert_not_called()

    def test_target_must_be_a_call_over_input_and_all_components_are_required(self):
        micro = self.tasks[0]
        for body in ["false", "ST_Touches(1, 1)"]:
            self.assertFalse(bank._parse(micro, f"SELECT {body} AS value FROM inputs")[1])
        workflow = next(t for t in self.tasks if t["api"] == "ST_DWithin")
        partial = workflow["reference_sql"].replace("ST_EndPoint", "ST_StartPoint")
        self.assertFalse(bank._parse(workflow, partial)[1])
        for task in self.tasks:
            self.assertTrue(bank._parse(task, task["reference_sql"].swapcase())[1])

    def test_type_and_finite_checks(self):
        for value, expected, kind in [
            (True, 1, "integer"), (False, 0, "number"), (1, True, "boolean"),
            (None, 0, "number"), (float("nan"), 2, "number"), (float("inf"), 1, "number"),
            ("1", 1, "number"), (1.1, 1, "integer"), (0.001, 0, "number")
        ]:
            self.assertFalse(bank._matches(value, expected, kind))
        self.assertTrue(bank._matches(1.0000000002, 1, "number"))

    def test_private_failures_never_change_public_feedback(self):
        task = copy.deepcopy(self.tasks[0])
        result = Mock(num_rows=1, column_names=["value"])
        result.column.return_value = [Mock()]
        result.column.return_value[0].as_py.return_value = task["public"]["expected"]
        good = Mock()
        good.to_arrow_table.return_value = result
        conn = Mock()
        conn.sql.return_value = good
        wrong = bank._evaluate(conn, task, task["reference_sql"])
        self.assertEqual(wrong["status"], "wrong_output")
        conn.sql.side_effect = [good] + [RuntimeError("PRIVATE") for _ in task["hidden"]]
        error = bank._evaluate(conn, task, task["reference_sql"])
        self.assertEqual(error["status"], "execution_error")
        conn.sql.side_effect = None
        for row in task["hidden"]:
            row["expected"] = task["public"]["expected"]
        success = bank._evaluate(conn, task, task["reference_sql"])
        self.assertTrue(success["passed"])
        self.assertEqual(wrong["public_feedback"], success["public_feedback"])
        self.assertEqual(error["public_feedback"], success["public_feedback"])
        self.assertNotIn("PRIVATE", json.dumps(error))

    def test_unavailable_worker_is_unscored(self):
        task = self.tasks[0]
        with self.assertRaises(RuntimeError):
            bank.check(task, task["reference_sql"], python="/nonexistent/aideal/python")

    def test_runtime_controls_and_isolated_scoring(self):
        try:
            installed = {name: importlib.metadata.version(name) for name in bank.PIN}
        except importlib.metadata.PackageNotFoundError:
            installed = None
        if installed != bank.PIN:
            self.skipTest("Integration requires pinned SedonaDB and PyArrow")
        controls = bank.controls()
        self.assertTrue(controls["passed"])
        self.assertEqual(controls["inputs"], 64)
        self.assertEqual(controls["provider_calls"], 0)
        task = next(t for t in self.tasks if t["api"] == "ST_DWithin")
        good = bank.check(task, task["reference_sql"])
        self.assertTrue(good["passed"])
        self.assertEqual(good["matched"], 4)
        fixed = task["reference_sql"].replace(", radius)", ", 5)")
        wrong = bank.check(task, fixed)
        self.assertFalse(wrong["passed"])
        self.assertEqual(wrong["status"], "wrong_output")
        self.assertEqual(wrong["public_feedback"], good["public_feedback"])
        self.assertFalse(bank.check(task, "SELECT true AS value FROM inputs")["required_api_ok"])


if __name__ == "__main__":
    unittest.main()
