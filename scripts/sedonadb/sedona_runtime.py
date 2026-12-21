"""Transparent SQL execution tracking for an audience-written Python snippet.

This is a target-use/materialization gate, not an independent correctness oracle.
The snippet's own assertions provide the native R0 correctness check.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import sys


_RUNTIME_IDENTITY = None
_ALIAS_MAP_ENV = "AIDEAL_SQL_ALIAS_MAP"
_ALIAS_MAP_SHA_ENV = "AIDEAL_SQL_ALIAS_MAP_SHA256"


def _database_identity(path):
    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as database:
        layout = dict(database.execute("SELECT key, value FROM metadata WHERE key LIKE 'DATABASE.LAYOUT.VERSION.%'"))
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "layout": layout}


def initialize_sedona():
    """Select the measured wheels' native libraries/data before initialization.

    Rasterio's GDAL uses its own bundled PROJ database; Sedona's standalone
    PROJ engine uses pyproj's matching database and library explicitly.
    Inherited Conda PROJ/GDAL paths must never select a different database.
    """
    global _RUNTIME_IDENTITY
    if _RUNTIME_IDENTITY is not None:
        import sedonadb
        return sedonadb
    if any(name in sys.modules for name in ("sedonadb", "rasterio", "pyproj")):
        raise RuntimeError("Initialize the Sedona adapter before importing sedonadb, rasterio, or pyproj")
    package_dirs = {}
    for name in ("pyproj", "rasterio"):
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.origin:
            raise RuntimeError(f"Required runtime package is missing: {name}")
        directory = Path(spec.origin).resolve().parent
        if not directory.is_relative_to(Path(sys.prefix).resolve()):
            raise RuntimeError(f"{name} was resolved outside the measured Python environment: {directory}")
        package_dirs[name] = directory
    pyproj_data = package_dirs["pyproj"] / "proj_dir/share/proj"
    rasterio_proj_data = package_dirs["rasterio"] / "proj_data"
    rasterio_gdal_data = package_dirs["rasterio"] / "gdal_data"
    for path in (pyproj_data / "proj.db", rasterio_proj_data / "proj.db"):
        if not path.is_file():
            raise RuntimeError(f"Expected wheel-bundled PROJ database is missing: {path}")
    if not rasterio_gdal_data.is_dir():
        raise RuntimeError(f"Expected wheel-bundled GDAL data is missing: {rasterio_gdal_data}")
    overridden = [key for key in ("PROJ_DATA", "PROJ_LIB", "PROJ_AUX_DB", "GDAL_DATA", "GDAL_DRIVER_PATH") if key in os.environ]
    for key in ("PROJ_DATA", "PROJ_LIB", "PROJ_AUX_DB", "GDAL_DATA", "GDAL_DRIVER_PATH"):
        os.environ.pop(key, None)
    os.environ["PROJ_DATA"] = str(rasterio_proj_data)
    os.environ["PROJ_LIB"] = str(rasterio_proj_data)
    os.environ["GDAL_DATA"] = str(rasterio_gdal_data)
    os.environ["PROJ_NETWORK"] = "OFF"
    import pyproj
    pyproj.datadir.set_data_dir(str(pyproj_data))
    import rasterio
    from rasterio._env import set_gdal_config, set_proj_data_search_path, get_proj_data_search_paths
    set_proj_data_search_path(str(rasterio_proj_data))
    set_gdal_config("GDAL_DATA", str(rasterio_gdal_data))
    assert Path(pyproj.datadir.get_data_dir()).resolve() == pyproj_data
    assert str(rasterio_proj_data) in get_proj_data_search_paths()
    import sedonadb
    sedonadb.configure_proj("pyproj")
    sedonadb.configure_gdal("rasterio")
    _RUNTIME_IDENTITY = {
        "package_directories": {name: str(path) for name, path in package_dirs.items()},
        "pyproj_database": _database_identity(pyproj_data / "proj.db"),
        "rasterio_database": _database_identity(rasterio_proj_data / "proj.db"),
        "rasterio_gdal_data": str(rasterio_gdal_data),
        "overridden_inherited_variable_names": overridden,
        "projection_network": "OFF",
    }
    return sedonadb


def native_runtime_identity():
    initialize_sedona()
    return dict(_RUNTIME_IDENTITY)


def called_functions(sql, targets):
    """Return exact executable SQL names referenced outside literals/comments."""
    if isinstance(targets, str):
        targets = (targets,)
    targets = {name.casefold() for name in targets
               if isinstance(name, str) and re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name)}
    if not targets:
        raise ValueError("At least one valid SQL target name is required")
    # Remove SQL string literals and comments before matching a function token.
    token = re.compile(r"'(?:''|[^'])*'|--[^\n]*|/\*[\s\S]*?\*/|\"(?:\"\"|[^\"])*\"|[A-Za-z_][A-Za-z_0-9]*|[^\s]", re.M)
    tokens = []
    for match in token.finditer(sql):
        value = match.group()
        if value.startswith(("--", "/*")):
            continue
        if value.startswith("'"):
            tokens.append("<literal>")
        elif value.startswith('"'):
            tokens.append(value[1:-1].replace('""', '"').lower())
        else:
            tokens.append(value.lower())
    return {name for name, nxt in zip(tokens, tokens[1:]) if name in targets and nxt == "("}


def calls_function(sql, target, aliases=()):
    return bool(called_functions(sql, (target, *aliases)))


class TrackedFrame:
    def __init__(self, frame, owner, used_names):
        self._frame = frame
        self._owner = owner
        self._used_names = used_names

    def to_arrow_table(self, *args, **kwargs):
        result = self._frame.to_arrow_table(*args, **kwargs)
        self._owner.materialized_target |= bool(self._used_names)
        self._owner.materialized_names.update(self._used_names)
        return result

    def execute(self):
        result = self._frame.execute()
        self._owner.materialized_target |= bool(self._used_names)
        self._owner.materialized_names.update(self._used_names)
        return result


def requested_sql_target(program):
    """Resolve the evaluator's exact identity, independently of its folder slug."""
    directory = Path(program).resolve().parent
    record = directory / 'requested_target.json'
    if record.is_file():
        value = json.loads(record.read_text())
        api_id = value.get('api_id')
        name = value.get('display_name')
        if (not isinstance(name, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name)
                or api_id != 'sql:' + name):
            raise ValueError('Invalid qualified SQL target receipt')
        return api_id, name
    # Historical runs used a simple SQL function name as the directory suffix.
    name = directory.name.removeprefix('run_')
    if not re.fullmatch(r'[A-Za-z_][A-Za-z_0-9]*', name):
        raise ValueError('Missing target receipt for qualified SQL output')
    return name, name


