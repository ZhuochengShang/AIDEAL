#!/usr/bin/env python3
"""Build a new hash-bound qualified bank from an immutable source ledger.

This tool never edits the base bank or prior results. It applies an explicit
source-bound exclusion/receiver review, reruns qualified overload selection,
and writes a new self-contained input namespace. Optional compatibility
evidence proves which prior tasks may be reused when only task metadata changes.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "vendor/aideal_engine/src")]

from aideal.api_canonical_selection import (  # noqa: E402
    QUALIFIED_POLICY_VERSION,
    reviewed_selection_exclusion_ids,
    reviewed_selection_receiver_routes,
    select_canonical_implementations,
)


def digest_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def binding(path: Path) -> dict[str, object]:
    raw = path.read_bytes()
    return {"path": str(path), "sha256": digest_bytes(raw), "bytes": len(raw)}


def package_binding(path: Path, package_root: Path) -> dict[str, object]:
    """Bind an artifact by its portable path inside the reviewed bank."""
    path = path.resolve(strict=True)
    package_root = package_root.resolve(strict=True)
    if not path.is_relative_to(package_root):
        raise ValueError("Packaged artifact escapes reviewed bank: " + str(path))
    record = binding(path)
    record["path"] = str(path.relative_to(package_root))
    return record


def verified_runtime_binding(path: Path, compile_receipt: dict) -> dict[str, object]:
    """Bind the exact measured artifact used by the route compile/run proof."""
    path = path.resolve(strict=True)
    record = binding(path)
    declared = compile_receipt.get("runtime_artifact")
    if (not isinstance(declared, dict)
            or declared.get("sha256") != record["sha256"]
            or declared.get("name", path.name) != path.name):
        raise ValueError("Receiver proof and frozen runtime artifact differ")
    return record


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def manifest_ids(value) -> list[str]:
    if isinstance(value, list):
        result = value
    elif isinstance(value, dict) and isinstance(value.get("api_ids"), list):
        result = value["api_ids"]
    elif isinstance(value, dict) and isinstance(value.get("apis"), list):
        result = value["apis"]
    else:
        raise ValueError("Previous manifest must contain a list of API IDs")
    if not result or any(not isinstance(api, str) for api in result) or len(result) != len(set(result)):
        raise ValueError("Previous manifest API IDs must be unique nonempty strings")
    return result


def build(args) -> dict[str, object]:
    base = args.base_bank.resolve(strict=True)
    output = args.output.resolve()
    if output.exists():
        raise FileExistsError("Refusing to replace an existing bank namespace: " + str(output))

    inventory_path = base / "api_inventory.java.json"
    manifest_path = base / "api_manifest.java.json"
    ledger_path = base / "ledger.json"
    compiler_path = base / "compiler-inventory.json"
    inventory = read_json(inventory_path)
    manifest = read_json(manifest_path)
    ledger = read_json(ledger_path)
    review = read_json(args.review.resolve(strict=True))
    compile_receipt = read_json(args.compile_receipt.resolve(strict=True))
    runtime_binding = verified_runtime_binding(args.runtime_artifact, compile_receipt)

    if digest_bytes(ledger_path.read_bytes()) != inventory.get("source_inventory_sha256"):
        raise ValueError("Base ledger differs from its frozen inventory binding")
    if compile_receipt.get("status") != "passed":
        raise ValueError("Receiver-route compile receipt did not pass")
    compile_sha = digest_bytes(args.compile_receipt.read_bytes())
    declared_compile = review.get("receiver_route_compile_receipt", {})
    if declared_compile.get("sha256") != compile_sha:
        raise ValueError("Receiver review compile-receipt binding differs")
    proof = compile_receipt.get("proof_source", {})
    if digest_bytes(args.proof_source.read_bytes()) != proof.get("sha256"):
        raise ValueError("Receiver proof source differs from compile receipt")

    records = ledger.get("records", [])
    excluded = reviewed_selection_exclusion_ids(
        review, records, inventory["source_inventory_sha256"])
    routes = reviewed_selection_receiver_routes(
        review, records, inventory["source_inventory_sha256"])
    if any(route["compile_receipt_sha256"] != compile_sha for route in routes.values()):
        raise ValueError("A receiver route is not bound to the packaged compile receipt")
    language = inventory["language"].lower()
    candidates = [
        deepcopy(row) for row in records
        if row.get("language", "").lower() == language
        and row.get("inventory_status") == "candidate"
        and row["site_id"] not in excluded
    ]
    selection = select_canonical_implementations(
        candidates, policy_version=QUALIFIED_POLICY_VERSION)
    if selection["counts"].get("unresolved_sites"):
        raise ValueError("Reviewed bank still contains unresolved selection families")
    review_sha = digest_bytes(args.review.read_bytes())
    selection["selection_exclusions_sha256"] = review_sha
    winners = selection["winners"]
    winner_ids = [row["api_id"] for row in winners]
    winner_sites = {row["site_id"] for row in winners}
    if len(winner_ids) != args.expected_count or len(set(winner_ids)) != len(winner_ids):
        raise ValueError("Reviewed bank has an unexpected denominator")
    if set(routes) - winner_sites:
        raise ValueError("A retained receiver route does not identify a selected API")

    base_ids = manifest_ids(manifest)
    excluded_api_ids = {
        row["api_id"] for row in records if row["site_id"] in excluded
    }
    expected_ids = [api for api in base_ids if api not in excluded_api_ids]
    if winner_ids != expected_ids:
        raise ValueError("Reviewed selection adds, removes, or reorders an unexplained API")

    route_by_api = {
        row["api_id"]: routes[row["site_id"]]
        for row in winners if row["site_id"] in routes
    }
    changed_ids = [api for api in winner_ids if api in route_by_api]
    previous = read_json(args.previous_manifest.resolve(strict=True))
    previous_ids = manifest_ids(previous)
    if previous_ids != winner_ids:
        raise ValueError("Previous completed bank and reviewed bank do not have identical IDs and order")
    unchanged_ids = [api for api in winner_ids if api not in route_by_api]
    if len(unchanged_ids) + len(changed_ids) != len(winner_ids):
        raise RuntimeError("Compatibility accounting failed")

    output.mkdir(parents=True)
    inputs = output / "inputs"
    inputs.mkdir()
    shutil.copyfile(ledger_path, inputs / "ledger.json")
    shutil.copyfile(compiler_path, inputs / "compiler-inventory.json")
    shutil.copyfile(args.review, inputs / "selection-exclusions.json")
    shutil.copyfile(args.compile_receipt, inputs / "receiver-route-compile.json")
    shutil.copyfile(args.proof_source, inputs / args.proof_source.name)
    shutil.copyfile(args.previous_manifest, inputs / "previous-selected-manifest.json")
    write_json(inputs / "canonical-selection.json", selection)

    revised_inventory = deepcopy(inventory)
    revised_inventory.update(
        source_inventory="inputs/ledger.json",
        selection_exclusions="inputs/selection-exclusions.json",
        selection_exclusions_sha256=review_sha,
        canonical_selection="inputs/canonical-selection.json",
        canonical_selection_sha256=digest_bytes((inputs / "canonical-selection.json").read_bytes()),
        canonical_declaration_ids=[row["site_id"] for row in winners],
        api_ids=winner_ids,
    )
    write_json(output / "api_inventory.java.json", revised_inventory)
    revised_manifest = {
        "schema": 2,
        "identity_mode": "qualified",
        "apis": winner_ids,
        "api_names": {api: manifest["api_names"][api] for api in winner_ids},
        "consumer_receiver_routes": route_by_api,
    }
    write_json(output / "api_manifest.java.json", revised_manifest)

    previous_reviewed = deepcopy(previous)
    previous_targets = previous_reviewed.get("targets")
    if not isinstance(previous_targets, list):
        raise ValueError("Previous reviewed manifest must contain target records")
    seen_targets = set()
    for target in previous_targets:
        api_id = target.get("api_id") if isinstance(target, dict) else None
        if api_id not in winner_ids or api_id in seen_targets:
            raise ValueError("Previous reviewed target records differ from selected IDs")
        seen_targets.add(api_id)
        if api_id in route_by_api:
            target["consumer_receiver_route"] = route_by_api[api_id]
    if seen_targets != set(winner_ids):
        raise ValueError("Previous reviewed target records are incomplete")
    previous_reviewed["consumer_receiver_route_count"] = len(route_by_api)
    previous_reviewed["receiver_route_compile_receipt_sha256"] = compile_sha
    write_json(output / "reviewed_manifest.json", previous_reviewed)

    compatibility = {
        "schema": "aideal.task-metadata-compatibility/v1",
        "previous_bank": package_binding(
            inputs / "previous-selected-manifest.json", output),
        "same_api_ids": True,
        "same_api_order": True,
        "selected_count": len(winner_ids),
        "changed_task_count": len(changed_ids),
        "changed_task_ids": changed_ids,
        "unchanged_task_count": len(unchanged_ids),
        "unchanged_task_ids_sha256": digest_bytes(("\n".join(unchanged_ids) + "\n").encode()),
        "reuse_policy": (
            "Reuse only rows whose API ID and frozen task metadata are unchanged. "
            "Rerun every changed receiver-route task independently in Original and D1."
        ),
        "reuse_requires": [
            "same condition and selected API order",
            "same source, document, fixture, runtime, model, prompt, and repair policy hashes",
            "same requested-target declaration and delivered retry context for the imported task",
            "verified predecessor STABLE bindings and a terminal non-provider-pending outcome",
        ],
    }
    write_json(output / "COMPATIBILITY.json", compatibility)
    bank_receipt = {
        "schema": "aideal.reviewed-qualified-bank/v1",
        "library": "thumbnailator",
        "namespace": output.name,
        "selected_count": len(winner_ids),
        "excluded_count": len(excluded),
        "receiver_route_count": len(routes),
        "base": {
            "inventory": binding(inventory_path),
            "manifest": binding(manifest_path),
            "ledger": binding(ledger_path),
        },
        "receiver_route_proof": {
            "compile_receipt": package_binding(
                inputs / "receiver-route-compile.json", output),
            "proof_source": package_binding(inputs / args.proof_source.name, output),
            "runtime_artifact": runtime_binding,
            "compile_exit_code": compile_receipt["compile"]["exit_code"],
            "execute_exit_code": compile_receipt["execute"]["exit_code"],
        },
        "artifacts": {
            str(path.relative_to(output)): package_binding(path, output)
            for path in sorted(output.rglob("*")) if path.is_file()
        },
        "paid_provider_calls": 0,
        "status": "offline_validated",
    }
    write_json(output / "BANK_RECEIPT.json", bank_receipt)
    return bank_receipt


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-bank", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--compile-receipt", type=Path, required=True)
    parser.add_argument("--proof-source", type=Path, required=True)
    parser.add_argument("--runtime-artifact", type=Path, required=True)
    parser.add_argument("--previous-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--expected-count", type=int, required=True)
    return parser.parse_args()


if __name__ == "__main__":
    print(json.dumps(build(parse_args()), indent=2, sort_keys=True))
