#!/usr/bin/env python3
"""Build isolated SedonaDB baseline and the available treatment runtimes.

This is a development-stage builder.  It never calls an LLM and never starts an
evaluation trial.  It verifies the exact source revision and candidate records,
creates detached source worktrees, applies only the recorded source bytes, builds
one wheel per available variant, and runs the normal SedonaDB preflight in
isolated ``site-packages`` trees.  Alias and hint candidates are independent:
an empty/rejected factor does not block admission of the other factor, and the
combined runtime exists only when both candidates exist.  The resulting receipt
remains ``built_unvalidated``: alias equivalence and the four paired hint controls
are separate admission gates.

Use a new output directory for each attempt.  A failed or interrupted attempt is
kept as evidence instead of being overwritten.
"""
from __future__ import annotations

from argparse import ArgumentParser
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import time

from workflow.ablation import digest, load, verify_artifact


REVISION = re.compile(r"[0-9a-f]{40}\Z")
ALL_VARIANTS = ("baseline", "alias", "hint", "combined")


def enabled_variants(alias_enabled: bool, hint_enabled: bool) -> tuple[str, ...]:
    """Return exactly the runtimes justified by the available treatment factors."""
    return tuple(name for name in ALL_VARIANTS if (
        name == "baseline"
        or (name == "alias" and alias_enabled)
        or (name == "hint" and hint_enabled)
        or (name == "combined" and alias_enabled and hint_enabled)))


def sha(path: Path) -> str:
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def bind(path: Path) -> dict[str, str]:
    path = Path(path).resolve(strict=True)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Runtime evidence must be a regular non-symlink file")
    return {"path": str(path), "sha256": sha(path)}


def tree_digest(root: Path) -> str:
    root = root.resolve(strict=True)
    rows = []
    for path in sorted(root.rglob("*")):
        if (not path.is_file() or path.is_symlink() or "__pycache__" in path.parts
                or path.suffix in {".pyc", ".pyo"}):
            continue
        rows.append([path.relative_to(root).as_posix(), sha(path)])
    return digest(rows)


def write_tree_manifest(root: Path, path: Path) -> dict:
    root = root.resolve(strict=True)
    rows = []
    for item in sorted(root.rglob("*")):
        if (not item.is_file() or item.is_symlink() or "__pycache__" in item.parts
                or item.suffix in {".pyc", ".pyo"}):
            continue
        rows.append({"path": item.relative_to(root).as_posix(), "sha256": sha(item)})
    value = {"schema": "aideal.runtime_tree.v1", "root": str(root),
             "tree_sha256": digest([[row["path"], row["sha256"]] for row in rows]),
             "files": rows}
    atomic_json(path, value)
    return bind(path)


def open_baseline_wheel_receipt(path: Path, wheel: Path, revision: str) -> dict:
    path, wheel = path.resolve(strict=True), wheel.resolve(strict=True)
    value = load(path)
    if (value.get("schema") != "aideal.sedonadb_baseline_wheel.v1"
            or value.get("status") != "built"
            or value.get("source_revision") != revision
            or value.get("wheel") != bind(wheel)
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Reused baseline wheel lacks exact source/build provenance")
    return value


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def run(argv, *, cwd=None, env=None, timeout=7200) -> dict:
    """Run one bounded command and return complete stdout/stderr evidence."""
    started = time.monotonic()
    completed = subprocess.run(
        [str(item) for item in argv], cwd=cwd, env=env, text=True,
        capture_output=True, timeout=timeout, check=False,
    )
    result = {
        "argv": [str(item) for item in argv], "cwd": str(cwd) if cwd else None,
        "returncode": completed.returncode, "stdout": completed.stdout,
        "stderr": completed.stderr, "seconds": time.monotonic() - started,
    }
    if completed.returncode:
        raise RuntimeError(json.dumps(result, indent=2))
    return result


def _git(root: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(root), *args], text=True, capture_output=True,
        check=True,
    ).stdout


def verify_clean_baseline(root: Path, revision: str) -> None:
    root = root.resolve(strict=True)
    if not REVISION.fullmatch(revision) or _git(root, "rev-parse", "HEAD").strip() != revision:
        raise ValueError("SedonaDB source revision differs from the pinned revision")
    if _git(root, "status", "--porcelain=v1", "--untracked-files=all"):
        raise ValueError("Pinned SedonaDB baseline source is not clean")
    submodules = _git(root, "submodule", "status", "--recursive").splitlines()
    if any(not line.startswith(" ") for line in submodules):
        raise ValueError("SedonaDB submodules are missing, changed, or conflicted")


