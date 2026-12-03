"""Zero-provider current-source salvage checks for native fix hints."""

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from workflow.ablation import bind, load, seal_record
from workflow.native_hints import prepare_native_hints
from workflow.source_hint_salvage import (prepare_source_hint_salvage,
                                          verify_source_hint_salvage)
from workflow.treatment_versions import _run


SOURCE = """def resize(width, height):
    if width <= 0:
        raise ValueError("Width must be positive.")
    if height <= 0:
        raise ValueError("Height must be positive.")
    return [width, height]
"""


class SourceHintSalvageTests(unittest.TestCase):
    def setUp(self):
        saved_git_config_count = os.environ.pop("GIT_CONFIG_COUNT", None)
        if saved_git_config_count is not None:
            self.addCleanup(os.environ.__setitem__, "GIT_CONFIG_COUNT", saved_git_config_count)
        temporary = tempfile.TemporaryDirectory(prefix="aideal-hint-salvage-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source_root = self.root / "library"
        self.source_root.mkdir()
        self.source = self.source_root / "lib.py"
        self.source.write_text(SOURCE)
        _run(self.source_root, "init", "-b", "original")
        _run(self.source_root, "add", ".")
        _run(self.source_root, "commit", "-m", "Pinned source")
        self.revision = _run(self.source_root, "rev-parse", "HEAD")
        self.identity = "lib.py:1:resize"
        self.preview = self.root / "preview.json"
        self.write_preview([])
        self.manifest = self.root / "manifest.json"
        self.write_manifest()

    def write(self, path, value):
        Path(path).write_text(json.dumps(value, indent=2) + "\n")

    def case(self):
        return {
            "evidence_id": "dev-width",
            "function_id": self.identity,
            "diagnostic": "ValueError: Width must be positive.",
            "attribution": {
                "function_id": self.identity,
                "error_line": 3,
                "original_message": "Width must be positive.",
            },
        }

    def write_preview(self, cases):
        self.write(self.preview, seal_record({
            "schema_version": 1,
            "source_root": str(self.source_root),
            "baseline_revision": self.revision,
            "split": "development",
            "condition": "original",
            "round": 0,
            "cases": cases,
            "skipped": [],
            "artifacts": [bind(self.source)],
        }))

    def write_manifest(self, proposals=(), validations=()):
        self.write(self.manifest, {
            "schema_version": 1,
            "library_id": "fixture",
            "source_root": str(self.source_root),
            "source_revision": self.revision,
            "failure_previews": [str(self.preview)],
            "existing_native_proposals": [str(p) for p in proposals],
            "existing_native_validations": [str(p) for p in validations],
            "evidence_artifacts": [],
        })

    def hint(self):
        return {
            "function_id": self.identity,
            "requirement_id": "positive_width",
            "error_line": 3,
            "original_message": "Width must be positive.",
            "action": "Pass a width greater than zero.",
            "evidence_id": "dev-width",
            "source_quote": "if width <= 0:",
            "trigger_code": "result = resize(0, 5)",
            "corrected_code": "result = resize(10, 5)",
        }

    def proposal(self):
        spec = self.root / "spec.json"
        self.write(spec, {
            "schema_version": 1,
            "split": "development",
            "source_sha256": {"lib.py": bind(self.source)["sha256"]},
            "hints": [self.hint()],
        })
        return Path(prepare_native_hints(
            self.source_root, spec, self.root / "proposal")['proposal'])

    def test_empty_current_failure_preview_blocks_without_calls_or_changes(self):
        result = prepare_source_hint_salvage(self.manifest, self.root / "package")
        receipt = load(result["receipt"])
        self.assertEqual(result["status"], "blocked")
        self.assertFalse(result["evaluation_admitted"])
        self.assertEqual(receipt["provider_calls"], 0)
        self.assertEqual(receipt["library_executions"], 0)
        self.assertIn("no_current_failure_at_supported_existing_exception_path",
                      receipt["blockers"])
        self.assertEqual(self.source.read_text(), SOURCE)
        self.assertEqual(verify_source_hint_salvage(result["receipt"]), receipt)

    def test_supported_failure_without_proposal_is_authoring_blocker(self):
        self.write_preview([self.case()])
        result = prepare_source_hint_salvage(self.manifest, self.root / "package")
        receipt = load(result["receipt"])
        self.assertEqual(receipt["counts"]["supported_current_failures"], 1)
        self.assertEqual(receipt["next_stage"], "author_requirement_grounded_proposal")
        self.assertIn("no_current_source_native_hint_proposal", receipt["blockers"])
        self.assertFalse(receipt["evaluation_admitted"])

    def test_rebound_proposal_still_requires_all_four_controls(self):
        self.write_preview([self.case()])
        proposal = self.proposal()
        self.write_manifest(proposals=[proposal])
        result = prepare_source_hint_salvage(self.manifest, self.root / "package")
        receipt = load(result["receipt"])
        self.assertEqual(receipt["counts"]["rebound_proposals"], 1)
        self.assertEqual(receipt["next_stage"], "run_offline_paired_controls")
        self.assertEqual(receipt["required_controls"],
                         ["trigger", "corrected", "valid", "nearby_negative"])
        self.assertFalse(receipt["evaluation_admitted"])

    def test_replayed_validation_is_only_installation_ready_state(self):
        self.write_preview([self.case()])
        proposal_path = self.proposal()
        proposal = load(proposal_path)
        validation = self.root / "validation.json"
        self.write(validation, {"fixture": "verified by patched existing verifier"})
        self.write_manifest(validations=[validation])
        with patch("workflow.source_hint_salvage.verify_native_validation",
                   return_value=proposal):
            result = prepare_source_hint_salvage(self.manifest, self.root / "package")
            receipt = load(result["receipt"])
            self.assertEqual(receipt["status"], "validated_ready_for_installation_review")
            self.assertTrue(receipt["evaluation_admitted"])
            self.assertEqual(receipt["counts"]["validated_hints"], 1)
            self.assertEqual(verify_source_hint_salvage(result["receipt"]), receipt)
        self.assertFalse(receipt["installation_performed"])
        self.assertFalse(receipt["evaluation_performed"])

    def test_changed_source_revision_fails_closed(self):
        self.source.write_text(SOURCE.replace("return [width, height]", "return [height, width]"))
        with self.assertRaises(ValueError):
            prepare_source_hint_salvage(self.manifest, self.root / "package")
        self.assertFalse((self.root / "package").exists())

    def test_dynamic_exception_path_is_rejected_not_promoted(self):
        dynamic = SOURCE.replace('"Width must be positive."', 'f"Width {width} must be positive."')
        self.source.write_text(dynamic)
        _run(self.source_root, "add", ".")
        _run(self.source_root, "commit", "-m", "Dynamic diagnostic")
        self.revision = _run(self.source_root, "rev-parse", "HEAD")
        self.write_preview([self.case()])
        self.write_manifest()
        result = prepare_source_hint_salvage(self.manifest, self.root / "package")
        receipt = load(result["receipt"])
        self.assertEqual(receipt["counts"]["supported_current_failures"], 0)
        self.assertEqual(receipt["counts"]["rejected_preview_cases"], 1)
        self.assertFalse(receipt["evaluation_admitted"])

    def test_receipt_tamper_is_detected(self):
        result = prepare_source_hint_salvage(self.manifest, self.root / "package")
        receipt = load(result["receipt"])
        receipt["provider_calls"] = 1
        self.write(result["receipt"], receipt)
        with self.assertRaisesRegex(ValueError, "Changed or unsafe"):
            verify_source_hint_salvage(result["receipt"])


if __name__ == "__main__":
    unittest.main()
