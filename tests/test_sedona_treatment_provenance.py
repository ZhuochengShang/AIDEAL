import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from workflow.ablation import bind, seal_record
from scripts.sedonadb.build_treatment_runtimes import (
    bind as runtime_bind,
    open_baseline_wheel_receipt,
)


ROOT = Path(__file__).resolve().parents[1]


class SedonaTreatmentProvenanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_reused_baseline_wheel_requires_exact_revision_receipt(self):
        wheel = self.root / "sedonadb.whl"
        wheel.write_bytes(b"wheel")
        build_log = self.root / "build.log"
        build_log.write_text("completed\n")
        revision = "a" * 40
        receipt = self.root / "receipt.json"
        value = seal_record({
            "schema": "aideal.sedonadb_baseline_wheel.v1",
            "status": "built",
            "source_revision": revision,
            "wheel": runtime_bind(wheel),
            "artifacts": [runtime_bind(wheel), runtime_bind(build_log)],
        })
        receipt.write_text(json.dumps(value))
        self.assertEqual(revision,
                         open_baseline_wheel_receipt(receipt, wheel, revision)[
                             "source_revision"])
        with self.assertRaisesRegex(ValueError, "provenance"):
            open_baseline_wheel_receipt(receipt, wheel, "b" * 40)

    def test_reviewed_split_records_adaptive_same_bank_scope(self):
        selected = self.root / "selected.json"
        selected.write_text(json.dumps(
            [f"sql:ST_Test_{number:03d}" for number in range(217)]))
        original = self.root / "original.json"
        generated = self.root / "generated.json"
        original.write_text("{}\n")
        generated.write_text("{}\n")
        output = self.root / "split.json"
        completed = subprocess.run([
            sys.executable, "-m", "scripts.sedonadb.record_development_split",
            "--result", original, "--result", generated,
            "--selected-manifest", selected,
            "--human-decision-reference", "reviewed-protocol-2026-12-15",
            "--output", output,
        ], cwd=ROOT, text=True, capture_output=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stderr)
        value = json.loads(output.read_text())
        self.assertEqual("adaptive_same_api_bank_prior_r0",
                         value["evidence_relation"])
        self.assertEqual("adaptive_same_bank", value["causal_scope"])
        self.assertTrue(value["fresh_evaluation_required"])
        self.assertFalse(value["held_out_evidence_included"])
        self.assertEqual([bind(original), bind(generated)], value["results"])


if __name__ == "__main__":
    unittest.main()