def _open_candidate(path: Path, schema: str, revision: str) -> dict:
    path = path.resolve(strict=True)
    value = load(path)
    if (value.get("schema") != schema or value.get("status") != "unvalidated"
            or value.get("source_revision") != revision
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not value.get("sources")
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Changed or unsupported SedonaDB treatment candidate")
    return value


def candidate_sources(path: Path, schema: str, revision: str) -> dict[str, dict]:
    value = _open_candidate(path, schema, revision)
    result = {}
    for row in value["sources"]:
        relative = row.get("path")
        if (not isinstance(relative, str) or not relative.endswith(".rs")
                or Path(relative).is_absolute() or ".." in Path(relative).parts
                or set(row) < {"path", "baseline", "candidate"}
                or not verify_artifact(row["baseline"])
                or not verify_artifact(row["candidate"])):
            raise ValueError("Treatment candidate has an unsafe Rust source binding")
        if relative in result:
            raise ValueError("Treatment candidate repeats a Rust source path")
        result[relative] = row
    return result


def hint_candidate_sources(path: Path, revision: str) -> tuple[dict, dict[str, dict]]:
    """Open the newer pre-attributed hint proposal without weakening alias checks."""
    path = path.resolve(strict=True)
    value = load(path)
    if (value.get("schema_version") != 2 or value.get("status") != "unvalidated"
            or value.get("patch_protocol") !=
            "pre_attributed_message_expression_suffix_v1"
            or value.get("source_revision") != revision
            or value.get("sha256") != digest(
                {key: item for key, item in value.items() if key != "sha256"})
            or not value.get("hints") or not value.get("sources")
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Changed or unsupported SedonaDB source-hint proposal")
    result = {}
    for row in value["sources"]:
        relative = row.get("path")
        if (not isinstance(relative, str) or not relative.endswith(".rs")
                or Path(relative).is_absolute() or ".." in Path(relative).parts
                or set(row) < {"path", "baseline", "candidate"}
                or not verify_artifact(row["baseline"])
                or not verify_artifact(row["candidate"])):
            raise ValueError("Source-hint proposal has an unsafe Rust source binding")
        if relative in result:
            raise ValueError("Source-hint proposal repeats a Rust source path")
        result[relative] = row
    return value, result


def _changes(baseline: str, candidate: str) -> list[tuple[int, int, str]]:
    """Return character edits that reproduce candidate from baseline."""
    edits = []
    for tag, start, end, cstart, cend in difflib.SequenceMatcher(
            None, baseline, candidate, autojunk=False).get_opcodes():
        if tag != "equal":
            edits.append((start, end, candidate[cstart:cend]))
    return edits


def merge_candidate_text(baseline: str, alias: str | None,
                         hint: str | None) -> str:
    """Merge two independently recorded candidates when their edits are disjoint."""
    edits = []
    for label, candidate in (("alias", alias), ("hint", hint)):
        if candidate is not None:
            edits.extend((start, end, replacement, label)
                         for start, end, replacement in _changes(baseline, candidate))
    edits.sort(key=lambda row: (row[0], row[1], row[3]))
    for left, right in zip(edits, edits[1:]):
        # Replacements overlap when their baseline intervals intersect.  Two
        # insertions at the same offset are also ambiguous and fail closed.
        if left[1] > right[0] or (left[0] == left[1] == right[0] == right[1]):
            raise ValueError(
                f"Alias and hint edits overlap in the same source ({left[3]}/{right[3]})")
    merged = baseline
    for start, end, replacement, _ in reversed(edits):
        merged = merged[:start] + replacement + merged[end:]
    return merged


def _expected_variant_bytes(baseline_root: Path, alias_rows: dict[str, dict],
                            hint_rows: dict[str, dict], variant: str) -> dict[str, bytes]:
    expected = {}
    selected = ((set(alias_rows) if variant in ("alias", "combined") else set())
                | (set(hint_rows) if variant in ("hint", "combined") else set()))
    for relative in sorted(selected):
        baseline_path = baseline_root / relative
        if not baseline_path.is_file() or baseline_path.is_symlink():
            raise ValueError("Candidate source is absent from the pinned baseline: " + relative)
        data = baseline_path.read_bytes()
        for rows in (alias_rows, hint_rows):
            if relative in rows and sha(baseline_path) != rows[relative]["baseline"]["sha256"]:
                raise ValueError("Candidate baseline binding differs from pinned source")
        alias_text = (Path(alias_rows[relative]["candidate"]["path"]).read_text()
                      if variant in ("alias", "combined") and relative in alias_rows else None)
        hint_text = (Path(hint_rows[relative]["candidate"]["path"]).read_text()
                     if variant in ("hint", "combined") and relative in hint_rows else None)
        expected[relative] = merge_candidate_text(data.decode(), alias_text, hint_text).encode()
    return expected


def stage_worktree(baseline_root: Path, destination: Path, revision: str,
                   expected: dict[str, bytes]) -> dict:
    if destination.exists() or destination.is_symlink():
        raise ValueError("Choose a new source-worktree destination")
    run(["git", "-C", baseline_root, "worktree", "add", "--detach",
         destination, revision], timeout=600)
    run(["git", "-C", destination, "submodule", "update", "--init", "--recursive"],
        timeout=7200)
    for relative, data in expected.items():
        path = destination / relative
        if not path.is_file() or path.is_symlink():
            raise ValueError("Treatment target disappeared from staged worktree")
        path.write_bytes(data)
    if _git(destination, "rev-parse", "HEAD").strip() != revision:
        raise ValueError("Staged worktree revision changed")
    changed = {line[3:] for line in _git(
        destination, "status", "--porcelain=v1", "--untracked-files=all").splitlines()}
    if changed != set(expected):
        raise ValueError("Staged worktree changes do not exactly match treatment files")
    for relative, data in expected.items():
        if (destination / relative).read_bytes() != data:
            raise ValueError("Staged treatment bytes changed")
    return {"root": str(destination.resolve()), "revision": revision,
            "modified_files": {name: sha(destination / name) for name in sorted(expected)}}


def build_runtime(source: Path, variant: str, output: Path, maturin: Path,
                  python: Path, preflight: Path, expected_registry: Path,
                  target_root: Path, existing_wheel: Path | None = None,
                  existing_receipt: Path | None = None) -> dict:
    wheel_root = output / "wheels" / variant
    site_root = output / "site-packages" / variant
    wheel_root.mkdir(parents=True)
    site_root.mkdir(parents=True)
    env = dict(os.environ)
    # All variants are built serially from one pinned revision.  Sharing only
    # Cargo's dependency/target cache avoids recompiling dependencies while the
    # wheel, source, installation, and validation receipts remain isolated.
    env["CARGO_TARGET_DIR"] = str(target_root / "shared")
    env["CARGO_TERM_COLOR"] = "never"
    if existing_wheel is None:
        built = run([maturin, "build", "--release", "--locked", "--out", wheel_root],
                    cwd=source / "python/sedonadb", env=env, timeout=14400)
    else:
        existing_wheel = existing_wheel.resolve(strict=True)
        destination = wheel_root / existing_wheel.name
        shutil.copy2(existing_wheel, destination)
        built = {"argv": [], "cwd": None, "returncode": 0, "stdout": "",
                 "stderr": "", "seconds": 0.0,
                 "reused_existing_baseline_wheel": bind(existing_wheel),
                 "baseline_build_receipt": bind(existing_receipt)}
    wheels = sorted(wheel_root.glob("*.whl"))
    if len(wheels) != 1:
        raise ValueError("Each SedonaDB treatment must build exactly one wheel")
    installed = run([python, "-m", "pip", "install", "--no-deps", "--target",
                     site_root, wheels[0]], timeout=1200)
    runtime_identity = output / "preflight" / f"{variant}.json"
    runtime_identity.parent.mkdir(parents=True, exist_ok=True)
    check_env = dict(os.environ)
    check_env.pop("PYTHONHOME", None)
    check_env["PYTHONPATH"] = str(site_root)
    checked = run([python, preflight, "--output", runtime_identity,
                   "--expected-registry", expected_registry], env=check_env, timeout=600)
    identity = load(runtime_identity)
    extension = Path(identity.get("extension", {}).get("path", "")).resolve(strict=True)
    if not identity.get("ready") or not extension.is_relative_to(site_root.resolve()):
        raise ValueError("SedonaDB preflight did not select the isolated treatment wheel")
    tree_manifest = write_tree_manifest(
        site_root, output / "runtime-identity" / f"{variant}-tree.json")
    return {
        "variant": variant, "wheel": bind(wheels[0]),
        "site_packages": str(site_root.resolve()),
        "site_packages_tree_sha256": tree_digest(site_root),
        "site_packages_tree_manifest": tree_manifest,
        "extension": bind(extension),
        "preflight": bind(runtime_identity), "build_process": built,
        "install_process": installed, "preflight_process": checked,
    }


def runtime_command(python: Path, launcher: Path, runtime_helper: Path,
                    site_packages: Path, site_sha256: str,
                    alias_map: Path | None = None) -> str:
    values = [shlex.quote(str(python)), shlex.quote(str(launcher)),
              "--site", shlex.quote(str(site_packages)),
              "--site-sha256", site_sha256,
              "--helper", shlex.quote(str(runtime_helper))]
    if alias_map is not None:
        values.extend([
            "--alias-map", shlex.quote(str(alias_map)),
            "--alias-map-sha256", sha(alias_map),
        ])
    return " ".join(values) + ' "{test_file}"'


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-source", type=Path, required=True)
    parser.add_argument("--source-revision", required=True)
    parser.add_argument("--alias-candidate", type=Path)
    parser.add_argument("--hint-proposal", type=Path)
    parser.add_argument("--maturin", type=Path, required=True)
    parser.add_argument("--python", type=Path, required=True)
    parser.add_argument("--preflight", type=Path, required=True)
    parser.add_argument("--expected-registry", type=Path, required=True)
    parser.add_argument("--runtime-helper", type=Path, required=True)
    parser.add_argument("--runtime-launcher", type=Path, required=True)
    parser.add_argument("--baseline-wheel", type=Path,
                        help="Reuse an already built exact-revision baseline wheel")
    parser.add_argument("--baseline-wheel-receipt", type=Path,
                        help="Hash-bound source/build receipt for --baseline-wheel")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    baseline = args.baseline_source.resolve(strict=True)
    output = args.output.resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new SedonaDB treatment-build output directory")
    for executable in (args.maturin, args.python):
        if not executable.resolve(strict=True).is_file():
            raise ValueError("Build executable is missing")
    for artifact in (args.preflight, args.expected_registry, args.runtime_helper,
                     args.runtime_launcher):
        artifact.resolve(strict=True)
    verify_clean_baseline(baseline, args.source_revision)
    if args.alias_candidate is None and args.hint_proposal is None:
        raise ValueError("At least one SedonaDB treatment factor is required")
    if bool(args.baseline_wheel) != bool(args.baseline_wheel_receipt):
        raise ValueError("Reuse requires both baseline wheel and its build receipt")
    if args.baseline_wheel:
        open_baseline_wheel_receipt(args.baseline_wheel_receipt,
                                    args.baseline_wheel, args.source_revision)
    alias_enabled = args.alias_candidate is not None
    hint_enabled = args.hint_proposal is not None
    variants = enabled_variants(alias_enabled, hint_enabled)
    alias_rows = (candidate_sources(
        args.alias_candidate, "aideal.registered-sql-alias-candidate/v1",
        args.source_revision) if alias_enabled else {})
    alias_value = (load(args.alias_candidate.resolve(strict=True))
                   if alias_enabled else None)
    if hint_enabled:
        hint_value, hint_rows = hint_candidate_sources(
            args.hint_proposal, args.source_revision)
    else:
        hint_value, hint_rows = None, {}
    output.mkdir(parents=True)
    inputs = {
        "schema": "aideal.sedonadb_treatment_build_inputs.v1",
        "source_revision": args.source_revision,
        "baseline_source": str(baseline),
        "available_factors": [name for name, enabled in
                              (("alias", alias_enabled), ("hint", hint_enabled))
                              if enabled],
        "alias_candidate": (bind(args.alias_candidate) if alias_enabled else None),
        "hint_proposal": (bind(args.hint_proposal) if hint_enabled else None),
        "maturin": bind(args.maturin), "python": bind(args.python),
        "preflight": bind(args.preflight),
        "expected_registry": bind(args.expected_registry),
        "runtime_helper": bind(args.runtime_helper),
        "runtime_launcher": bind(args.runtime_launcher),
        "build_cache_policy": {
            "kind": "shared_cargo_target_sequential_builds",
            "path": str((output / "cargo-target/shared").resolve()),
            "wheel_outputs_isolated": True,
            "site_packages_isolated": True,
        },
        "reused_baseline_wheel": (bind(args.baseline_wheel)
                                   if args.baseline_wheel else None),
        "reused_baseline_wheel_receipt": (bind(args.baseline_wheel_receipt)
                                           if args.baseline_wheel_receipt else None),
        "provider_calls": 0, "evaluation_trials": 0,
    }
    inputs["sha256"] = digest(inputs)
    atomic_json(output / "INPUTS.json", inputs)
    source_receipts = {}
    expected_by_variant = {}
    for variant in variants:
        expected = _expected_variant_bytes(baseline, alias_rows, hint_rows, variant)
        expected_by_variant[variant] = expected
        source_receipts[variant] = stage_worktree(
            baseline, output / "sources" / variant, args.source_revision, expected)
    runtime_receipts = {}
    for variant in variants:
        runtime_receipts[variant] = build_runtime(
            output / "sources" / variant, variant, output,
            args.maturin.resolve(strict=True), args.python.resolve(strict=True),
            args.preflight.resolve(strict=True),
            args.expected_registry.resolve(strict=True), output / "cargo-target",
            (args.baseline_wheel if variant == "baseline" else None),
            (args.baseline_wheel_receipt if variant == "baseline" else None))
        changed = {line[3:] for line in _git(
            output / "sources" / variant, "status", "--porcelain=v1",
            "--untracked-files=all").splitlines()}
        if changed != set(expected_by_variant[variant]):
            raise ValueError("Native build changed the staged SedonaDB source tree")

    identities = {name: load(row["preflight"]["path"])
                  for name, row in runtime_receipts.items()}
    names = {name: {item.casefold() for item in
                    value["scalar_names"] + value["aggregate_names"]}
             for name, value in identities.items()}
    if hint_enabled and names["hint"] != names["baseline"]:
        raise ValueError("Hint-only runtime changed the SQL registry")
    if alias_enabled:
        installed_aliases = {row["name"].casefold() for row in alias_value["aliases"]}
        if (names["alias"] - names["baseline"] != installed_aliases
                or names["baseline"] - names["alias"]):
            raise ValueError("Alias runtime registry differs from the exact candidate")
        if hint_enabled and names["combined"] != names["alias"]:
            raise ValueError("Combined runtime changed the alias registry")

    aliases_by_target = {}
    interfaces = {}
    for row in (alias_value or {}).get("aliases", []):
        target = row["target_function"].removeprefix("sql:")
        aliases_by_target.setdefault(target, []).append(row["name"])
        interfaces[row["target_function"]] = (
            "Installed SQL alias: " + row["name"] + "(...) delegates to "
            + target + "(...). " + row["rationale"])
    for value in aliases_by_target.values():
        value.sort()
    alias_map = output / "treatment/alias_map.json"
    alias_interfaces = output / "treatment/alias_interfaces.json"
    if alias_enabled:
        atomic_json(alias_map, {"schema_version": 1,
                                "aliases_by_target": aliases_by_target})
        atomic_json(alias_interfaces, interfaces)
    commands = {}
    for variant in variants:
        commands[variant] = runtime_command(
            args.python.resolve(strict=True), args.runtime_launcher.resolve(strict=True),
            args.runtime_helper.resolve(strict=True),
            Path(runtime_receipts[variant]["site_packages"]),
            runtime_receipts[variant]["site_packages_tree_sha256"],
            alias_map if variant in {"alias", "combined"} else None)
    receipt = {
        "schema": "aideal.sedonadb_treatment_build.v1",
        "status": "built_unvalidated", "source_revision": args.source_revision,
        "inputs": bind(output / "INPUTS.json"),
        "available_factors": inputs["available_factors"],
        "alias_candidate": (bind(args.alias_candidate) if alias_enabled else None),
        "hint_proposal": (bind(args.hint_proposal) if hint_enabled else None),
        "sources": source_receipts, "runtimes": runtime_receipts,
        "alias_map": (bind(alias_map) if alias_enabled else None),
        "alias_interfaces": (bind(alias_interfaces) if alias_enabled else None),
        "commands": commands,
        "alias_treatment_sha256": (alias_value["sha256"] if alias_enabled else None),
        "hint_treatment_sha256": (hint_value["sha256"] if hint_enabled else None),
        "native_hint_messages": ([row["emitted_message"]
                                  for row in hint_value["hints"]]
                                 if hint_enabled else []),
        "required_next_gates": ([
            "alias_canonical_output_error_and_smoke_controls",
        ] if alias_enabled else []) + ([
            "hint_trigger_corrected_valid_and_nearby_negative_controls",
        ] if hint_enabled else []) + ([
            "combined_runtime_replay_of_both_control_sets",
        ] if alias_enabled and hint_enabled else []),
        "provider_calls": 0, "evaluation_trials": 0,
    }
    receipt["sha256"] = digest(receipt)
    atomic_json(output / "BUILD.json", receipt)
    print(json.dumps({"status": receipt["status"], "output": str(output),
                      "aliases": len((alias_value or {}).get("aliases", [])),
                      "hints": len((hint_value or {}).get("hints", [])),
                      "build": bind(output / "BUILD.json")}, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
