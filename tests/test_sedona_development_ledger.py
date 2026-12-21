import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from scripts.sedonadb import build_development_ledger as ledger
from workflow.ablation import bind, load, save, seal_record


class SedonaDevelopmentLedgerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.apis = ["sql:RS_Test", "sql:ST_Area"]
        self.selected = self.root / "api_manifest.json"
        self.selected.write_text(json.dumps(self.apis) + "\n")

    def native_result(self, condition, api_id, status, index):
        round_root = self.root / condition / f"round-{index}"
        execution = round_root / "execution" / f"run-{index}"
        attempt = execution / "attempt_0001"
        attempt.mkdir(parents=True)
        code = f'print("{api_id}")'
        (attempt / "ApiTest.py").write_text(
            "# TODO API_TEST_START\n" + code + "\n# TODO API_TEST_END\n")
        (attempt / "request.json").write_text("{}\n")
        (attempt / "provider.json").write_text('{"status":"returned"}\n')
        (attempt / "execution.json").write_text(
            json.dumps({"exit_code": 0 if status == "pass" else 1}) + "\n")
        (attempt / "response.txt").write_text(code + "\n")
        (attempt / "stdout.txt").write_text("ok\n" if status == "pass" else "")
        (attempt / "stderr.txt").write_text(
            "" if status == "pass" else
            "sedonadb._lib.SedonaError: RS_Test expects a geometry\n")
        (execution / "requested_target.json").write_text(
            json.dumps({"api_id": api_id}) + "\n")
        result = round_root / "result.json"
        result.write_text(json.dumps({
            "doc_source": "original" if condition == "original" else "aideal",
            "details": {api_id: {
                "status": status, "code": code,
                "error_category": "unknown" if status == "fail" else None,
                "error": ("SedonaError at /host/path" if status == "fail" else None),
                "scala_file": str(attempt / "ApiTest.py"),
            }},
        }) + "\n")
        return result, attempt

    def aggregate(self, condition, statuses):
        rows = {}
        for index, (api_id, status) in enumerate(zip(self.apis, statuses)):
            result, attempt = self.native_result(condition, api_id, status, index)
            rows[api_id] = [{
                "logical_round": 0, "outcome": status, "result": str(result),
                "metrics": {"attempt_evidence": [str(attempt)]},
            }]
        aggregate = self.root / f"{condition}-completion.json"
        aggregate.write_text(json.dumps({
            "condition": "original" if condition == "original" else "generated_readme",
            "selected": len(self.apis), "complete": True, "rows": rows,
        }) + "\n")
        return aggregate

    def test_matched_r0_builds_controls_and_source_hint_failure_intake(self):
        original = self.aggregate("original", ["fail", "pass"])
        generated = self.aggregate("generated", ["pass", "pass"])
        split = self.root / "split.json"
        save(split, seal_record({
            "schema": "aideal.sedonadb_development_split.v1",
            "status": "reviewed", "held_out_evidence_included": False,
            "evidence_relation": "adaptive_same_api_bank_prior_r0",
            "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
            "human_decision_reference": "test decision",
            "selected_manifest": bind(self.selected),
            "results": [bind(original), bind(generated)],
        }))
        output = self.root / "ledger"
        argv = ["build_development_ledger.py",
                "--result", f"original={original}",
                "--result", f"generated_readme={generated}",
                "--split-manifest", str(split), "--output", str(output)]
        with patch("sys.argv", argv), patch.object(
                ledger, "selected_ids", return_value=self.apis):
            self.assertEqual(0, ledger.main())

        value = load(output / "LEDGER.json")
        self.assertEqual(4, len(value["records"]))
        self.assertEqual(3, sum(row["status"] == "pass" for row in value["records"]))
        self.assertEqual({"original": 2, "generated_readme": 2}, value["coverage"])
        failures = load(output / "SOURCE_HINT_FAILURES.json")
        self.assertEqual("Original R0 development failures", failures["scope"])
        self.assertEqual(1, len(failures["records"]))
        self.assertEqual([bind(original)], failures["source_results"])
        self.assertEqual("sql:RS_Test", failures["records"][0]["api_id"])
        self.assertIn("SedonaError", failures["records"][0]["diagnostic"])
        self.assertEqual(0, failures["provider_calls"])
        alias_failures = load(output / "ALIAS_DEVELOPMENT_FAILURES.json")
        self.assertEqual([{
            "category": "unknown", "diagnostic": "SedonaError at <path>",
            "count": 1, "example_api_ids": ["sql:RS_Test"],
        }], alias_failures)

    def test_requires_exactly_one_result_for_each_condition(self):
        original = self.aggregate("original", ["fail", "pass"])
        generated = self.aggregate("generated", ["pass", "pass"])
        with self.assertRaisesRegex(ValueError, "exactly one original"):
            ledger.exact_result_arguments([f"original={original}"])
        with self.assertRaisesRegex(ValueError, "exactly one original"):
            ledger.exact_result_arguments([
                f"original={original}", f"original={original}"])
        with self.assertRaisesRegex(ValueError, "exactly one original"):
            ledger.exact_result_arguments([
                f"original={original}", f"generated_readme={generated}",
                f"generated_readme={generated}"])
        self.assertEqual(
            ["original", "generated_readme"],
            [condition for condition, _ in ledger.exact_result_arguments([
                f"original={original}", f"generated_readme={generated}"])])

    def test_alias_failure_paths_and_lines_are_redacted_before_grouping(self):
        rows = [
            {
                "api_id": "sql:RS_One", "category": "compile",
                "diagnostic": (
                    'File "/Users/alice/aideal/run.py", line 17, in execute\n'
                    "ValueError: failed at /private/tmp/aideal/output.json:31:4"),
            },
            {
                "api_id": "sql:RS_Two", "category": "compile",
                "diagnostic": (
                    r'File "C:\Users\bob\aideal\run.py", line 92, in execute'
                    "\n" +
                    r"ValueError: failed at C:\temp\aideal\output.json:8:2"),
            },
        ]
        summary = ledger.compact_alias_failures(rows)
        self.assertEqual(1, len(summary))
        self.assertEqual(2, summary[0]["count"])
        self.assertEqual(["sql:RS_One", "sql:RS_Two"],
                         summary[0]["example_api_ids"])
        self.assertEqual(
            'File "<path>", line <line>, in execute\n'
            "ValueError: failed at <path>:<line>",
            summary[0]["diagnostic"])

    def test_matched_aggregate_rejects_multiple_r0_rows(self):
        aggregate = self.aggregate("original", ["fail", "pass"])
        value = load(aggregate)
        value["rows"][self.apis[0]].append(dict(value["rows"][self.apis[0]][0]))
        aggregate.write_text(json.dumps(value) + "\n")
        with self.assertRaisesRegex(ValueError, "one checked R0 row"):
            list(ledger.development_rows("original", aggregate, set(self.apis)))

    def test_legacy_native_result_remains_supported(self):
        legacy = self.root / "legacy.json"
        legacy.write_text(json.dumps({
            "doc_source": "original",
            "details": {api_id: {"status": "pass"} for api_id in self.apis},
        }) + "\n")
        rows = list(ledger.development_rows("original", legacy, set(self.apis)))
        self.assertEqual(self.apis, [row[0] for row in rows])
        self.assertTrue(all(row[2] == legacy.resolve() for row in rows))
        self.assertTrue(all(row[3] is None for row in rows))


if __name__ == "__main__":
    unittest.main()
