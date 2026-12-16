#!/usr/bin/env python3
"""Bind sealed alias-arm packages into a non-admitted offline follow-on queue."""

from __future__ import annotations

from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import shutil


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bind(path: Path) -> dict[str, object]:
    path = path.resolve(strict=True)
    return {"path": str(path), "sha256": sha(path)}


def load(path: Path):
    return json.loads(path.read_text())


def atomic_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    os.replace(temporary, path)


def validate_package(path: Path, order: list[str], expected_targets: int) -> dict:
    path = path.resolve(strict=True)
    manifest_path = path / "PACKAGE_MANIFEST.json"
    manifest = load(manifest_path)
    if (manifest.get("status") != "prepared_not_launched"
            or manifest.get("provider_calls") != 0
            or manifest.get("evaluation_launched") is not False
            or manifest.get("targets_per_condition") != expected_targets):
        raise ValueError(f"Package is not a zero-call sealed package: {path}")
    declared = manifest.get("files", {})
    if not declared:
        raise ValueError(f"Package contains no immutable file inventory: {path}")
    for relative, expected in declared.items():
        candidate = path / relative
        if not candidate.is_file() or sha(candidate) != expected:
            raise ValueError(f"Package file changed or is absent: {candidate}")

    specs = {}
    for spec_path in sorted((path / "specs").glob("*.json")):
        spec = load(spec_path)
        condition = spec["condition"]
        if condition in specs:
            raise ValueError(f"Duplicate condition in package: {condition}")
        if len(spec.get("api_ids", [])) != expected_targets:
            raise ValueError(f"Wrong target count for {condition}")
        output = Path(spec["output"]).resolve(strict=True)
        entries = sorted(candidate.name for candidate in output.iterdir())
        if entries != [".lock", "LAUNCH.json"]:
            raise ValueError(f"Output is not prepare-only for {condition}: {entries}")
        launch = output / "LAUNCH.json"
        specs[condition] = {
            "spec": bind(spec_path), "launch": bind(launch),
            "output": str(output), "targets": expected_targets,
            "status": "prepared_not_launched", "provider_calls": 0,
        }
    if set(specs) != set(order):
        raise ValueError(f"Package conditions {sorted(specs)} differ from order {order}")
    return {
        "package": bind(manifest_path), "package_root": str(path),
        "package_schema": manifest.get("schema"),
        "targets_per_condition": expected_targets,
        "ordered_conditions": [{"condition": condition, **specs[condition]}
                               for condition in order],
    }


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--rdpro-scala-package", type=Path, required=True)
    parser.add_argument("--mdanalysis-package", type=Path, required=True)
    parser.add_argument("--queue", type=Path, required=True)
    args = parser.parse_args()
    queue = args.queue.absolute()
    if queue.exists():
        raise FileExistsError(queue)
    queue.mkdir(parents=True)
    shutil.copy2(Path(__file__), queue / "build_queue.py")

    lanes = [
        {
            "lane": "rdpro_scala_alias_arms",
            "library": "rdpro_scala",
            "gate": "operator admission plus aggregate-cap and same-library exclusion",
            "package": validate_package(args.rdpro_scala_package,
                                        ["aliases", "readme_alias"], 261),
        },
        {
            "lane": "mdanalysis_alias_hint_arms",
            "library": "mdanalysis",
            "gate": ("operator admission after live MDAnalysis H/RH work, plus aggregate-cap "
                     "and same-library exclusion"),
            "package": validate_package(args.mdanalysis_package,
                                        ["aliases", "readme_alias",
                                         "alias_error_hints", "combined"], 1514),
        },
    ]
    queue_value = {
        "schema": "aideal.offline_alias_follow_on_queue.v1",
        "status": "prepared_not_admitted",
        "launch_authorized": False,
        "provider_calls": 0,
        "evaluation_trials": 0,
        "max_parallel_provider_streams": 0,
        "controller_integration": "none",
        "rules": [
            "Do not launch from this package.",
            "A future controller must verify every bound package, spec, and LAUNCH hash.",
            "A future controller must enforce the global provider-stream cap.",
            "Do not overlap two treatments for the same library.",
            "Execute conditions sequentially within each lane.",
        ],
        "lanes": lanes,
    }
    atomic_json(queue / "QUEUE.json", queue_value)
    files = {str(path.relative_to(queue)): sha(path) for path in sorted(queue.rglob("*"))
             if path.is_file() and path.name != "PACKAGE_MANIFEST.json"}
    atomic_json(queue / "PACKAGE_MANIFEST.json", {
        "schema": "aideal.offline_alias_follow_on_package.v1",
        "status": "prepared_not_admitted", "launch_authorized": False,
        "provider_calls": 0, "evaluation_trials": 0, "files": files,
    })
    print(json.dumps({
        "status": "prepared_not_admitted", "queue": str(queue),
        "queue_sha256": sha(queue / "QUEUE.json"),
        "manifest_sha256": sha(queue / "PACKAGE_MANIFEST.json"),
        "lanes": [row["lane"] for row in lanes], "provider_calls": 0,
    }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
