"""Bind and verify a Python invocation path without erasing venv semantics.

Resolving ``venv/bin/python`` before execution can change ``sys.prefix`` and
therefore the installed packages visible to the process.  A normal artifact
binding is consequently insufficient: it records only the final executable.
This module preserves the exact absolute path used for invocation while also
binding its symlink chain, resolved executable bytes, and local ``pyvenv.cfg``.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path


SCHEMA = "aideal.python_entrypoint.v1"
MAX_SYMLINKS = 40


def _sha256(path: Path) -> str:
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            value.update(chunk)
    return value.hexdigest()


def _absolute(path: Path) -> Path:
    """Return a normalized absolute path without following any symlink."""
    return Path(os.path.abspath(os.path.expanduser(os.fspath(path))))


def _bind_regular(path: Path) -> dict[str, str]:
    path = _absolute(path)
    if not path.is_file() or path.is_symlink():
        raise ValueError("Python entrypoint artifacts must be regular non-symlink files")
    return {"path": str(path), "sha256": _sha256(path)}


def describe_python_entrypoint(path: Path) -> dict:
    """Capture the exact invocation path and everything that gives it identity."""
    invocation = _absolute(Path(path))
    if not os.path.lexists(invocation):
        raise ValueError("Python entrypoint is missing: " + str(invocation))
    if not invocation.is_file() or not os.access(invocation, os.X_OK):
        raise ValueError("Python entrypoint must be an executable file")

    chain = []
    current = invocation
    seen = set()
    while current.is_symlink():
        marker = str(current)
        if marker in seen or len(chain) >= MAX_SYMLINKS:
            raise ValueError("Python entrypoint contains a symlink cycle")
        seen.add(marker)
        target = os.readlink(current)
        next_path = Path(target)
        if not next_path.is_absolute():
            next_path = current.parent / next_path
        next_path = _absolute(next_path)
        chain.append({"path": marker, "target": target, "next_path": str(next_path)})
        if not os.path.lexists(next_path):
            raise ValueError("Python entrypoint contains a broken symlink")
        current = next_path

    resolved = Path(os.path.realpath(invocation))
    executable = _bind_regular(resolved)
    # CPython discovers a virtual environment through the configuration beside
    # the invocation path, not solely through the resolved executable target.
    config_path = invocation.parent.parent / "pyvenv.cfg"
    config = _bind_regular(config_path) if config_path.exists() else None
    return {
        "schema": SCHEMA,
        "path": str(invocation),
        "symlink_chain": chain,
        "resolved": executable,
        "pyvenv_cfg": config,
    }


def verify_python_entrypoint(value: object) -> dict:
    """Recompute an entrypoint identity and reject any path or byte change."""
    if (not isinstance(value, dict) or value.get("schema") != SCHEMA
            or set(value) != {"schema", "path", "symlink_chain", "resolved",
                              "pyvenv_cfg"}
            or not isinstance(value.get("path"), str)
            or not Path(value["path"]).is_absolute()):
        raise ValueError("Unknown or incomplete Python entrypoint binding")
    current = describe_python_entrypoint(Path(value["path"]))
    if current != value:
        raise ValueError("Python entrypoint path, symlink chain, or bytes changed")
    return value


def python_entrypoint_path(value: object) -> Path:
    """Return the verified, deliberately unresolved path used for execution."""
    return Path(verify_python_entrypoint(value)["path"])


def resolved_python_path(value: object) -> Path:
    """Return the verified regular executable target (for PyO3 selection)."""
    return Path(verify_python_entrypoint(value)["resolved"]["path"])


def python_entrypoint_artifacts(value: object) -> list[dict[str, str]]:
    """Expose regular files from the identity for generic artifact ledgers."""
    value = verify_python_entrypoint(value)
    refs = [value["resolved"]]
    if value["pyvenv_cfg"] is not None:
        refs.append(value["pyvenv_cfg"])
    return refs
