#!/usr/bin/env python3
"""Derive matched SedonaDB Original/D1 base specs for treatment evaluation.

The completed matched-repair specs contain condition-specific references to
their earlier completion records.  Those references are provenance, not an
execution setting or audience resource, but their unequal lists correctly make
the strict treatment freezer reject the pair.  This helper verifies every
reference and replaces the two lists with their exact union.  No prompt,
runtime, model, API, fixture, document, or output setting is otherwise changed.
"""
from __future__ import annotations

from argparse import ArgumentParser
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path

from scripts.sedonadb.freeze_treatment_conditions import (
    selected_ids,
    verify_artifact_binding,
    verify_matched_base_specs,
)


SCHEMA = "aideal.sedonadb_matched_base_derivation.v1"
EXPECTED_CONDITION_DIFFERENCES = {
    "condition", "document_bindings", "generated_readme", "output",
    "reference_bindings",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(path: Path) -> dict[str, str]:
    path = path.resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Bound input must be a regular file: " + str(path))
    return {"path": str(path), "sha256": sha(path)}


def load(path: Path):
    return json.loads(path.read_text())


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def json_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()


def verify_binding(value: object) -> dict[str, str]:
    if not isinstance(value, dict) or set(value) != {"path", "sha256"}:
        raise ValueError("Expected one exact file binding")
    path = Path(value["path"]).resolve(strict=True)
    if not path.is_file() or path.is_symlink() or sha(path) != value["sha256"]:
        raise ValueError("Reference binding is missing or changed: " + str(path))
    return value


def verified_references(spec: dict) -> list[dict[str, str]]:
    refs = spec.get("reference_bindings")
    if not isinstance(refs, list) or not refs:
        raise ValueError("Each source spec needs nonempty reference_bindings")
    observed: dict[str, str] = {}
    for ref in refs:
        verify_binding(ref)
        previous = observed.setdefault(ref["path"], ref["sha256"])
        if previous != ref["sha256"]:
            raise ValueError("One path has conflicting reference hashes")
    return refs


def verify_document_assignments(original: dict, generated: dict) -> None:
    original_docs = original.get("document_bindings")
    generated_docs = generated.get("document_bindings")
    generated_readme = generated.get("generated_readme")
    if (not isinstance(original_docs, list) or not original_docs
            or not isinstance(generated_docs, list)
            or not isinstance(generated_readme, dict)):
        raise ValueError("Original/D1 document bindings are incomplete")
    for ref in [*original_docs, *generated_docs, generated_readme]:
        verify_binding(ref)
    if (not all(ref in generated_docs for ref in original_docs)
            or generated_readme not in generated_docs):
        raise ValueError("D1 must retain Original documents and bind its generated README")


def verified_split(path: Path, selected_ref: dict[str, str]) -> dict:
    value = load(path)
    if (not isinstance(value, dict)
            or value.get("schema") != "aideal.sedonadb_development_split.v1"
            or value.get("status") != "reviewed"
            or value.get("evidence_relation") != "adaptive_same_api_bank_prior_r0"
            or value.get("causal_scope") != "adaptive_same_bank"
            or value.get("fresh_evaluation_required") is not True
            or value.get("held_out_evidence_included") is not False
            or not isinstance(value.get("selected_manifest"), dict)
            or value["selected_manifest"].get("sha256") != selected_ref["sha256"]
            or not isinstance(value.get("results"), list)
            or len(value["results"]) != 2
            or value.get("sha256") != json_digest(
                {key: item for key, item in value.items() if key != "sha256"})):
        raise ValueError("Changed or unsupported SedonaDB development split")
    # Workflow receipts can include the file size alongside the content hash.
    verify_artifact_binding(value["selected_manifest"])
    if (selected_ids(Path(value["selected_manifest"]["path"]))
            != selected_ids(Path(selected_ref["path"]))):
        raise ValueError("Development split and source specs use different API banks")
    for ref in value["results"]:
        verify_artifact_binding(ref)
    return value


def differing_fields(left: dict, right: dict) -> set[str]:
    return {key for key in set(left) | set(right) if left.get(key) != right.get(key)}


def derive(original_path: Path, generated_path: Path, split_path: Path,
           output: Path) -> dict:
    """Write a new, receipt-bound pair without weakening the freeze checker."""
    original_path = original_path.resolve(strict=True)
    generated_path = generated_path.resolve(strict=True)
    split_path = split_path.resolve(strict=True)
    output = output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new matched-base output directory")
    original, generated = load(original_path), load(generated_path)
    for value in (original, generated):
        if (not isinstance(value, dict) or value.get("schema") != 1
                or value.get("library") != "sedonadb"
                or value.get("trials") != 1
                or value.get("mode", "live") != "live"):
            raise ValueError("Expected live one-trial SedonaDB source specs")
    if (original.get("condition") != "original"
            or generated.get("condition") != "generated_readme"
            or original.get("generated_readme") is not None
            or not generated.get("generated_readme")):
        raise ValueError("Source specs do not encode Original and generated D1")
    verify_document_assignments(original, generated)
    differences = differing_fields(original, generated)
    if differences != EXPECTED_CONDITION_DIFFERENCES:
        raise ValueError(
            "Unexpected Original/D1 differences: "
            + ", ".join(sorted(differences - EXPECTED_CONDITION_DIFFERENCES)))
    ids = original.get("api_ids")
    if ids != generated.get("api_ids") or not isinstance(ids, list):
        raise ValueError("Original/D1 source specs do not share one API bank")
    selected_ref = original.get("api_manifest")
    if selected_ref != generated.get("api_manifest"):
        raise ValueError("Original/D1 source specs bind different API manifests")
    verify_binding(selected_ref)
    if ids != selected_ids(Path(selected_ref["path"])):
        raise ValueError("Source specs differ from their bound 217-target manifest")
    split = verified_split(split_path, selected_ref)
    references = verified_references(original) + verified_references(generated)
    by_path: dict[str, dict[str, str]] = {}
    for ref in references:
        previous = by_path.setdefault(ref["path"], ref)
        if previous["sha256"] != ref["sha256"]:
            raise ValueError("Original/D1 provenance disagrees for " + ref["path"])
    common_references = [by_path[path] for path in sorted(by_path)]
    sources = {"original": bind(original_path), "generated_d1": bind(generated_path)}
    derivation_inputs = {
        "schema": SCHEMA,
        "source_specs": sources,
        "development_split": bind(split_path),
        "normalized_field": "reference_bindings",
        "normalization": "verified_exact_union",
        "execution_fields_changed": False,
        "audience_resources_changed": False,
        "prior_results_exposed_to_audience": False,
    }
    matched = {}
    for name, source in (("original", original), ("generated_d1", generated)):
        value = deepcopy(source)
        value["reference_bindings"] = deepcopy(common_references)
        value["base_spec_derivation"] = deepcopy(derivation_inputs)
        matched[name] = value
    verify_matched_base_specs(matched["original"], matched["generated_d1"])
    output.mkdir(parents=True)
    paths = {name: output / f"{name}.json" for name in matched}
    for name, path in paths.items():
        atomic_json(path, matched[name])
    receipt = {
        "schema": SCHEMA,
        "status": "matched",
        **derivation_inputs,
        "selected_manifest": selected_ref,
        "api_count": len(ids),
        "verified_reference_count": len(common_references),
        "source_differences": sorted(differences),
        "outputs": {name: bind(path) for name, path in paths.items()},
        "fresh_evaluation_required": split["fresh_evaluation_required"],
        "provider_calls": 0,
        "evaluation_trials": 0,
    }
    receipt["sha256"] = json_digest(receipt)
    atomic_json(output / "DERIVATION.json", receipt)
    print(json.dumps({
        "status": receipt["status"], "api_count": receipt["api_count"],
        "reference_count": receipt["verified_reference_count"],
        "receipt": str(output / "DERIVATION.json"),
    }, indent=2, sort_keys=True))
    return receipt


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--original-spec", type=Path, required=True)
    parser.add_argument("--generated-spec", type=Path, required=True)
    parser.add_argument("--development-split", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    derive(args.original_spec, args.generated_spec, args.development_split, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
