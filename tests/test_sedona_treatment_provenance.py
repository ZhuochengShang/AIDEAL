import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from workflow.ablation import bind


ROOT = Path(__file__).resolve().parents[1]


class SedonaTreatmentProvenanceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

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
