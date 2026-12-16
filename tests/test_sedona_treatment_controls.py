import json
from pathlib import Path
import tempfile
import unittest

from workflow.ablation import bind, save, seal_record
from scripts.sedonadb.prepare_treatment_controls import prepare_alias


class SedonaTreatmentControlPreparationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def evidence(self, name, program, payload):
        code = self.root / f"{name}.py"; code.write_text(program)
        status = "fail" if payload.get("error_message") else "pass"
        process = self.root / f"{name}.json"; save(process, seal_record({
            "schema": "aideal.sedonadb_development_execution.v1",
            "status": status, "payload": payload,
            "artifacts": [bind(code)],
        }))
        return bind(code), bind(process)

    def test_alias_plan_is_derived_from_bound_development_programs(self):
        passed, passed_process = self.evidence(
            "pass", 'table = sd.sql("SELECT RS_Test(1) AS value").to_arrow_table()\n'
                    'assert table.column("value")[0].as_py() == 1\n', {})
        failed, failed_process = self.evidence(
            "fail", 'sd.sql("SELECT RS_Test(\'bad\')").to_arrow_table()\n',
            {"error_message": "bad argument"})
        unrelated, unrelated_process = self.evidence(
            "unrelated", 'sd.sql("SELECT ST_Area(ST_GeomFromWKT(\'POINT (0 0)\'))")'
                         '.to_arrow_table()\n', {})
        ledger = self.root / "ledger.json"
        source = self.root / "source.json"; source.write_text("{}\n")
        save(ledger, seal_record({
            "schema": "aideal.sedonadb_development_execution_ledger.v1",
            "split": "development", "held_out_evidence_included": False,
            "records": [
                {"case_id": "pass", "condition": "original", "api_id": "sql:RS_Test",
                 "status": "pass", "program": passed, "process": passed_process},
                {"case_id": "fail", "condition": "original", "api_id": "sql:RS_Test",
                 "status": "fail", "failure_stage": "runtime",
                 "program": failed, "process": failed_process},
                {"case_id": "other", "condition": "generated_readme", "api_id": "sql:ST_Area",
                 "status": "pass", "program": unrelated, "process": unrelated_process},
            ], "artifacts": [bind(source)],
        }))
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

    def test_held_out_ledger_is_rejected(self):
        ledger = self.root / "ledger.json"
        source = self.root / "source.json"; source.write_text("{}\n")
        save(ledger, seal_record({"schema": "aideal.sedonadb_development_execution_ledger.v1",
                      "split": "development", "held_out_evidence_included": True,
                      "records": [], "artifacts": [bind(source)]}))
        candidate = self.root / "candidate.json"; save(candidate, {})
        with self.assertRaisesRegex(ValueError, "development-only"):
            prepare_alias(candidate, ledger, self.root / "output")


if __name__ == "__main__":
    unittest.main()
