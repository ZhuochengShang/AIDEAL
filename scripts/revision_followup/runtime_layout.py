"""Resolve study-owner dependencies only inside a staged research release.

The public checkout contains no runtime manifest. Offline tests provide fake
adapters and fixture paths. A privately staged copy must bind a reviewed
runtime.local.json to the same release as the runner, before development.
"""

import hashlib
import json
from pathlib import Path

LAYOUT = Path(__file__).resolve().with_name("runtime.local.json")


def directory(name):
    """Require an explicit local path. Never guess a home or data directory."""
    if not LAYOUT.is_file() or LAYOUT.is_symlink():
        raise RuntimeError(
            "No private runtime manifest. See scripts/revision_followup/README.md for offline checks."
        )
    paths = json.loads(LAYOUT.read_bytes())
    if not isinstance(paths, dict):
        raise ValueError("Expected a JSON object of runtime paths")
    value = paths.get(name)
    if not isinstance(value, str) or not Path(value).is_absolute():
        raise ValueError(f"Missing absolute runtime path for {name}")
    path = Path(value)
    if not path.is_dir() or path.resolve(strict=True) != path:
        raise ValueError(f"Review the runtime directory for {name}")
    return path


# The independent checker already uses all three scientific Python layers.
# Native development and both fresh arms must use that same ordered stack.
SCIENTIFIC_LAYERS = ("python_venv", "mdanalysis_venv", "mdanalysis_extra")


def worker_digest(bank):
    """Bind the launcher, installed distributions, layer order and library binaries.

    Paths alone miss in-place upgrades. Hash wheel records and metadata at the
    control boundary, then recheck before freezing or resuming an experiment.
    """
    files = []
    layers = ["launcher"]
    if bank in {"mdanalysis", "tslearn", "mir_eval"}:
        layers.extend(SCIENTIFIC_LAYERS)
    elif bank == "sedonadb":
        layers.append("sql_venv")
    elif bank in {"rdpro_scala", "thumbnailator"}:
        jdk = directory("jdk17")
        files.extend(jdk / name for name in ("release", "bin/java", "bin/javac", "lib/modules"))
        if bank == "rdpro_scala":
            cp = directory("classpath") / "rdpro-classpath.json"
            files.extend([cp, Path("/usr/bin/chmod"), Path("/usr/bin/rm")])
            files.extend(Path(name) for name in json.loads(cp.read_bytes()))
        else:
            files.append(directory("jars") / "thumbnailator-0.4.21.jar")
    else:
        raise ValueError("Unknown worker bank")
    for layer in layers:
        base = directory(layer)
        files.extend([base / "bin/python", base / "pyvenv.cfg"])
        version = "3.12" if layer in SCIENTIFIC_LAYERS else "3.10"
        site = base / f"lib/python{version}/site-packages"
        if not site.is_dir():
            raise RuntimeError("Missing package directory for " + layer)
        for pattern in ("*.pth", "*.dist-info/METADATA", "*.dist-info/RECORD", "*.egg-info/PKG-INFO"):
            files.extend(sorted(site.glob(pattern)))
    result = hashlib.sha256()
    for path in files:
        if not path.is_absolute() or not path.is_file():
            raise RuntimeError("Missing worker dependency: " + str(path))
        content = hashlib.sha256()
        with path.open("rb") as source:
            for chunk in iter(lambda: source.read(1024 * 1024), b""):
                content.update(chunk)
        result.update(str(path).encode() + bytes(1) + content.digest())
    return result.hexdigest()
