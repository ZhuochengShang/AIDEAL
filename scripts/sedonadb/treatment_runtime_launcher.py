#!/usr/bin/env python3
"""Select one hash-checked SedonaDB treatment tree before running a test file."""
from __future__ import annotations

from argparse import ArgumentParser
import hashlib
import json
import os
from pathlib import Path
import runpy
import sys


def sha(path: Path) -> str:
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def digest(value) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def tree_digest(root: Path) -> str:
    rows = []
    for path in sorted(root.rglob("*")):
        if (not path.is_file() or path.is_symlink() or "__pycache__" in path.parts
                or path.suffix in {".pyc", ".pyo"}):
            continue
        rows.append([path.relative_to(root).as_posix(), sha(path)])
    return digest(rows)


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--site-sha256", required=True)
    parser.add_argument("--helper", type=Path, required=True)
    parser.add_argument("--alias-map", type=Path)
    parser.add_argument("--alias-map-sha256")
    parser.add_argument("test_file", type=Path)
    args = parser.parse_args()
    site = args.site.resolve(strict=True)
    helper = args.helper.resolve(strict=True)
    test = args.test_file.resolve(strict=True)
    if any(name in sys.modules for name in ("sedonadb", "rasterio", "pyproj")):
        raise RuntimeError("Treatment selection must precede native package imports")
    if tree_digest(site) != args.site_sha256:
        raise RuntimeError("Selected SedonaDB treatment tree changed")
    if (args.alias_map is None) != (args.alias_map_sha256 is None):
        raise RuntimeError("Alias map path and hash must be supplied together")
    if args.alias_map:
        alias_map = args.alias_map.resolve(strict=True)
        if sha(alias_map) != args.alias_map_sha256:
            raise RuntimeError("Selected SQL alias map changed")
        os.environ["AIDEAL_SQL_ALIAS_MAP"] = str(alias_map)
        os.environ["AIDEAL_SQL_ALIAS_MAP_SHA256"] = args.alias_map_sha256
    else:
        os.environ.pop("AIDEAL_SQL_ALIAS_MAP", None)
        os.environ.pop("AIDEAL_SQL_ALIAS_MAP_SHA256", None)
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(helper.parent))
    sys.path.insert(0, str(site))
    before = tree_digest(site)
    try:
        sys.argv = [str(helper), str(test)]
        runpy.run_path(str(helper), run_name="__main__")
    finally:
        if before != args.site_sha256 or tree_digest(site) != args.site_sha256:
            raise RuntimeError("SedonaDB treatment tree changed during execution")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
