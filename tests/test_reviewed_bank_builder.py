from __future__ import annotations

import importlib.util
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "reviewed_bank_builder", ROOT / "scripts/build_reviewed_qualified_bank.py")
BUILDER = importlib.util.module_from_spec(SPEC)
assert SPEC.loader
SPEC.loader.exec_module(BUILDER)


class ReviewedBankBuilderRuntimeProofTests(unittest.TestCase):
    def test_exact_runtime_artifact_is_bound(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "library.jar"
            artifact.write_bytes(b"measured runtime")
            receipt = {"runtime_artifact": {
                "name": artifact.name,
                "sha256": BUILDER.digest_bytes(artifact.read_bytes()),
            }}
            record = BUILDER.verified_runtime_binding(artifact, receipt)
            self.assertEqual(receipt["runtime_artifact"]["sha256"], record["sha256"])
            self.assertEqual(len(b"measured runtime"), record["bytes"])

    def test_different_runtime_artifact_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            artifact = Path(directory) / "library.jar"
            artifact.write_bytes(b"measured runtime")
            receipt = {"runtime_artifact": {
                "name": artifact.name,
                "sha256": BUILDER.digest_bytes(b"different jar"),
            }}
            with self.assertRaisesRegex(ValueError, "frozen runtime artifact differ"):
                BUILDER.verified_runtime_binding(artifact, receipt)

    def test_small_bank_preserves_order_and_changes_only_routed_target(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            base = root / "base"
            base.mkdir()
            runtime = root / "library.jar"
            runtime.write_bytes(b"exact measured runtime")
            proof = root / "ReceiverProof.java"
            proof.write_text("final class ReceiverProof {}\n")

            records = []
            for index, name in enumerate(("a", "b", "c"), 1):
                site = f"site-{name}"
                qualified = f"pkg.Owner.{name}"
                source_hash = hashlib.sha256(f"source-{name}".encode()).hexdigest()
                origin = {"status": "library_defined", "site_id": site,
                          "qualified_name": qualified, "file_sha256": source_hash}
                origin["ownership_sha256"] = hashlib.sha256(json.dumps(
                    origin, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
                records.append({
                    "site_id": site, "language": "Java", "name": name,
                    "owner": "pkg.Owner", "qualified_name": qualified,
                    "api_id": "java:" + qualified, "path": f"pkg/{name}.java",
                    "line": index, "parameter_count": 0, "params": [],
                    "scope": "production", "callable": True, "synthetic": False,
                    "is_abstract": False, "body_presence": "present",
                    "declared_visibility": "public", "public_owner_chain": True,
                    "inventory_status": "candidate",
                    "body_classification": {"category": "implementation"},
                    "source_sha256": source_hash,
                    "source_span_sha256": hashlib.sha256(
                        f"span-{name}".encode()).hexdigest(),
                    "api_origin": origin,
                })
            ledger = {"records": records}
            BUILDER.write_json(base / "ledger.json", ledger)
            ledger_sha = BUILDER.digest_bytes((base / "ledger.json").read_bytes())
            ids = [row["api_id"] for row in records]
            BUILDER.write_json(base / "api_inventory.java.json", {
                "language": "Java", "source_inventory_sha256": ledger_sha,
                "source_commit": "commit", "source_tree": "tree",
                "source_version": "fixture",
            })
            BUILDER.write_json(base / "api_manifest.java.json", {
                "api_ids": ids, "api_names": {api: api.rsplit(".", 1)[-1] for api in ids}})
            BUILDER.write_json(base / "compiler-inventory.json", {"fixture": True})

            compile_receipt = {
                "status": "passed",
                "proof_source": {"sha256": BUILDER.digest_bytes(proof.read_bytes())},
                "runtime_artifact": {"name": runtime.name,
                    "sha256": BUILDER.digest_bytes(runtime.read_bytes())},
                "compile": {"exit_code": 0}, "execute": {"exit_code": 0},
            }
            compile_path = root / "compile.json"
            BUILDER.write_json(compile_path, compile_receipt)
            compile_sha = BUILDER.digest_bytes(compile_path.read_bytes())
            routed = records[1]
            review = {
                "schema": "source_bound_selection_exclusions/v1",
                "review_version": "fixture-v1",
                "source_inventory_sha256": ledger_sha,
                "receiver_route_compile_receipt": {
                    "path": compile_path.name, "sha256": compile_sha},
                "records": [],
                "retained_receiver_routes": [{
                    "site_id": routed["site_id"],
                    "source_sha256": routed["source_sha256"],
                    "source_span_sha256": routed["source_span_sha256"],
                    "receiver_route": {
                        "kind": "public_constructor", "receiver_type": "pkg.Owner",
                        "expression": "new pkg.Owner()",
                        "invocation": "new pkg.Owner().b()",
                        "evidence": "Fixture route compiled.",
                        "compile_verified": True,
                        "compile_receipt_sha256": compile_sha,
                    },
                }],
            }
            review_path = root / "review.json"
            BUILDER.write_json(review_path, review)
            previous = root / "previous.json"
            BUILDER.write_json(previous, {"api_ids": ids, "targets": [
                {"api_id": api, "site_id": row["site_id"]}
                for api, row in zip(ids, records)]})
            output = root / "output"
            receipt = BUILDER.build(SimpleNamespace(
                base_bank=base, review=review_path,
                compile_receipt=compile_path, proof_source=proof,
                runtime_artifact=runtime, previous_manifest=previous,
                output=output, expected_count=3))
            compatibility = BUILDER.read_json(output / "COMPATIBILITY.json")
            self.assertEqual(ids, BUILDER.read_json(output / "api_manifest.java.json")["apis"])
            self.assertEqual(1, compatibility["changed_task_count"])
            self.assertEqual(2, compatibility["unchanged_task_count"])
            self.assertEqual(
                "inputs/previous-selected-manifest.json",
                compatibility["previous_bank"]["path"],
            )
            self.assertEqual(
                "inputs/receiver-route-compile.json",
                receipt["receiver_route_proof"]["compile_receipt"]["path"],
            )
            self.assertEqual(
                "inputs/ReceiverProof.java",
                receipt["receiver_route_proof"]["proof_source"]["path"],
            )
            self.assertTrue(all(not Path(record["path"]).is_absolute()
                                for record in receipt["artifacts"].values()))
            runtime_record = receipt["receiver_route_proof"]["runtime_artifact"]
            self.assertEqual(BUILDER.digest_bytes(runtime.read_bytes()),
                             runtime_record["sha256"])
            self.assertEqual(runtime.stat().st_size, runtime_record["bytes"])
            self.assertEqual(runtime.resolve(), Path(runtime_record["path"]))


if __name__ == "__main__":
    unittest.main()
