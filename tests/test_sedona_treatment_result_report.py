import csv
import hashlib
from io import StringIO
import json
from decimal import Decimal
from pathlib import Path
import tempfile
import unittest

from scripts.sedonadb.summarize_treatment_results import (
    build_report,
    json_digest,
    markdown,
    provider_record,
    rounds_csv,
    summarize_authoring,
    verify_round,
)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def binding(path):
    path = Path(path).resolve()
    return {"path": str(path), "sha256": digest(path)}


def write(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    return path


class SedonaTreatmentResultReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.package = self.root / "package"
        self.output = self.root / "evaluation"
        self.package.mkdir()
        self.ids = ["sql:ST_One", "sql:ST_Two"]
        self.conditions = {"aliases": "A", "readme_alias": "D1+A"}
        files = {}
        completions = {}
        for offset, (condition, paper) in enumerate(self.conditions.items()):
            condition_root = self.output / condition
            launch = write(condition_root / "LAUNCH.json", {
                "condition": condition, "api_ids": self.ids,
                "fresh_initial_generation": True,
            })
            spec = write(self.package / "specs" / f"sedonadb.{condition}.json", {
                "condition": condition, "paper_condition": paper,
                "output": str(condition_root), "api_ids": self.ids,
                "initial_round_plan": {"decision": "fresh_r0_required",
                                       "imported_outcomes": 0},
            })
            files[str(spec.relative_to(self.package))] = digest(spec)
            rows = {
                self.ids[0]: [self.round(condition_root, self.ids[0], 0, "pass",
                                         10 + offset, 2, 1.0, 2.0, 4.0)],
                self.ids[1]: [
                    self.round(condition_root, self.ids[1], 0, "fail",
                               20 + offset, 3, 1.5, 2.5, 5.0),
                    self.round(condition_root, self.ids[1], 1, "pass",
                               30 + offset, 4, 2.0, 3.0, 6.0),
                ],
            }
            result = {
                "condition": condition, "mode": "live", "selected": 2,
                "rows": rows, "cumulative_passes": {"R0": 1, "R1": 2, "R2": 2},
                "complete": True,
                "terminal_counts": {"pass": 2, "fail": 0, "infra": 0,
                                    "provider_pending": 0, "generation_invalid": 0},
                "imported_rounds": 0, "launch": binding(launch),
            }
            write(condition_root / "result.json", result)
            completion = write(condition_root / "completion.json", result)
            completions[condition] = binding(completion)
        package_manifest = write(self.package / "PACKAGE_MANIFEST.json", {
            "schema": "aideal.sedonadb_treatment_conditions_package.v1",
            "status": "prepared_not_launched", "namespace": self.output.name,
            "conditions": self.conditions, "targets_per_condition": 2,
            "files": files, "provider_calls": 0, "evaluation_launched": False,
        })
        controller = {
            "schema": "aideal.sedonadb_treatment_evaluation_controller.v1",
            "status": "complete", "package": binding(package_manifest),
            "conditions": list(self.conditions), "completions": completions,
            "fresh_r0_required": True, "imported_outcomes": 0,
        }
        self.controller = write(self.root / "controller/COMPLETION.json",
                                {**controller, "sha256": json_digest(controller)})

    def round(self, root, api, number, outcome, incoming, outgoing,
              provider_s, native_s, wall_s):
        token = hashlib.sha256(api.encode()).hexdigest()[:8]
        attempt = root / "apis" / token / f"round_{number:02d}" / "execution" / "run" / "attempt_0001"
        write(attempt / "provider.json", {
            "status": "returned", "wall_s": provider_s,
            "usage": {"calls": 1, "input_tokens": incoming,
                      "output_tokens": outgoing, "missing_usage_calls": 0,
                      "usage_complete": True},
        })
        write(attempt / "execution.json", {"exit_code": 0 if outcome == "pass" else 1,
                                            "wall_s": native_s})
        metrics = {
            "status": outcome, "attempts": 1, "attempt_evidence": [str(attempt)],
            "wall_s": wall_s, "llm_calls": 1, "input_tokens": incoming,
            "output_tokens": outgoing,
            "by_model": {"google:gemini-3.1-flash-lite": {
                "calls": 1, "input_tokens": incoming, "output_tokens": outgoing,
                "missing_usage_calls": 0, "usage_complete": True,
            }},
        }
        result_path = write(root / "apis" / token / f"round_{number:02d}" / "result.json",
                            {"metrics": {api: metrics}})
        return {"logical_round": number, "outcome": outcome,
                "result": str(result_path), "metrics": metrics}

    def authoring_receipt(self):
        request = write(self.root / "authoring/request.json",
                        {"model": "gemini-3.1-flash-lite"})
        process = write(self.root / "authoring/provider/attempt_0001/process.json",
                        {"status": "ok", "seconds": 2.5})
        body = {
            "schema": "aideal.registered-sql-alias-authoring/v1",
            "status": "response_validated_source_unchanged", "provider_calls": 1,
            "usage": {"input_tokens": 100, "output_tokens": 20},
            "request": binding(request), "artifacts": [binding(process)],
        }
        receipt = self.root / "authoring/AUTHORING.json"
        write(receipt, {**body, "sha256": json_digest(body)})
        return receipt

    def test_authoring_receipts_from_cluster_bind_both_file_size_and_hash(self):
        receipt = self.authoring_receipt()
        body = json.loads(receipt.read_text())
        del body["sha256"]
        for ref in [body["request"], *body["artifacts"]]:
            ref["bytes"] = Path(ref["path"]).stat().st_size
        write(receipt, {**body, "sha256": json_digest(body)})
        rates = Decimal("0.25"), Decimal("1.50")
        self.assertEqual(100, summarize_authoring([receipt], *rates)[0]["input_tokens"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            summarize_authoring([receipt, receipt], *rates)
        body["artifacts"][0]["bytes"] += 1
        write(receipt, {**body, "sha256": json_digest(body)})
        with self.assertRaisesRegex(ValueError, "size"):
            summarize_authoring([receipt], *rates)

    def test_recomputes_round_accuracy_usage_time_and_separate_authoring(self):
        report = build_report(self.controller, [self.authoring_receipt()],
                              Decimal("0.25"), Decimal("1.50"))
        self.assertEqual("verified_complete", report["status"])
        self.assertEqual(4, report["evaluation_totals"]["api_condition_chains"])
        self.assertEqual(6, report["evaluation_totals"]["model_calls"])
        self.assertEqual(123, report["evaluation_totals"]["input_tokens"])
        self.assertEqual(18, report["evaluation_totals"]["output_tokens"])
        self.assertEqual(2, report["conditions"][0]["rounds"][1]["cumulative_accepted"])
        self.assertEqual(0, report["conditions"][0]["rounds"][2]["attempted_chains"])
        self.assertEqual(1, len(report["authoring"]))
        self.assertEqual(100, report["authoring_totals"]["input_tokens"])
        self.assertIn("Program acceptance by repair round", markdown(report))
        rows = list(csv.DictReader(StringIO(rounds_csv(report))))
        self.assertEqual(len(rows), 6)
        self.assertEqual([r["Documentation"] for r in rows[::3]],
                         ["Original documentation", "Generated README"])
        self.assertEqual([(r["Attempt"], r["New passes"], r["Total passed so far"])
                          for r in rows[:3]], [("Initial attempt", "1", "1"),
                                               ("First repair", "1", "2"),
                                               ("Second repair", "0", "2")])
        self.assertEqual(sum(int(r["Input tokens"]) for r in rows), 123)

    def test_missing_provider_usage_fails_closed(self):
        attempt = next(self.output.rglob("attempt_0001"))
        value = json.loads((attempt / "provider.json").read_text())
        del value["usage"]["input_tokens"]
        write(attempt / "provider.json", value)
        with self.assertRaisesRegex(ValueError, "complete returned usage"):
            build_report(self.controller, [], Decimal("0.25"), Decimal("1.50"))

    def test_completion_must_bind_the_exact_launch(self):
        completion_path = Path(json.loads(self.controller.read_text())["completions"]["aliases"]["path"])
        value = json.loads(completion_path.read_text())
        other = write(self.root / "other-launch.json", {"condition": "aliases"})
        value["launch"] = binding(other)
        write(completion_path, value)
        write(completion_path.with_name("result.json"), value)
        controller = json.loads(self.controller.read_text())
        controller["completions"]["aliases"] = binding(completion_path)
        controller["sha256"] = json_digest(
            {key: item for key, item in controller.items() if key != "sha256"})
        write(self.controller, controller)
        with self.assertRaisesRegex(ValueError, "condition LAUNCH"):
            build_report(self.controller, [], Decimal("0.25"), Decimal("1.50"))

    def test_controller_completion_seal_is_required(self):
        value = json.loads(self.controller.read_text())
        value["finished_at"] = "changed-after-completion"
        write(self.controller, value)
        with self.assertRaisesRegex(ValueError, "completion seal"):
            build_report(self.controller, [], Decimal("0.25"), Decimal("1.50"))

    def test_ordinary_failure_must_run_through_r2(self):
        controller = json.loads(self.controller.read_text())
        completion_path = Path(controller["completions"]["aliases"]["path"])
        value = json.loads(completion_path.read_text())
        api = self.ids[1]
        value["rows"][api][-1]["outcome"] = "fail"
        value["rows"][api][-1]["metrics"]["status"] = "fail"
        round_result = Path(value["rows"][api][-1]["result"])
        write(round_result, {"metrics": {api: value["rows"][api][-1]["metrics"]}})
        value["terminal_counts"] = {"pass": 1, "fail": 1, "infra": 0,
                                    "provider_pending": 0, "generation_invalid": 0}
        value["cumulative_passes"] = {"R0": 1, "R1": 1, "R2": 1}
        write(completion_path, value)
        write(completion_path.with_name("result.json"), value)
        controller["completions"]["aliases"] = binding(completion_path)
        controller["sha256"] = json_digest(
            {key: item for key, item in controller.items() if key != "sha256"})
        write(self.controller, controller)
        with self.assertRaisesRegex(ValueError, "stopped before R2"):
            build_report(self.controller, [], Decimal("0.25"), Decimal("1.50"))

    def rejected_response(self, incoming=7900, outgoing=8188):
        return {
            "status": "error", "category": "provider-incomplete-output", "wall_s": 15.6,
            "provider_response": {"finish_reason": "MAX_TOKENS", "usage_metadata": {
                "input_tokens": incoming, "output_tokens": outgoing}},
            "usage": {"calls": 1, "input_tokens": incoming, "output_tokens": outgoing,
                      "missing_usage_calls": 0, "usage_complete": True},
        }

    def test_output_limit_counts_cost_and_time_without_execution(self):
        root, api = self.root / "independent", "sql:RS_BandToDim"
        row = self.round(root, api, 2, "fail", 7900, 8188, 15.6, 0, 16.0)
        row["outcome"] = "generation_invalid"
        attempt = Path(row["metrics"]["attempt_evidence"][0])
        (attempt / "execution.json").unlink()
        write(attempt / "provider.json", self.rejected_response())
        result = verify_round(api, row, 2, root, set(), set())
        self.assertEqual((1, 7900, 8188, Decimal("15.6"), 0), (
            result["calls"], result["input_tokens"], result["output_tokens"],
            result["provider_seconds"], result["native_execution_receipts"]))

    def test_rejected_output_requires_matching_usage_and_no_execution(self):
        path = self.root / "failed" / "provider.json"
        value = self.rejected_response()
        value["provider_response"]["usage_metadata"]["input_tokens"] += 1
        write(path, value)
        with self.assertRaisesRegex(ValueError, "disagrees"):
            provider_record(path)
        value["category"] = "provider-transport"
        write(path, value)
        with self.assertRaises(ValueError):
            provider_record(path, allow_transport=True)
        write(path, self.rejected_response())
        write(path.parent / "execution.json", {"wall_s": 1})
        with self.assertRaisesRegex(ValueError, "reached execution"):
            provider_record(path)

    def test_unreferenced_refusal_is_counted_once(self):
        root = self.output / "aliases/apis/extra/round_00/execution/run/attempt_0001"
        value = self.rejected_response(10, 0)
        value["category"] = "provider-refused-output"
        value["provider_response"]["finish_reason"] = "SAFETY"
        write(root / "provider.json", value)
        report = build_report(self.controller, [], Decimal("0.25"), Decimal("1.50"))
        r0 = report["conditions"][0]["rounds"][0]
        self.assertEqual((3, 40, 5, 1, 0), (
            r0["model_calls"], r0["input_tokens"], r0["output_tokens"],
            r0["unreferenced_provider_receipts"], r0["zero_call_transport_receipts"]))
        first = next(csv.DictReader(StringIO(rounds_csv(report))))
        self.assertEqual((first["Model calls"], first["Input tokens"], first["Extra provider receipts"]),
                         ("3", "40", "1"))

    def test_unreferenced_return_and_zero_call_transport_are_counted(self):
        root = self.output / "aliases/apis/extra/round_00/execution/run"
        billed = root / "attempt_0002"
        write(billed / "provider.json", {
            "status": "returned", "wall_s": 0.5,
            "usage": {"calls": 1, "input_tokens": 5, "output_tokens": 1,
                      "missing_usage_calls": 0, "usage_complete": True},
        })
        write(billed / "execution.json", {"exit_code": 0, "wall_s": 0.2})
        transport = root / "attempt_0003"
        write(transport / "provider.json", {
            "status": "error", "wall_s": 0.1,
            "usage": {"calls": 0, "input_tokens": 0, "output_tokens": 0,
                      "missing_usage_calls": 0, "usage_complete": True},
        })
        report = build_report(self.controller, [], Decimal("0.25"), Decimal("1.50"))
        round0 = report["conditions"][0]["rounds"][0]
        self.assertEqual((3, 4), (round0["model_calls"],
                                  round0["provider_attempt_receipts"]))
        self.assertEqual((2, 1), (round0["unreferenced_provider_receipts"],
                                  round0["zero_call_transport_receipts"]))
        self.assertEqual((128, 19, 7),
                         (report["evaluation_totals"]["input_tokens"],
                          report["evaluation_totals"]["output_tokens"],
                          report["evaluation_totals"]["model_calls"]))


if __name__ == "__main__":
    unittest.main()