def configured_aliases(target):
    """Load evaluator-installed aliases from one hash-bound immutable map.

    Audience programs never choose this file.  A frozen treatment runtime sets
    both environment variables before Python starts.  Original and hint-only
    conditions set neither variable and therefore expose no aliases.
    """
    filename = os.environ.get(_ALIAS_MAP_ENV)
    expected = os.environ.get(_ALIAS_MAP_SHA_ENV)
    if filename is None and expected is None:
        return ()
    if not filename or not expected or not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise RuntimeError("SQL alias map path and SHA-256 must be configured together")
    path = Path(filename).expanduser()
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("SQL alias map must be one regular non-symlink file")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise RuntimeError("SQL alias map differs from its frozen SHA-256")
    try:
        value = json.loads(data)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise RuntimeError("SQL alias map is not valid JSON") from exc
    if (not isinstance(value, dict) or set(value) != {"schema_version", "aliases_by_target"}
            or value["schema_version"] != 1
            or not isinstance(value["aliases_by_target"], dict)):
        raise RuntimeError("SQL alias map has an unsupported schema")
    mappings = value["aliases_by_target"]
    folded = {}
    for canonical, aliases in mappings.items():
        if (not isinstance(canonical, str)
                or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", canonical)
                or not isinstance(aliases, list) or not aliases
                or any(not isinstance(alias, str)
                       or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", alias)
                       for alias in aliases)
                or len({alias.casefold() for alias in aliases}) != len(aliases)):
            raise RuntimeError("SQL alias map contains an invalid target or alias list")
        key = canonical.casefold()
        if key in folded:
            raise RuntimeError("SQL alias map contains duplicate case-insensitive targets")
        folded[key] = tuple(aliases)
    return folded.get(target.casefold(), ())


class TrackedContext:
    def __init__(self, target, context=None, aliases=None):
        if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", target):
            raise ValueError("Invalid SQL target name")
        if aliases is None:
            aliases = configured_aliases(target)
        aliases = tuple(aliases)
        if (any(not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", name)
                for name in aliases) or len({name.casefold() for name in aliases}) != len(aliases)
                or target.casefold() in {name.casefold() for name in aliases}):
            raise ValueError("Invalid or duplicate SQL treatment alias")
        if context is None:
            sedonadb = initialize_sedona()
            context = sedonadb.connect()
        self._context = context
        self.target = target
        self.aliases = aliases
        self.materialized_target = False
        self.materialized_names = set()

    def sql(self, query, **kwargs):
        if not isinstance(query, str):
            raise TypeError("sd.sql requires a SQL string")
        names = called_functions(query, (self.target, *self.aliases))
        return TrackedFrame(self._context.sql(query, **kwargs), self, names)

    def verify(self):
        if not self.materialized_target:
            raise AssertionError(f"Target SQL function {self.target} was not called and materialized through sd.sql")

    def treatment_evidence(self):
        """Expose whether the canonical name or a treatment alias was materialized."""
        canonical = self.target.casefold()
        return {"target": self.target, "aliases": list(self.aliases),
                "materialized_names": sorted(self.materialized_names),
                "alias_used": any(name != canonical for name in self.materialized_names)}

