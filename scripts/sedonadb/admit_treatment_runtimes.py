#!/usr/bin/env python3
"""Admit validated SedonaDB A/H/combined runtimes for condition freezing.

Admission replays the alias and native-hint validation receipts, verifies the
isolated wheel trees and their hash-checking commands, then emits the exact
``RUNTIMES.json`` contract consumed by ``freeze_treatment_conditions.py``.
It does not call a model or execute an evaluation target.
"""
from __future__ import annotations

from argparse import ArgumentParser
import json
import os
from pathlib import Path

from workflow.ablation import digest, load, verify_artifact
from workflow.source_hint_controls import verify_source_hint_controls
from scripts.sedonadb.build_treatment_runtimes import bind, sha, tree_digest
from scripts.sedonadb.freeze_treatment_conditions import SCHEMA, selected_ids
from scripts.sedonadb.validate_alias_runtimes import open_build


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def same_ref(left: dict, right: dict) -> bool:
    return all(left.get(key) == right.get(key) for key in ("path", "sha256"))


def verify_ref(ref: dict) -> None:
    path = Path(ref.get("path", ""))
    if not path.is_file() or sha(path) != ref.get("sha256"):
        raise ValueError("Admission artifact is missing or changed")


def open_alias_validation(path: Path, build_path: Path, aliases: int) -> dict:
    value = load(path.resolve(strict=True))
    if (value.get("schema") != "aideal.sedonadb_alias_runtime_validation.v1"
            or value.get("status") != "validated"
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not same_ref(value.get("build", {}), bind(build_path))
            or len(value.get("checks", [])) != 2 * aliases
            or not all(row.get("valid") for row in value["checks"])):
        raise ValueError("Alias-only and combined alias controls are not validated")
    for execution in value.get("executions", {}).values():
        for ref in execution.values():
            verify_ref(ref)
    return value


def open_hint_validation(path: Path, proposal_path: Path, build: dict,
                         baseline_name: str, candidate_name: str) -> dict:
    proposal = verify_source_hint_controls(path.resolve(strict=True))
    value = load(path)
    if not same_ref(value.get("proposal", {}), bind(proposal_path)):
        raise ValueError("Hint validation belongs to another proposal")
    plan = load(value["plan"]["path"])
    contexts = {row["checker_context"]["path"] for row in plan["controls"].values()}
    if len(contexts) != 1:
        raise ValueError("Hint controls do not use one frozen runtime context")
    context = load(contexts.pop())
    expected = {
        "baseline": build["runtimes"][baseline_name],
        "candidate": build["runtimes"][candidate_name],
    }
    for role, runtime in expected.items():
        saved = context.get("runtimes", {}).get(role, {})
        if (saved.get("site_packages") != runtime["site_packages"]
                or saved.get("tree_sha256") != runtime["site_packages_tree_sha256"]
                or tree_digest(Path(runtime["site_packages"]))
                != runtime["site_packages_tree_sha256"]):
            raise ValueError("Hint controls ran against a different wheel tree")
    if proposal.get("sha256") != build["hint_treatment_sha256"]:
        raise ValueError("Validated hints differ from the built hint treatment")
    return value


