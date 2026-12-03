"""Fail-closed tests for the zero-call source-hint authoring stage."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from workflow.ablation import bind, digest, load, seal_record
from workflow.source_hint_controls import (
    validate_source_hint_controls, verify_source_hint_controls)
from workflow.source_hint_authoring import (
    _jvm_message_site, _python_message_site, prepare_source_hint_authoring,
    prepare_source_hint_candidate, render_message_only_patch,
    run_source_hint_authoring_request, validate_authoring_response,
    verify_source_hint_authoring)
from workflow.treatment_versions import _run


PYTHON_SOURCE = '''def requested_api(x):
    return validate_value(x)


def validate_value(x):
    if x <= 0:
        raise ValueError(f"Value {x} must be positive")
    return x
'''


class SourceHintAuthoringTests(unittest.TestCase):
    def setUp(self):
        saved = os.environ.pop("GIT_CONFIG_COUNT", None)
        if saved is not None:
            self.addCleanup(os.environ.__setitem__, "GIT_CONFIG_COUNT", saved)
        temporary = tempfile.TemporaryDirectory(prefix="aideal-hint-authoring-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source_root = self.root / "library"
        self.source_root.mkdir()
        self.source = self.source_root / "lib.py"
        self.source.write_text(PYTHON_SOURCE)
        _run(self.source_root, "init", "-b", "original")
        _run(self.source_root, "add", ".")
        _run(self.source_root, "commit", "-m", "Pinned source")
        self.revision = _run(self.source_root, "rev-parse", "HEAD")
        self.attempt = self.root / "attempt"
        self.attempt.mkdir()
        target = {
            "api_id": "python:lib.requested_api",
            "qualified_name": "lib.requested_api",
            "owner": "",
            "signature": "def requested_api(x)",
            "parameters": [{"name": "x"}],
            "preferred_public_path": "lib.requested_api",
            "source_commit": self.revision,
        }
        target["target_fingerprint"] = digest(target)
        self.write(self.attempt / "request.json", {
            "api": target["api_id"], "round": 0, "system": "audience",
            "user": "use requested_api", "requested_target_declaration": target,
        })
        self.write(self.attempt / "execution.json", {"exit_code": 1})
        (self.attempt / "stdout.txt").write_text("")
        (self.attempt / "stderr.txt").write_text(
            "ValueError: Value 0 must be positive\n"
            f'  File "{self.source}", line 7, in validate_value\n')
        (self.attempt / "api_test.py").write_text(
            "from lib import requested_api\nrequested_api(0)\n")
        (self.attempt / "response.txt").write_text("requested_api(0)\n")
        evidence = {
            "provider_request": bind(self.attempt / "request.json"),
            "response": bind(self.attempt / "response.txt"),
            "execution_process": bind(self.attempt / "execution.json"),
            "stdout": bind(self.attempt / "stdout.txt"),
            "stderr": bind(self.attempt / "stderr.txt"),
            "executed_program": bind(self.attempt / "api_test.py"),
        }
        self.preview = self.root / "preview.json"
        self.write(self.preview, seal_record({
            "schema_version": 1, "source_root": str(self.source_root),
            "baseline_revision": self.revision, "split": "development",
            "condition": "original", "round": 0, "cases": [], "skipped": [],
            "intake": [{"case_id": "native-one", "api_id": target["api_id"],
                        "round": 0, "provider_status": "returned", "exit_code": 1,
                        "disposition": "no_supported_source_exception_frame",
                        "evidence": evidence}],
            "artifacts": [bind(self.source), *evidence.values()],
        }))
        self.manifest = self.root / "manifest.json"
        self.write_manifest()

    @staticmethod
    def write(path, value):
        Path(path).write_text(json.dumps(value, indent=2) + "\n")

    def write_manifest(self, **changes):
        value = {
            "schema_version": 1, "library_id": "fixture",
            "source_root": str(self.source_root), "source_revision": self.revision,
            "failure_preview": str(self.preview), "failure_ledger": None,
            "runtime_source_roots": [], "held_out_case_ids": [],
            "held_out_api_ids": [],
            "authoring": {"model": "review-model", "max_cases_per_batch": 2,
                          "max_batch_input_characters": 40_000,
                          "max_output_tokens_per_call": 2_048, "temperature": 0},
        }
        value.update(changes)
        self.write(self.manifest, value)

    def package(self):
        return prepare_source_hint_authoring(self.manifest, self.root / "package")

    def test_actual_frame_function_not_requested_api_is_attributed(self):
        result = self.package()
        receipt = load(result["receipt"])
        self.assertEqual(receipt["status"], "ready_for_human_review_before_provider")
        self.assertEqual(receipt["provider_calls"], 0)
        self.assertEqual(receipt["estimated_provider_calls"], 1)
        case = receipt["candidates"][0]
        self.assertEqual(case["requested_target"]["qualified_name"], "lib.requested_api")
        self.assertTrue(case["failing_function"]["function_id"].endswith(":lib.validate_value"))
        self.assertEqual(case["exception_site"]["message_kind"], "python_fstring")
        self.assertEqual(case["failed_program_excerpt"], "requested_api(0)\n")
        self.assertNotIn(str(self.root), case["diagnostic_excerpt"])
        request = load(receipt["request_previews"][0]["path"])
        self.assertFalse(request["sent"])
        self.assertEqual(request["provider_calls"], 0)
        self.assertNotIn("expected_output", request["user"])
        self.assertEqual(verify_source_hint_authoring(result["receipt"]), receipt)

    def test_held_out_case_never_enters_request(self):
        self.write_manifest(held_out_case_ids=["native-one"])
        result = self.package()
        receipt = load(result["receipt"])
        self.assertEqual(receipt["estimated_provider_calls"], 0)
        self.assertEqual(receipt["request_previews"], [])
        self.assertEqual(receipt["rejected_cases"][0]["reason"], "held_out")

    def test_renderer_changes_only_existing_dynamic_message_expression(self):
        receipt = load(self.package()["receipt"])
        case = receipt["candidates"][0]
        edited, proof = render_message_only_patch(
            self.source.read_text(), "lib.py", case, "positive_value",
            "Pass a value greater than zero.")
        start, end = proof["changed_span"]
        self.assertEqual(PYTHON_SOURCE[:start], edited[:start])
        self.assertEqual(PYTHON_SOURCE[end:], edited[start + len(proof["replacement"]):])
        self.assertIn("[AIDEAL fix:positive_value]", edited)
        compile(edited, "lib.py", "exec")

    def test_response_rejects_arbitrary_patch_or_invented_guard(self):
        receipt = load(self.package()["receipt"])
        request = load(receipt["request_previews"][0]["path"])
        proposal = {
            "case_id": "native-one", "decision": "propose",
            "requirement_id": "positive_value",
            "violated_requirement": "x must be positive",
            "action": "Pass a positive x.",
            "source_quote": "if x <= 0:",
            "corrected_program": "requested_api(1)",
            "source_patch": "if x <= 0: raise ValueError('new')",
        }
        with self.assertRaisesRegex(ValueError, "source patch, new guard"):
            validate_authoring_response(request, {
                "schema_version": 1, "proposals": [proposal]})
        proposal.pop("source_patch")
        proposal["new_guard"] = "if x is None"
        with self.assertRaisesRegex(ValueError, "source patch, new guard"):
            validate_authoring_response(request, {
                "schema_version": 1, "proposals": [proposal]})

    def test_grounded_response_stays_unvalidated(self):
        receipt = load(self.package()["receipt"])
        request = load(receipt["request_previews"][0]["path"])
        proposal = {
            "case_id": "native-one", "decision": "propose",
            "requirement_id": "positive_value",
            "violated_requirement": "x must be positive",
            "action": "Pass a value greater than zero.",
            "source_quote": "if x <= 0:",
            "corrected_program": "requested_api(1)",
        }
        rows = validate_authoring_response(request, {
            "schema_version": 1, "proposals": [proposal]})
        self.assertEqual(rows[0]["status"], "unvalidated")
        self.assertEqual(rows[0]["permitted_source_change"], "message_suffix_only")

    def test_one_provider_call_is_recorded_before_message_only_candidate(self):
        receipt = load(self.package()["receipt"])
        request = receipt["request_previews"][0]["path"]
        response = {
            "schema_version": 1,
            "proposals": [{
                "case_id": "native-one", "decision": "propose",
                "requirement_id": "positive_value",
                "violated_requirement": "x must be positive",
                "action": "Pass a value greater than zero.",
                "source_quote": "if x <= 0:",
                "corrected_program": "requested_api(1)",
            }],
        }
        adapter = self.root / "provider.py"
        adapter.write_text(
            "import json,sys\njson.load(sys.stdin)\nprint(json.dumps(" +
            repr({"code": json.dumps(response), "finish_reason": "STOP",
                  "completion_metadata_expected": True,
                  "usage": {"input_tokens": 12, "output_tokens": 8}}) + "))\n")
        authoring = run_source_hint_authoring_request(
            self.root / "package/READINESS.json",
            request, [sys.executable, str(adapter)], self.root / "authoring", 30)
        self.assertEqual(authoring["status"], "response_validated_source_unchanged")
        self.assertEqual(authoring["provider_calls"], 1)
        self.assertEqual(authoring["usage"]["input_tokens"], 12)
        # Reopening the same namespace reuses the sealed receipt and cannot call
        # the provider again.
        self.assertEqual(run_source_hint_authoring_request(
            self.root / "package/READINESS.json", request,
            [sys.executable, str(adapter)], self.root / "authoring", 30), authoring)
        candidate = prepare_source_hint_candidate(
            self.root / "package/READINESS.json",
            self.root / "authoring/AUTHORING.json", self.root / "candidate")
        self.assertEqual(candidate["hint_count"], 1)
        proposal = load(candidate["proposal"])
        self.assertEqual(proposal["status"], "unvalidated")
        self.assertEqual(proposal["required_later_controls"],
                         ["trigger", "corrected", "valid", "nearby_negative"])
        edited = Path(proposal["sources"][0]["candidate"]["path"]).read_text()
        self.assertIn("[AIDEAL fix:positive_value]", edited)
        self.assertEqual(self.source.read_text(), PYTHON_SOURCE)

    def test_four_paired_controls_are_required_after_authoring(self):
        receipt = load(self.package()["receipt"])
        response = {
            "schema_version": 1,
            "proposals": [{
                "case_id": "native-one", "decision": "propose",
                "requirement_id": "positive_value",
                "violated_requirement": "x must be positive",
                "action": "Pass a value greater than zero.",
                "source_quote": "if x <= 0:",
                "corrected_program": "requested_api(1)",
            }],
        }
        provider = self.root / "provider-controls.py"
        provider.write_text(
            "import json,sys\njson.load(sys.stdin)\nprint(json.dumps(" +
            repr({"code": json.dumps(response), "finish_reason": "STOP",
                  "completion_metadata_expected": True}) + "))\n")
        run_source_hint_authoring_request(
            self.root / "package/READINESS.json",
            receipt["request_previews"][0]["path"],
            [sys.executable, str(provider)], self.root / "authoring-controls", 30)
        prepared = prepare_source_hint_candidate(
            self.root / "package/READINESS.json",
            self.root / "authoring-controls/AUTHORING.json",
            self.root / "candidate-controls")
        proposal = load(prepared["proposal"])
        hint = proposal["hints"][0]
        adapter = self.root / "paired-adapter.py"
        adapter.write_text('''import hashlib,json,sys
r=json.load(sys.stdin)
candidate=bool(r["source_overrides"])
if r["role"] in ("corrected","valid"):
    p={"execution_pass":True,"oracle_pass":True,"target_reached":True,
       "public_feedback":"ok","error_type":"","error_message":"",
       "result_sha256":"1"*64}
elif r["role"]=="trigger":
    original=%r
    emitted=%r
    message=emitted if candidate else original
    p={"execution_pass":False,"oracle_pass":False,"target_reached":True,
       "public_feedback":message,"error_type":"ValueError","error_message":message}
else:
    p={"execution_pass":False,"oracle_pass":False,"target_reached":True,
       "public_feedback":"nearby error","error_type":"ValueError",
       "error_message":"nearby error"}
p["request_sha256"]=hashlib.sha256(json.dumps(r,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
print(json.dumps(p))
''' % (hint["original_message"], hint["emitted_message"]))
        valid, nearby, context = [self.root / name for name in (
            "valid.py", "nearby.py", "checker.json")]
        valid.write_text("requested_api(2)\n")
        nearby.write_text("raise ValueError('nearby error')\n")
        self.write(context, {"fixture": "offline"})
        plan = self.root / "controls.json"
        self.write(plan, {
            "schema_version": 1, "split": "development",
            "adapter": {"command": [sys.executable, str(adapter)],
                        "timeout_s": 30,
                        "artifacts": [bind(adapter), bind(Path(sys.executable))]},
            "controls": {"native-one": {
                "valid_code": bind(valid), "nearby_code": bind(nearby),
                "checker_context": bind(context)}},
        })
        result = validate_source_hint_controls(
            prepared["proposal"], plan, self.root / "control-evidence")
        self.assertEqual(result["status"], "validated")
        validated = verify_source_hint_controls(result["validation"])
        self.assertEqual(validated["hints"][0]["evidence_id"], "native-one")

    def test_scala_interpolation_has_single_span_message_proof(self):
        text = '''object Parser {
  def parse(value: String): Int = {
    if (value.isEmpty) throw new IllegalArgumentException(s"Bad value '$value'")
    value.toInt
  }
}
'''
        site = _jvm_message_site(text, "Parser.scala", 3, "example.Parser$.parse")
        self.assertEqual(site["message_kind"], "scala_interpolated")
        candidate = {"exception_site": {key: site[key] for key in (
            "message_kind", "message_start", "message_end", "message_expression",
            "exception_statement")}}
        edited, proof = render_message_only_patch(
            text, "Parser.scala", candidate, "nonempty", "Pass a non-empty value.")
        start, end = proof["changed_span"]
        self.assertEqual(text[:start], edited[:start])
        self.assertEqual(text[end:], edited[start + len(proof["replacement"]):])
        self.assertIn("s\"Bad value '$value'\"", edited)

    def test_python_format_message_is_proven_without_rewriting_arguments(self):
        text = '''def check_dims(actual, expected):
    if actual != expected:
        raise ValueError("Dimensions {} != {}".format(actual, expected))
'''
        site = _python_message_site(text, "pkg/check.py", 3, "check_dims")
        self.assertEqual(site["message_kind"], "python_format_string")
        candidate = {"exception_site": {key: site[key] for key in (
            "message_kind", "message_start", "message_end", "message_expression",
            "exception_statement")}}
        edited, proof = render_message_only_patch(
            text, "pkg/check.py", candidate, "matching_dims",
            "Pass data with the fitted trailing dimensions.")
        self.assertEqual(edited.count(".format(actual, expected)"), 1)
        self.assertTrue(proof["source_bytes_outside_message_unchanged"])
        compile(edited, "pkg/check.py", "exec")

    def test_registered_sql_ledger_blocks_without_fabricated_attribution(self):
        ledger = self.root / "ledger.json"
        self.write(ledger, {"scope": "Original R0 development failures",
                            "records": [{"api_id": "sql:ST_Test", "diagnostic": "bad"}]})
        self.write_manifest(failure_preview=None, failure_ledger=str(ledger))
        receipt = load(self.package()["receipt"])
        self.assertEqual(receipt["status"], "blocked_no_authorable_source_failure")
        self.assertEqual(receipt["estimated_provider_calls"], 0)
        self.assertEqual(receipt["counts"]["attributed_cases"], 0)


if __name__ == "__main__":
    unittest.main()
