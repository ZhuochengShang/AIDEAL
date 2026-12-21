"""Extract private, unchanged Original and D1 entries for the SQL follow-up.

Run with the study controller's Python and --plan PATH --output PATH.
Only primary API names are used. No task examples, reference answers, outcomes,
provider credentials or model calls are needed for this step.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys


PLAN_SHA256 = "ac76c49551e396bb122f4de12fa466328515036694f0ec7eae5ebfd34b181383"
TARGETS = (
    "ST_Touches", "ST_Overlaps", "ST_IsSimple", "ST_Equals", "ST_NPoints",
    "ST_Dimension", "ST_Perimeter", "ST_LineLocatePoint", "ST_Centroid",
    "ST_LineInterpolatePoint", "ST_Translate", "ST_Intersection", "ST_Difference",
    "ST_ConvexHull", "ST_PointN", "ST_DWithin",
)
MODEL = dict(provider="google", model="gemini-3.1-flash-lite", max_output_tokens=8192)
CHAR_LIMIT = 18700


def checked(path, expected):
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Changed input: {path}")
    return data


def load(ref):
    return json.loads(checked(ref["path"], ref["sha256"]))


def extract(plan_path):
    plan = json.loads(checked(plan_path, PLAN_SHA256))
    original = load(plan["original_spec"])
    generated = load(plan["generated_spec"])
    bank = load(plan["selected_manifest"])
    ids = ["sql:" + target for target in TARGETS]
    if len(bank) != 217 or not set(ids).issubset(bank):
        raise ValueError("The follow-up must use the canonical SedonaDB API bank")
    for key in ("prepared_config", "original_document_manifest", "release",
                "release_binding", "release_binding_sha256", "model_contract"):
        if original[key] != generated[key]:
            raise ValueError(f"Unmatched study input: {key}")
    if original["api_ids"] != bank or generated["api_ids"] != bank:
        raise ValueError("Study API identities do not match the selected manifest")

    # Use the same relevant-document retrieval code as the original study.
    release = Path(original["release"])
    files = json.loads(checked(original["release_binding"],
                               original["release_binding_sha256"]))["files"]
    for name, digest in files.items():
        if name.startswith("vendor/aideal_engine/src/aideal/") and name.endswith(".py"):
            checked(release / name, digest)
    src = release / "vendor/aideal_engine/src"
    sys.path.insert(0, str(src))
    from aideal.config import load_config
    from aideal.doc_check_sources import _relevant_doc_inventory
    from aideal.readme_format import parse_readme

    prepared = original["prepared_config"]
    checked(prepared["path"], prepared["sha256"])
    cfg = load_config(prepared["path"])
    if (original["model_contract"] != dict(MODEL, roles=["audience", "fixer"])
            or any(vars(cfg.model_for_role(role)) != MODEL for role in ("audience", "fixer"))
            or cfg.comprehension["relevant_doc_chars"] != CHAR_LIMIT):
        raise ValueError("Unexpected model or documentation budget")
    manifest = original["original_document_manifest"]
    catalog = load(manifest)
    if (cfg.raw["files"]["original_doc_manifest"] != manifest["path"]
            or catalog["shared_document_ids"] != ["README.md"]
            or any(catalog["targets"][api]["status"] != "documented" for api in ids)):
        raise ValueError("Missing reviewed primary API page or shared README")
    readme = generated["generated_readme"]
    checked(readme["path"], readme["sha256"])
    cfg.llm_readme = Path(readme["path"])
    if {row.name for row in parse_readme(cfg.llm_readme)} != set(bank):
        raise ValueError("Missing or unexpected generated API entries")

    result = {}
    for label, source in (("Original", "original"), ("Generated", "aideal")):
        entries = _relevant_doc_inventory(cfg, source, ids)
        if ([row.name for row in entries] != ids or
                any(not row.body.strip() or len(row.body) > CHAR_LIMIT for row in entries)):
            raise ValueError(f"Invalid {label} documentation")
        result[label] = {row.name.removeprefix("sql:"): row.body for row in entries}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    extracted = extract(args.plan)
    raw = (json.dumps(extracted, ensure_ascii=False, indent=2) + "\n").encode()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("xb") as stream:
        stream.write(raw)
    print(json.dumps({
        "plan_sha256": PLAN_SHA256, "docs_sha256": hashlib.sha256(raw).hexdigest(),
        "max_characters": CHAR_LIMIT, "provider_calls": 0,
        "characters": {arm: {api: len(doc) for api, doc in rows.items()}
                       for arm, rows in extracted.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