def unique_refs(refs: list[dict]) -> list[dict]:
    result = {}
    for ref in refs:
        exact = {key: ref[key] for key in ("path", "sha256")}
        verify_ref(exact)
        result[exact["path"]] = exact
    return list(result.values())


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, required=True)
    parser.add_argument("--selected-manifest", type=Path, required=True)
    parser.add_argument("--alias-candidate", type=Path, required=True)
    parser.add_argument("--hint-proposal", type=Path, required=True)
    parser.add_argument("--alias-validation", type=Path, required=True)
    parser.add_argument("--hint-validation", type=Path, required=True)
    parser.add_argument("--combined-hint-validation", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new SedonaDB runtime-admission directory")
    build_path = args.build.resolve(strict=True)
    build = open_build(build_path)
    selected_path = args.selected_manifest.resolve(strict=True)
    ids = selected_ids(selected_path)
    alias_path = args.alias_candidate.resolve(strict=True)
    hint_path = args.hint_proposal.resolve(strict=True)
    aliases = load(alias_path)
    hints = load(hint_path)
    if (aliases.get("sha256") != build["alias_treatment_sha256"]
            or hints.get("sha256") != build["hint_treatment_sha256"]
            or not aliases.get("aliases") or not hints.get("hints")):
        raise ValueError("Built treatment identities differ from admission inputs")
    alias_validation = open_alias_validation(
        args.alias_validation, build_path, len(aliases["aliases"]))
    hint_validation = open_hint_validation(
        args.hint_validation, hint_path, build, "baseline", "hint")
    combined_validation = open_hint_validation(
        args.combined_hint_validation, hint_path, build, "alias", "combined")
    output.mkdir(parents=True)
    aggregate_alias = {
        "schema": "aideal.sedonadb_alias_admission.v1", "status": "validated",
        "build": bind(build_path), "candidate": bind(alias_path),
        "validation": bind(args.alias_validation),
        "checks": len(alias_validation["checks"]),
        "provider_calls": 0, "evaluation_trials": 0,
    }
    aggregate_alias["sha256"] = digest(aggregate_alias)
    atomic_json(output / "ALIAS_VALIDATION.json", aggregate_alias)
    aggregate_hint = {
        "schema": "aideal.sedonadb_hint_admission.v1", "status": "validated",
        "build": bind(build_path), "proposal": bind(hint_path),
        "hint_only_validation": bind(args.hint_validation),
        "combined_validation": bind(args.combined_hint_validation),
        "checks": len(hint_validation["checks"]) + len(combined_validation["checks"]),
        "provider_calls": 0, "evaluation_trials": 0,
    }
    aggregate_hint["sha256"] = digest(aggregate_hint)
    atomic_json(output / "HINT_VALIDATION.json", aggregate_hint)

    build_inputs = load(build["inputs"]["path"])
    common = [
        bind(build_path), bind(selected_path), bind(build_inputs["runtime_helper"]["path"]),
        bind(build_inputs["runtime_launcher"]["path"]),
    ]
    alias_files = [bind(build["alias_map"]["path"]),
                   bind(build["alias_interfaces"]["path"]), bind(alias_path),
                   bind(output / "ALIAS_VALIDATION.json")]
    hint_files = [bind(hint_path), bind(output / "HINT_VALIDATION.json")]
    runtime_receipts = {}
    for name, aliases_installed, hints_installed in (
            ("alias", True, False), ("hint", False, True),
            ("combined", True, True)):
        built = build["runtimes"][name]
        if tree_digest(Path(built["site_packages"])) != built["site_packages_tree_sha256"]:
            raise ValueError("Admitted SedonaDB wheel tree changed")
        receipt = {
            "schema": "aideal.sedonadb_treatment_runtime.v1", "status": "verified",
            "kind": name, "source_revision": build["source_revision"],
            "wheel": built["wheel"], "extension": built["extension"],
            "preflight": built["preflight"],
            "site_packages": built["site_packages"],
            "site_packages_tree_sha256": built["site_packages_tree_sha256"],
            "alias_validation": (bind(output / "ALIAS_VALIDATION.json")
                                 if aliases_installed else None),
            "hint_validation": (bind(output / "HINT_VALIDATION.json")
                                if hints_installed else None),
            "provider_calls": 0, "evaluation_trials": 0,
        }
        receipt["sha256"] = digest(receipt)
        path = output / f"RUNTIME_{name.upper()}.json"
        atomic_json(path, receipt)
        runtime_receipts[name] = bind(path)

    runtime_rows = {}
    messages = [row["emitted_message"] for row in hints["hints"]]
    for name, aliases_installed, hints_installed in (
            ("alias", True, False), ("hint", False, True),
            ("combined", True, True)):
        built = build["runtimes"][name]
        files = [*common, built["wheel"], built["extension"], built["preflight"],
                 runtime_receipts[name],
                 *(alias_files if aliases_installed else []),
                 *(hint_files if hints_installed else [])]
        runtime = {
            "status": "verified", "command": build["commands"][name],
            "files": unique_refs(files), "receipt": runtime_receipts[name],
            "aliases_installed": aliases_installed,
            "native_hints_installed": hints_installed,
            "alias_treatment_sha256": build["alias_treatment_sha256"],
            "hint_treatment_sha256": build["hint_treatment_sha256"],
        }
        if hints_installed:
            runtime.update(native_hint_format="single-line-exception",
                           native_hint_messages=messages)
        runtime_rows[name] = runtime
    manifest = {
        "schema": SCHEMA, "status": "validated",
        "source_revision": build["source_revision"],
        "selected_manifest_sha256": sha(selected_path),
        "alias_interfaces": bind(build["alias_interfaces"]["path"]),
        "alias_map": bind(build["alias_map"]["path"]),
        "alias_treatment": bind(alias_path),
        "hint_validation": bind(output / "HINT_VALIDATION.json"),
        "alias_treatment_sha256": build["alias_treatment_sha256"],
        "hint_treatment_sha256": build["hint_treatment_sha256"],
        "runtimes": runtime_rows,
    }
    atomic_json(output / "RUNTIMES.json", manifest)
    # Replay the exact consumer validator before publishing admission.
    from scripts.sedonadb.freeze_treatment_conditions import validated_runtimes
    validated_runtimes(output / "RUNTIMES.json", ids, sha(selected_path))
    print(json.dumps({"status": "validated", "runtimes": bind(output / "RUNTIMES.json")},
                     indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
