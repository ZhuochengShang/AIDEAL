"""Fail-closed tests for the zero-call source-hint authoring stage."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from workflow.ablation import bind, digest, load, seal_record
from workflow.source_hint_controls import (
    _open_proposal, validate_source_hint_controls, verify_source_hint_controls)
from workflow.source_hint_authoring import (
    _jvm_message_site, _map_jvm, _python_message_site, _rust_message_site,
    _rust_site_for_message, _source_frames,
    prepare_source_hint_authoring,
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
    def test_rust_forwarded_text_cannot_identify_the_originating_exception(self):
        source = 'fn kernels() {\n    sedona_internal_datafusion_err!("{e}")\n}\n'
        observed = "st_closestpoint(geometry, geometry): No kernel matching arguments"
        with self.assertRaisesRegex(ValueError, "not_unique_in_bound_source"):
            _rust_site_for_message(source, "kernels.rs", observed)

        source += 'fn check() {\n    plan_err!("{}({args}): No kernel matching arguments", name)\n}\n'
        site = _rust_site_for_message(source, "kernels.rs", observed)
        self.assertEqual(5, site["error_line"])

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
        self.assertIn("Preserve the supplied inputs", request["system"])
        self.assertIn("A reshape preserves the number of elements", request["system"])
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

    def test_installer_instructions_and_exception_patches_are_not_caller_fixes(self):
        receipt = load(self.package()["receipt"])
        request = load(receipt["request_previews"][0]["path"])
        proposal = {
            "case_id": "native-one", "decision": "propose",
            "requirement_id": "positive_value", "violated_requirement": "x must be positive",
            "action": "Pass a value greater than zero.", "source_quote": "if x <= 0:",
            "corrected_program": "requested_api(1)",
        }
        for changes, error in [
                ({"action": "append constant guidance suffix"}, "tell the caller"),
                ({"action": "message_suffix_only"}, "tell the caller"),
                ({"corrected_program": "raise ValueError(\n    str(X_fit_dims)\n)"}, "corrected caller"),
                ({"corrected_program": "requested_api("}, "Python caller snippet")]:
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, error):
                validate_authoring_response(request, {
                    "schema_version": 1, "proposals": [{**proposal, **changes}]})
        proposal["action"] = "Append a positive value to the input list."
        proposal["corrected_program"] = "result = requested_api(1)\nassert result == 1"
        rows = validate_authoring_response(request, {
            "schema_version": 1, "proposals": [proposal]})
        self.assertEqual(rows[0]["status"], "unvalidated")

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

    def test_jvm_lookup_uses_tracked_package_and_actual_method_line(self):
        source = self.source_root / "src/main/java/pkg/Reader.java"
        source.parent.mkdir(parents=True)
        source.write_text('''package pkg;
public class Reader {
  public void reset() {
  }

  public int read(int i) {
    if (i < 0)
      throw new IllegalArgumentException("Bad index");
    return i;
  }
}
''')
        (self.source_root / "Reader.java").write_text("package other;")
        _run(self.source_root, "add", ".")
        frame = _source_frames("    at pkg.Reader.read(Reader.java:8)\n")[0]
        _, _, filename, line, owner = frame
        resolved = _map_jvm(filename, owner, self.source_root)
        self.assertEqual(resolved, source)
        relative = resolved.relative_to(self.source_root).as_posix()
        site = _jvm_message_site(resolved.read_text(), relative, line, owner)
        self.assertEqual(site["function_id"], f"{relative}:6:read")
        self.assertEqual(site["message_kind"], "jvm_literal")
        with self.assertRaisesRegex(ValueError, "explicit throw"):
            _jvm_message_site(resolved.read_text(), relative, 9, owner)

    def test_jvm_lookup_rejects_untracked_mismatched_and_duplicate_sources(self):
        source = self.source_root / "pkg/Parser.scala"
        source.parent.mkdir()
        source.write_text("package pkg\nobject Parser {}")
        frame = ("Parser.scala", "pkg.Parser$.parse", self.source_root)
        with self.assertRaises(ValueError):
            _map_jvm(*frame)
        _run(self.source_root, "add", ".")
        self.assertEqual(_map_jvm(*frame), source)
        for owner in ("pkg.Unrelated.parse", "other.Parser.parse"):
            with self.assertRaises(ValueError):
                _map_jvm("Parser.scala", owner, self.source_root)
        duplicate = self.source_root / "second/pkg/Parser.scala"
        duplicate.parent.mkdir(parents=True)
        duplicate.write_text(source.read_text())
        _run(self.source_root, "add", ".")
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            _map_jvm(*frame)

    def test_jvm_lookup_rejects_tracked_symlink(self):
        source = self.source_root / "pkg/Reader.java"
        source.parent.mkdir()
        source.symlink_to(self.source)
        _run(self.source_root, "add", ".")
        with self.assertRaises(ValueError):
            _map_jvm("Reader.java", "pkg.Reader.read", self.source_root)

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

    def test_rust_format_macro_has_single_literal_message_proof(self):
        text = '''pub fn validate(value: i32) -> datafusion_common::Result<()> {
    if value <= 0 {
        return exec_err!("Value {} must be positive", value);
    }
    Ok(())
}
'''
        site = _rust_message_site(
            text, "rust/pkg/src/lib.rs", 3, "pkg::validate")
        self.assertEqual(site["message_kind"], "rust_format_literal")
        self.assertEqual(site["rust_error_form"], "rust_error_macro")
        candidate = {"exception_site": {key: site[key] for key in (
            "message_kind", "message_start", "message_end",
            "message_expression", "exception_statement")}}
        edited, proof = render_message_only_patch(
            text, "rust/pkg/src/lib.rs", candidate, "positive_value",
            'Pass a value greater than zero; do not use {unknown}.')
        start, end = proof["changed_span"]
        self.assertEqual(text[:start], edited[:start])
        self.assertEqual(text[end:], edited[start + len(proof["replacement"]):])
        self.assertIn("[AIDEAL fix:positive_value]", edited)
        self.assertIn("{{unknown}}", edited)
        self.assertEqual(edited.count("value);"), 1)

    def test_rust_datafusion_format_literal_is_supported_but_raw_is_not(self):
        text = '''fn parse(value: &str) -> DataFusionError {
    DataFusionError::Execution(format!("Bad value: {}", value))
}
'''
        site = _rust_message_site(text, "src/parse.rs", 2, "parse")
        self.assertEqual(site["rust_error_form"], "rust_datafusion_error")
        raw = '''fn parse() -> DataFusionError {
    DataFusionError::Execution(format!(r#"bad"#))
}
'''
        with self.assertRaisesRegex(ValueError, "raw strings"):
            _rust_message_site(raw, "src/parse.rs", 2, "parse")

    def test_rust_backtrace_frame_is_parsed_without_guessing(self):
        diagnostic = (
            "  3: sedona_expr::validate\n"
            "     at rust/sedona-expr/src/lib.rs:42:9\n")
        frames = _source_frames(diagnostic)
        self.assertEqual(frames, [(0, "rust", "rust/sedona-expr/src/lib.rs",
                                   42, "sedona_expr::validate")])

    def test_rust_non_error_expression_fails_closed(self):
        text = '''fn validate(value: i32) -> Result<(), String> {
    if value <= 0 { return Err(format!("bad {}", value)); }
    Ok(())
}
'''
        with self.assertRaisesRegex(ValueError, "supported existing error"):
            _rust_message_site(text, "src/lib.rs", 2, "validate")

        nested = '''fn validate(value: i32) -> datafusion_common::Result<()> {
    if value <= 0 { return exec_err!(make_message("bad", value)); }
    Ok(())
}
'''
        with self.assertRaisesRegex(ValueError, "supported existing error"):
            _rust_message_site(nested, "src/lib.rs", 2, "validate")

    def test_rust_comments_do_not_supply_the_error_literal(self):
        text = '''fn validate(value: i32) -> datafusion_common::Result<()> {
    // Return the input column's metadata, including `"extension"` markers.
    // A quote in prose must not consume the later executable string.
    return plan_err!(
        // "This comment is not the emitted diagnostic"
        "actual diagnostic: {}", value);
}
'''
        site = _rust_message_site(text, "src/lib.rs", 4, "validate")
        self.assertEqual(site["message_expression"], '"actual diagnostic: {}"')

    def test_rust_source_only_attribution_selects_innermost_function(self):
        text = '''fn outer(value: i32) -> datafusion_common::Result<()> {
    fn inner(value: i32) -> datafusion_common::Result<()> {
        return exec_err!("inner diagnostic: {}", value);
    }
    inner(value)
}
'''
        site = _rust_message_site(text, "src/lib.rs", 3)
        self.assertTrue(site["function_id"].endswith(":inner"))

    def test_registered_sql_ledger_blocks_without_fabricated_attribution(self):
        ledger = self.root / "ledger.json"
        self.write(ledger, {"scope": "Original R0 development failures",
                            "records": [{"api_id": "sql:ST_Test", "diagnostic": "bad"}]})
        self.write_manifest(failure_preview=None, failure_ledger=str(ledger))
        receipt = load(self.package()["receipt"])
        self.assertEqual(receipt["status"], "blocked_no_authorable_source_failure")
        self.assertEqual(receipt["estimated_provider_calls"], 0)
        self.assertEqual(receipt["counts"]["attributed_cases"], 0)

    def test_registered_sql_ledger_uses_unique_source_bound_rust_error(self):
        rust = self.source_root / "rust/pkg/src/lib.rs"
        rust.parent.mkdir(parents=True)
        rust.write_text('''pub fn validate_raster(actual: &str) -> datafusion_common::Result<()> {
    if actual != "Raster" {
        return plan_err!("RS_Test expects a Raster (Struct) argument, got {}", actual);
    }
    Ok(())
}
''')
        _run(self.source_root, "add", ".")
        _run(self.source_root, "commit", "-m", "Add registered SQL fixture")
        self.revision = _run(self.source_root, "rev-parse", "HEAD")
        target = {
            "api_id": "sql:rs_test", "qualified_name": "rs_test", "owner": "",
            "signature": "rs_test(raster)", "parameters": [{"name": "raster"}],
            "preferred_public_path": "rs_test",
        }
        target["target_fingerprint"] = digest(target)
        self.write(self.attempt / "request.json", {
            "api": target["api_id"], "round": 0, "system": "audience",
            "user": "use rs_test", "requested_target_declaration": target,
        })
        self.write(self.attempt / "provider.json", {"status": "returned"})
        self.write(self.attempt / "execution.json", {"exit_code": 1})
        diagnostic = ("sedonadb._lib.SedonaError: RS_Test expects a Raster "
                      "(Struct) argument, got Utf8")
        (self.attempt / "stdout.txt").write_text("")
        (self.attempt / "stderr.txt").write_text(diagnostic + "\n")
        (self.attempt / "response.txt").write_text(
            'sd.sql("SELECT rs_test(\'x\')").to_arrow_table()\n')
        (self.attempt / "ApiTest.py").write_text(
            'sd.sql("SELECT rs_test(\'x\')").to_arrow_table()\n')
        ledger = self.root / "sql-ledger.json"
        self.write(ledger, {
            "scope": "Original R0 development failures",
            "records": [{"api_id": "sql:rs_test", "status": "fail",
                         "category": "unknown", "diagnostic": diagnostic,
                         "attempts": [str(self.attempt)]}],
        })
        origin = self.root / "registration-origin.json"
        self.write(origin, {
            "schema": 2, "kind": "registered_sql_origin_audit",
            "source_commit": self.revision, "records": [{
                "api_id": "sql:rs_test", "selection_status": "selected",
                "source_registration_bindings": [{
                    "defining_file": "rust/pkg/src/lib.rs",
                    "source_sha256": bind(rust)["sha256"],
                }],
            }, {
                # One unrelated selected API without a proven source binding
                # must not block the source-bound rs_test failure.
                "api_id": "sql:rs_unbound", "selection_status": "selected",
                "source_registration_bindings": [],
            }],
        })
        self.write_manifest(
            failure_preview=None, failure_ledger=str(ledger),
            registered_sql_origin=str(origin), source_revision=self.revision)
        receipt = load(self.package()["receipt"])
        self.assertEqual(receipt["status"], "ready_for_human_review_before_provider")
        self.assertEqual(receipt["counts"]["attributed_cases"], 1)
        self.assertEqual(receipt["counts"]["rejected_cases"], 0)
        case = receipt["candidates"][0]
        self.assertEqual(case["requested_target"]["api_id"], "sql:rs_test")
        self.assertIn("provider_process", case["evidence"])
        self.assertEqual(case["exception_site"]["message_kind"],
                         "rust_format_literal")
        self.assertEqual(case["failing_function"]["path"],
                         "rust/pkg/src/lib.rs")
        response = {
            "schema_version": 1, "proposals": [{
                "case_id": case["case_id"], "decision": "propose",
                "requirement_id": "raster_argument",
                "violated_requirement": "The argument must be a Raster struct.",
                "action": "Pass a Raster expression instead of a string path.",
                "source_quote": "if actual != \"Raster\"",
                "corrected_program": 'sd.sql("SELECT rs_test(raster_col)")',
            }],
        }
        provider = self.root / "rust-provider.py"
        provider.write_text(
            "import json,sys\njson.load(sys.stdin)\nprint(json.dumps(" +
            repr({"code": json.dumps(response), "finish_reason": "STOP",
                  "completion_metadata_expected": True}) + "))\n")
        authoring = run_source_hint_authoring_request(
            self.root / "package/READINESS.json",
            receipt["request_previews"][0]["path"],
            [sys.executable, str(provider)], self.root / "rust-authoring", 30)
        self.assertEqual(authoring["status"],
                         "response_validated_source_unchanged")
        prepared = prepare_source_hint_candidate(
            self.root / "package/READINESS.json",
            self.root / "rust-authoring/AUTHORING.json",
            self.root / "rust-candidate")
        _, proposal = _open_proposal(prepared["proposal"])
        edited = Path(proposal["sources"][0]["candidate"]["path"]).read_text()
        self.assertIn("[AIDEAL fix:raster_argument]", edited)
        self.assertIn('plan_err!("RS_Test expects', edited)
        self.assertEqual(rust.read_text().count("[AIDEAL fix:"), 0)


if __name__ == "__main__":
    unittest.main()
