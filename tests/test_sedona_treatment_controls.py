import json
from pathlib import Path
import tempfile
import unittest

from workflow.ablation import bind, save, seal_record
from scripts.sedonadb.prepare_treatment_controls import (
    check_corrected_caller,
    choose_unrelated,
    alias_control_queries,
    hint_control_programs,
    prepare_alias,
    snippet,
    validate_hint_trigger,
)


class SedonaTreatmentControlPreparationTests(unittest.TestCase):
    def test_corrected_caller_is_sql_client_code_and_action_is_user_facing(self):
        for action, code in [
            ("append", 'sd.sql("SELECT 1")'),
            ("single_exception_argument_expression_suffix", 'sd.sql("SELECT 1")'),
            ("Supply a point geometry.", 'plan_err!("Expected POINT")'),
            ("Supply a point geometry.", '"Expected POINT"'),
        ]:
            with self.subTest(action=action, code=code), self.assertRaises(ValueError):
                check_corrected_caller({"action": action, "corrected_code": code})
        check_corrected_caller({"action": "Supply a point geometry.",
                                "corrected_code": 'query = "SELECT ST_Y(ST_Point(1, 2))"\nsd.sql(query)'})

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def evidence(self, name, program, payload):
        code = self.root / f"{name}.py"; code.write_text(program)
        target = self.root / f"{name}-target.json"; target.write_text("{}\n")
        status = "fail" if payload.get("error_message") else "pass"
        if status == "fail" and "error_type" not in payload:
            payload = {**payload, "error_type": "sedonadb._lib.SedonaError"}
        process = self.root / f"{name}.json"; save(process, seal_record({
            "schema": "aideal.sedonadb_development_execution.v1",
            "status": status, "payload": payload,
            "artifacts": [bind(code)],
        }))
        return bind(code), bind(process), bind(target)

    def test_alias_plan_is_derived_from_bound_development_programs(self):
        passed, passed_process, passed_target = self.evidence(
            "pass", 'table = sd.sql("SELECT RS_Test(1) AS value").to_arrow_table()\n'
                    'assert table.column("value")[0].as_py() == 1\n', {})
        failed, failed_process, failed_target = self.evidence(
            "fail", 'sd.sql("SELECT RS_Test(\'bad\')").to_arrow_table()\n',
            {"error_message": "bad argument"})
        unrelated, unrelated_process, unrelated_target = self.evidence(
            "unrelated", 'sd.sql("SELECT ST_Area(ST_GeomFromWKT(\'POINT (0 0)\'))")'
                         '.to_arrow_table()\n', {})
        ledger = self.root / "ledger.json"
        source = self.root / "source.json"; source.write_text("{}\n")
        selected = self.root / "selected.json"
        selected.write_text(json.dumps(
            [f"sql:ST_Test_{number:03d}" for number in range(217)]))
        split = self.root / "split.json"
        save(split, seal_record({
            "schema": "aideal.sedonadb_development_split.v1", "status": "reviewed",
            "held_out_evidence_included": False,
            "evidence_relation": "adaptive_same_api_bank_prior_r0",
            "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
            "human_decision_reference": "test-review", "results": [bind(source)],
            "selected_manifest": bind(selected),
        }))
        save(ledger, seal_record({
            "schema": "aideal.sedonadb_development_execution_ledger.v1",
            "split": "development", "held_out_evidence_included": False,
            "evidence_relation": "adaptive_same_api_bank_prior_r0",
            "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
            "records": [
                {"case_id": "pass", "condition": "original", "api_id": "sql:RS_Test",
                 "status": "pass", "program": passed, "process": passed_process},
                {"case_id": "fail", "condition": "original", "api_id": "sql:RS_Test",
                 "status": "fail", "failure_stage": "runtime",
                 "program": failed, "process": failed_process},
                {"case_id": "other", "condition": "generated_readme", "api_id": "sql:ST_Area",
                 "status": "pass", "program": unrelated, "process": unrelated_process},
            ], "runtime_smoke": {"api_id": "sql:RS_Test", "program": passed,
                                    "requested_target": passed_target},
            "split_manifest": bind(split), "source_results": [bind(source)],
            "selected_manifest": bind(selected),
            "coverage": {"original": 217, "generated_readme": 217},
            "artifacts": [bind(source), bind(split)],
        }))
        ledger_value = json.loads(ledger.read_text())
        ledger_value.pop("sha256")
        for row, target in zip(ledger_value["records"],
                               (passed_target, failed_target, unrelated_target)):
            row["requested_target"] = target
        save(ledger, seal_record(ledger_value))
        artifact = self.root / "source.rs"; artifact.write_text("pub fn target() {}\n")
        candidate = self.root / "candidate.json"
        save(candidate, seal_record({
            "schema": "aideal.registered-sql-alias-candidate/v1",
            "status": "unvalidated",
            "aliases": [{"name": "rs_clear_test", "target_function": "sql:RS_Test",
                         "rationale": "clearer"}],
            "proofs": [{"target_function": "sql:RS_Test", "aliases": ["rs_clear_test"]}],
            "sources": [], "artifacts": [bind(artifact)],
        }))
        result = prepare_alias(candidate, ledger, self.root / "output")
        plan = json.loads(Path(result["alias_plan"]).read_text())
        case = plan["cases"][0]
        self.assertEqual("SELECT {function}(1) AS value", case["valid_sql_template"])
        self.assertEqual("SELECT {function}('bad')", case["error_sql_template"])
        self.assertFalse(plan["held_out_evidence_included"])

    def test_unrelated_alias_control_must_not_call_target_or_alias(self):
        code = self.root / "not-independent.py"
        code.write_text(
            'sd.sql("SELECT ST_Area(g), RS_Test(1)").to_arrow_table()\n')
        records = [{
            "case_id": "other", "condition": "original",
            "api_id": "sql:ST_Area", "status": "pass", "program": bind(code),
        }]
        with self.assertRaisesRegex(ValueError, "excludes target and alias"):
            choose_unrelated(records, "sql:RS_Test", "RS_Test", "rs_clear_test")

    def test_extracting_recorded_program_keeps_only_its_own_indentation(self):
        path = self.root / "executed.py"
        path.write_text("if True:\n    # TODO API_TEST_START\n"
                        "    first = 1\n    if first:\n        print(first)\n"
                        "    # TODO API_TEST_END\n")
        self.assertEqual("first = 1\nif first:\n    print(first)\n", snippet(str(path)))

    def test_alias_reference_requires_pinned_document(self):
        doc = self.root / "docs/reference/sql/st_y.qmd"
        doc.parent.mkdir(parents=True)
        doc.write_text("SELECT ST_Y(ST_Point(1,2));")
        path = self.root / "replay.json"
        replay = {"source_revision": "pinned", "cases": {"sql:ST_Y": {
            "source_doc": "docs/reference/sql/st_y.qmd", "source_sha256": bind(doc)["sha256"],
            "valid_sql_template": "SELECT {function}(ST_Point(1,2)) AS y",
            "error_sql_template": "SELECT {function}(1,2) AS y",
            "error_type": "sedonadb._lib.SedonaError", "error_message": "st_y: bad input"}}}
        path.write_text(json.dumps(replay))
        candidate = {"source_root": str(self.root), "source_revision": "pinned"}
        good, bad, refs = alias_control_queries(candidate, [], "sql:ST_Y", path, replay)
        self.assertIn("ST_Point", good)
        self.assertIn("(1,2)", bad)
        self.assertEqual(bind(doc), refs["upstream_example"])
        doc.write_text("Changed example")
        with self.assertRaisesRegex(ValueError, "differs"):
            alias_control_queries(candidate, [], "sql:ST_Y", path, replay)

    def test_reference_controls_require_matching_source_and_replay(self):
        revision = "751453f04cd6e09842adf3073b2b3dac7d1777bc"
        for target in ("sql:ST_Y", "sql:rs_ensureloaded", "sql:RS_Tile"):
            valid, nearby, kind, message, source = hint_control_programs([], target, revision, "trigger")
            self.assertEqual("reference_development_queries", source["origin"])
            self.assertEqual("sedonadb._lib.SedonaError", kind)
            self.assertIn(repr(message), nearby)
            compile(valid, "<valid>", "exec")
            compile(nearby, "<nearby>", "exec")
        with self.assertRaisesRegex(ValueError, "No exact pass"):
            hint_control_programs([], "sql:ST_Y", "another-revision", "trigger")

    def test_hint_trigger_must_match_bound_code_and_native_diagnostic(self):
        program, process, target = self.evidence(
            "trigger", 'sd.sql("SELECT RS_Test(\'bad\')").to_arrow_table()\n',
            {"error_type": "sedonadb._lib.SedonaError",
             "error_message": "bad argument"})
        trigger = {
            "case_id": "trigger", "condition": "original",
            "api_id": "sql:RS_Test", "status": "fail",
            "failure_stage": "runtime", "program": program,
            "process": process, "requested_target": target,
        }
        hint = {
            "trigger_code": 'sd.sql("SELECT RS_Test(1)")',
            "error_type": "sedonadb._lib.SedonaError",
            "original_message": "bad argument",
        }
        with self.assertRaisesRegex(ValueError, "match bound execution"):
            validate_hint_trigger(hint, trigger)

    def test_held_out_ledger_is_rejected(self):
        ledger = self.root / "ledger.json"
        source = self.root / "source.json"; source.write_text("{}\n")
        selected = self.root / "selected.json"
        selected.write_text(json.dumps(
            [f"sql:ST_Test_{number:03d}" for number in range(217)]))
        split = self.root / "split.json"; split.write_text("{}\n")
        save(ledger, seal_record({"schema": "aideal.sedonadb_development_execution_ledger.v1",
                      "split": "development", "held_out_evidence_included": True,
                      "evidence_relation": "adaptive_same_api_bank_prior_r0",
                      "causal_scope": "adaptive_same_bank", "fresh_evaluation_required": True,
                      "records": [], "split_manifest": bind(split),
                      "source_results": [bind(source)],
                      "selected_manifest": bind(selected), "coverage": {},
                      "artifacts": [bind(source), bind(split)]}))
        candidate = self.root / "candidate.json"; save(candidate, {})
        with self.assertRaisesRegex(ValueError, "development-only"):
            prepare_alias(candidate, ledger, self.root / "output")


if __name__ == "__main__":
    unittest.main()
