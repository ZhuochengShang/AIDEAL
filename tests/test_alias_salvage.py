import hashlib
import json
from pathlib import Path

import pytest

from workflow.alias_salvage import (
    RECEIPT_SCHEMA,
    REQUIRED_CHECKS,
    _python_delegate,
    _scala_delegate,
    salvage_aliases,
)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n")
    return path


def binding(path):
    data = path.read_bytes()
    return {"path": str(path.resolve()), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def fixture(tmp_path, *, signature="def target(value)", source=None):
    source = source or "from package.module import target as _target\n\ndef clearer(value):\n    return _target(value)\n"
    ledger = write_json(tmp_path / "ledger.json", {
        "source_snapshot": {"commit": "a" * 40},
        "records": [{
            "api_id": "python:package.module.target", "site_id": "site:1",
            "inventory_status": "candidate", "defining_owner": "package.module",
            "name": "target", "signature": signature,
            "preferred_public_path": "package.module.target",
            "public_access_paths": ["package.module.target"],
        }],
    })
    selected = write_json(tmp_path / "selected.json", ["python:package.module.target"])
    winners = write_json(tmp_path / "winners.json", {"winner_site_ids": ["site:1"]})
    batch = tmp_path / "proposals" / "batch-0001"
    alias_source = batch / "alias_source.py"
    alias_source.parent.mkdir(parents=True)
    alias_source.write_text(source)
    interface = batch / "ALIASES.md"
    interface.write_text("# clearer\n")
    preview = {
        "preview_sha256": "preview-1",
        "context": {"apis": [{
            "api_id": "python:package.module.target", "defining_owner": "package.module",
            "signature": "def target(value)",
        }]},
    }
    write_json(batch / "preview.json", preview)
    proposal = {
        "status": "proposed_unvalidated", "baseline_revision": "a" * 40,
        "preview_sha256": "preview-1",
        "artifacts": {
            "alias": {**binding(alias_source), "target": "package/aideal_aliases.py"},
            "alias_interface": binding(interface),
        },
        "aliases": [{"alias_id": "alias-1", "name": "clearer",
                     "target_function": "python:package.module.target"}],
    }
    proposal_path = write_json(batch / "proposal.json", proposal)
    return ledger, selected, winners, proposal_path, alias_source


def run(tmp_path, **overrides):
    ledger, selected, winners, proposal, source = fixture(
        tmp_path, signature=overrides.pop("signature", "def target(value)"),
        source=overrides.pop("source", None))
    values = dict(
        library="example", language="Python", proposals_root=proposal.parent.parent,
        ledger_path=ledger, selected_path=selected, selection_records_path=winners,
        receipts_root=tmp_path / "receipts", output=tmp_path / "out",
    )
    values.update(overrides)
    return salvage_aliases(**values), proposal, source, ledger, selected


def test_proposal_only_is_rejected(tmp_path):
    result, *_ = run(tmp_path)
    assert result["status"] == "no_validated_aliases"
    assert result["counts"]["accepted_aliases"] == 0
    assert result["reason_counts"]["missing_executable_validation_receipt"] == 1
    assert not (tmp_path / "out" / "TREATMENT_MANIFEST.json").exists()


def test_signature_drift_is_rejected_before_receipts(tmp_path):
    result, *_ = run(tmp_path, signature="def target(value, extra=None)")
    assert result["counts"]["accepted_aliases"] == 0
    assert result["reason_counts"]["target_signature_changed"] == 1


def test_indirect_wrapper_is_rejected(tmp_path):
    result, *_ = run(
        tmp_path,
        source=("from package.module import target as _target\n\n"
                "def clearer(value):\n    cleaned = str(value)\n    return _target(cleaned)\n"),
    )
    assert result["reason_counts"]["wrapper_not_single_return_call"] == 1


def test_hash_bound_full_receipt_admits_and_packages(tmp_path):
    ledger, selected, winners, proposal, source = fixture(tmp_path)
    receipts = tmp_path / "receipts"
    receipts.mkdir()
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    checks = {}
    for name in REQUIRED_CHECKS:
        path = evidence / f"{name}.json"
        write_json(path, {"check": name, "status": "passed"})
        checks[name] = {"status": "passed", "evidence": binding(path)}
    receipt = {
        "schema": RECEIPT_SCHEMA, "status": "passed",
        "proposal_sha256": binding(proposal)["sha256"],
        "source_artifact_sha256": binding(source)["sha256"],
        "selected_manifest_sha256": binding(selected)["sha256"],
        "ledger_sha256": binding(ledger)["sha256"],
        "covered_alias_ids": ["alias-1"], "checks": checks,
    }
    write_json(receipts / f"{binding(proposal)['sha256']}.json", receipt)
    result = salvage_aliases(
        library="example", language="Python", proposals_root=proposal.parent.parent,
        ledger_path=ledger, selected_path=selected, selection_records_path=winners,
        receipts_root=receipts, output=tmp_path / "out")
    assert result["status"] == "validated_treatment_available"
    assert result["counts"]["accepted_aliases"] == 1
    manifest = json.loads((tmp_path / "out" / "TREATMENT_MANIFEST.json").read_text())
    assert manifest["status"] == "validated_installable"
    assert manifest["artifacts"][0]["sha256"] == binding(source)["sha256"]
    assert manifest["artifacts"][0]["path"] == "treatment/alias_0001.py"
    assert (tmp_path / "out" / manifest["artifacts"][0]["path"]).exists()


def test_directory_receipt_shape_is_accepted(tmp_path):
    ledger, selected, winners, proposal, source = fixture(tmp_path)
    receipt_dir = tmp_path / "receipts" / binding(proposal)["sha256"]
    evidence = receipt_dir / "evidence"
    checks = {}
    for name in REQUIRED_CHECKS:
        path = write_json(evidence / f"{name}.json", {"check": name, "status": "passed"})
        checks[name] = {"status": "passed", "evidence": {
            **binding(path), "path": f"evidence/{name}.json"}}
    write_json(receipt_dir / "RECEIPT.json", {
        "schema": RECEIPT_SCHEMA, "status": "passed",
        "proposal_sha256": binding(proposal)["sha256"],
        "source_artifact_sha256": binding(source)["sha256"],
        "selected_manifest_sha256": binding(selected)["sha256"],
        "ledger_sha256": binding(ledger)["sha256"],
        "covered_alias_ids": ["alias-1"], "checks": checks,
    })
    result = salvage_aliases(
        library="example", language="Python", proposals_root=proposal.parent.parent,
        ledger_path=ledger, selected_path=selected, selection_records_path=winners,
        receipts_root=tmp_path / "receipts", output=tmp_path / "out")
    assert result["counts"]["accepted_aliases"] == 1


def test_output_is_immutable(tmp_path):
    (tmp_path / "out").mkdir()
    ledger, selected, winners, proposal, _ = fixture(tmp_path)
    with pytest.raises(FileExistsError):
        salvage_aliases(
            library="example", language="Python", proposals_root=proposal.parent.parent,
            ledger_path=ledger, selected_path=selected, selection_records_path=winners,
            receipts_root=tmp_path / "receipts", output=tmp_path / "out")


def test_varargs_forwarding_and_exact_class_attachment_are_direct():
    target = {
        "api_id": "python:package.Owner.target", "defining_owner": "package.Owner",
        "name": "target", "preferred_public_path": "package.Owner.target",
    }
    forwarded = ("from package import Owner as _Owner\n\n"
                 "def clearer(*args, **kwargs):\n    return _Owner(*args, **kwargs)\n")
    constructor = {**target, "api_id": "python:package.Owner", "name": "Owner",
                   "preferred_public_path": "package.Owner"}
    assert _python_delegate(forwarded, "clearer", constructor)[0]
    attached = ("from package import Owner\n\n"
                "def clearer(self, value):\n    return self.target(value)\n\n"
                "Owner.clearer = clearer\n")
    assert _python_delegate(attached, "clearer", target)[0]


def test_scala_single_expression_block_is_direct():
    source = ("object Aliases {\n"
              "  def clearer(tile: ITile, i: Int): Boolean = {\n"
              "    tile.isDefined(i)\n"
              "  }\n}\n")
    target = {"api_id": "scala:package.ITile.isDefined", "defining_owner": "package.ITile",
              "name": "isDefined"}
    assert _scala_delegate(source, "clearer", target)[0]
