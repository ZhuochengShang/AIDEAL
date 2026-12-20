"""Scaffold insertion, fixture discovery, and codebase-derived input/receiver hints."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit
from .config import AidealConfig
from .api_registry import target_key
from .execution import run_command as _run_setup_command


_FIXTURE_TYPES = {
    ".tif": "raster_tif", ".tiff": "raster_tif",
    ".geojson": "vector_geojson",
    ".shp": "vector_shapefile",
    ".csv": "table_csv",
    ".tsv": "table_tsv",
    ".parquet": "table_parquet",
    ".wkt": "vector_wkt",
    ".kml": "vector_kml",
    ".gpx": "vector_gpx",
    ".json": "vector_geojson",
}

_SUFFIXES_FOR_TYPE: dict[str, set[str]] = {}

for _suf, _name in _FIXTURE_TYPES.items():
    _SUFFIXES_FOR_TYPE.setdefault(_name, set()).add(_suf)


def _bind_scaffold(scaffold: str, language: str, data: dict, preamble: str) -> str:
    """Render the same fixture declarations for worker checks and real attempts.

    A marker can sit at module scope or inside a function. Every line of the
    binding block must start at its indentation, including in the preamble.
    """
    import json

    python = language.lower() == "python"
    comment = "#" if python else "//"
    marker = comment + " AIDEAL_DATA_BINDINGS"
    if marker not in scaffold:
        return scaffold  # Older scaffolds can use explicit {{KEY}} placeholders.
    prefix = scaffold.partition(marker)[0].rpartition("\n")[2]
    if prefix.strip() or scaffold.count(marker) != 1:
        raise ValueError("Expected one AIDEAL_DATA_BINDINGS marker on its own line")
    lines = []
    for name, value in data.items():
        if not name.isidentifier():
            raise ValueError(f"Invalid fixture variable name: {name}")
        literal = json.dumps(str(value), ensure_ascii=False)
        if python:
            lines.append(f"{name} = {literal}")
        elif language.lower() == "java":
            lines.append(f"String {name} = {literal};")
        else:
            lines.append(f"val {name} = {literal}")
    if preamble:
        lines.extend(["", f"{comment} pre-loaded typed inputs (comprehension.execute.preamble)",
                      *preamble.splitlines()])
    return scaffold.replace(marker, ("\n" + prefix).join(lines))


def _fill_scaffold(scaffold: str, snippet: str, region: list[str], placeholders: dict) -> str:
    """Insert the snippet into the scaffold's API-test region and substitute
    {{KEY}} placeholders (sample-data paths). Generic: region markers and
    placeholder keys all come from config, nothing GRAIL-specific is hardcoded."""
    text = scaffold
    if region and len(region) == 2 and region[0] in text and region[1] in text:
        pre, _, rest = text.partition(region[0])
        _, _, post = rest.partition(region[1])
        # match the marker's indentation (required for Python scaffolds, where the
        # region sits inside a function body; harmless formatting for brace languages)
        indent = pre.rpartition("\n")[2]
        if indent.strip() == "":
            snippet = "\n".join((indent + l) if l.strip() else l
                                for l in snippet.splitlines())
        text = f"{pre}{region[0]}\n{snippet}\n{indent}{region[1]}{post}"
    else:                                  # no region markers: append the snippet
        text = text + "\n" + snippet
    for key, val in (placeholders or {}).items():
        text = text.replace("{{" + key + "}}", str(val))
    return text


def _strip_fences(text: str, *, strip_imports: bool = False) -> str:
    """Remove markdown code fences / language tags the model may emit despite
    instructions, so the snippet is pure code. When the scaffold owns imports,
    callers can also drop model-generated import lines to avoid stale/wrong
    imports shadowing curated scaffold imports."""
    t = text.strip()
    if "```" in t:
        # keep the content of the first fenced block if present, else strip fences
        import re as _re
        m = _re.search(r"```[a-zA-Z]*\n(.*?)```", t, _re.DOTALL)
        t = (m.group(1) if m else
             t.replace("```scala", "").replace("```python", "").replace("```", ""))
    if strip_imports:
        t = "\n".join(
            line for line in t.strip().splitlines()
            if not line.lstrip().startswith("import ")
        )
    return t.strip()


def _kind_of(suffix: str) -> str | None:
    """raster / vector / table for a file extension (the *_dir kind)."""
    name = _FIXTURE_TYPES.get(suffix.lower())
    return name.split("_")[0] if name else None


def fixture_input_paths(sample_data: dict[str, str], output_bindings=None) -> dict[str, Path | None]:
    """Map resolved inputs to local paths for validation and hashing.

    None marks a remote URI. Never treat a remote host's path as a local file.
    Keep the original value in the generated program, including URI escapes.
    """
    inputs = {}
    for name, value in sample_data.items():
        if name == "output_dir" or name in (output_bindings or ()):
            continue
        value = str(value)
        if "://" in value or value.startswith("file:"):
            uri = urlsplit(value)
            if uri.scheme != "file" or uri.netloc.lower() not in {"", "localhost"}:
                inputs[name] = None
                continue
            value = unquote(uri.path)
            if not value.startswith("/"):
                raise ValueError(f"sample_data.{name} requires an absolute file URI")
        inputs[name] = Path(value)
    return inputs


def preloaded_path_roles(sample_data, output_bindings=None):
    """Describe verified input kinds without revealing host paths to the model."""
    roles = []
    for name, path in fixture_input_paths(sample_data, output_bindings).items():
        if path is None:
            kind = "remote URI"
        elif path.is_dir():
            kind = "directory"
        else:
            kind = "file"
        roles.append(f"{name} ({kind})")
    if not roles:
        return ""
    return ("\nSupplied inputs: " + ", ".join(roles) + ". "
            "Use the bound values directly. Do not change them or guess filenames.")


def _validate_sample_data(sample_data: dict[str, str]) -> list[str]:
    """Sanity-check every typed input path BEFORE it is compiled into the scaffold, so a
    mis-pinned or missing `sample_data` entry fails LOUDLY and specifically here —
    `sample_data.raster_tif expects .tif/.tiff but path has '.shp'` — instead of
    surfacing many steps later as an opaque Scala runtime error the fix-loop can't parse.

    Local inputs must be readable. Check typed extensions, *_dir directories
    and *_file files. Remote stores require checks in their own runtime."""
    import os
    warns: list[str] = []
    for name, local in fixture_input_paths(sample_data).items():
        if local is None:
            continue
        exists = os.path.exists(local)
        if exists:
            directory = os.path.isdir(local)
            if not directory and not os.path.isfile(local):
                warns.append(f"sample_data.{name} is not a regular file or directory: {local}")
            elif not os.access(local, os.R_OK | (os.X_OK if directory else 0)):
                warns.append(f"sample_data.{name} is not readable: {local}")
            elif name.endswith("_file") and directory:
                warns.append(f"sample_data.{name} expects a file but is a directory: {local}")
        if name.endswith("_dir"):                       # folder-of-data binding
            if exists and not os.path.isdir(local):
                warns.append(f"sample_data.{name} should be a directory but is a file: {local}")
            elif not exists:
                warns.append(f"sample_data.{name} directory not found: {local}")
            continue
        expected = _SUFFIXES_FOR_TYPE.get(name)         # None -> custom name, skip type check
        if expected and not os.path.isdir(local):        # a dir dataset (parquet/, tiles/) has no file ext
            suf = os.path.splitext(local)[1].lower()
            if suf not in expected:
                warns.append(
                    f"sample_data.{name} expects {'/'.join(sorted(expected))} "
                    f"but path has '{suf or '(no extension)'}': {local}")
        if not exists:
            warns.append(f"sample_data.{name} file not found: {local}")
    return warns


def _check_python_requirements(cfg: AidealConfig, ex: dict, *, inventory=(), selected=None) -> list[str]:
    """Check only explicitly declared requirements inside the Python launcher.

    The controller can have different packages and PATH. Probe the worker with
    a short local script. Never infer dependencies from a generated program.
    required_tools_by_api maps exact manifest IDs to additional executables.
    A missing tool blocks the selected batch without dropping any targets.
    """
    import json
    import os
    import subprocess
    import tempfile
    from pathlib import Path

    imports = ex.get("required_imports", [])
    tools = ex.get("required_tools", [])
    for values in (imports, tools):
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            return ["execute.required_imports and required_tools must be lists of names"]
    if "required_tools_by_api" in ex:
        by_api = ex["required_tools_by_api"]
        if cfg.language.lower() != "python" or selected is None or not isinstance(by_api, dict):
            return ["execute.required_tools_by_api requires a Python API selection and a mapping"]
        for api, names in by_api.items():
            if (not isinstance(api, str) or not api.strip() or not isinstance(names, list)
                    or not names or not all(isinstance(n, str) and n.strip() and "\x00" not in n for n in names)):
                return ["execute.required_tools_by_api must map exact API IDs to nonempty lists of names"]
        # A single-API trace or a pending-only resume can omit other valid IDs.
        # Reject typos against the full source inventory before spending tokens.
        outside = by_api.keys() - {entry.name for entry in inventory}
        if outside:
            from .api_discovery import public_api_surface
            unknown = outside - public_api_surface(cfg, override_filter="all")
            if unknown:
                return ["Unknown API IDs in execute.required_tools_by_api: " + ", ".join(sorted(unknown))]
        scoped = [tool for entry in selected for tool in by_api.get(entry.name, ())]
        tools = list(dict.fromkeys(tools + scoped))
    if not imports and not tools:
        return []
    command = ex["command"]
    if cfg.language.lower() != "python" or "{test_file}" not in command:
        return ["Declared requirements need a Python launcher using {test_file}"]
    work = (cfg.root / ex.get("work_dir", ".aideal_exec")).resolve()
    marker = "__AIDEAL_DEPENDENCIES__ "
    probe = f"""import importlib, json, shutil
issues = []
for name in {imports!r}:
    try:
        importlib.import_module(name)
    except Exception as exc:
        issues.append("Cannot import " + name + " (" + type(exc).__name__ + ")")
for tool in {tools!r}:
    if not shutil.which(tool):
        issues.append("Missing executable " + tool)
print({marker!r} + json.dumps(issues))
"""
    work.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="preflight-", dir=work) as folder:
        path = Path(folder) / "check_dependencies.py"
        path.write_text(probe, encoding="utf-8")
        command = (command.replace("{test_file}", str(path))
                   .replace("{work}", folder).replace("{root}", str(cfg.root)))
        try:
            result = _run_setup_command(command, cwd=path.parent, guard_dir=work, env=dict(os.environ),
                                        timeout=int(ex.get("timeout_seconds") or 60))
        except subprocess.TimeoutExpired:
            return ["Python dependency check timed out"]
    records = [line[len(marker):] for line in result.stdout.splitlines() if line.startswith(marker)]
    if result.returncode or len(records) != 1:
        return [f"Python dependency check did not complete (exit {result.returncode})"]
    try:
        issues = json.loads(records[0])
        if isinstance(issues, list) and all(isinstance(msg, str) for msg in issues):
            return issues
    except ValueError:
        pass
    return ["Invalid Python dependency check result"]


def _discover_fixtures(cfg: AidealConfig, ex: dict) -> dict[str, str]:
    """Convention over config: when `sample_data` isn't set, build the typed
    catalog by scanning `fixtures_dir` (default 'fixtures/').

      top-level FILES  -> typed file bindings  (raster_tif, vector_geojson, ...)
      top-level FOLDERS -> typed *_dir bindings (raster_dir, vector_dir,
                           table_dir), keyed by the data they contain — for
                           folder-of-tiles / multi-file datasets.

    First file/folder of each type wins. Lets a user drop sample files OR data
    folders in fixtures/ instead of authoring the catalog by hand."""
    sub = ex.get("fixtures_dir", "fixtures")
    root = (cfg.root / sub)
    found: dict[str, str] = {}
    if not root.is_dir():
        return found
    for p in sorted(root.iterdir()):
        if p.is_file():                                   # single-file inputs
            name = _FIXTURE_TYPES.get(p.suffix.lower())
            if name:
                found.setdefault(name, str(p.resolve()))
        elif p.is_dir():                                  # folder-of-data inputs
            kinds = {k for f in p.rglob("*") if f.is_file()
                     for k in (_kind_of(f.suffix),) if k}
            for kind in sorted(kinds):
                found.setdefault(f"{kind}_dir", str(p.resolve()))
    return found


def _base_type(t: str) -> str:
    """Head type name, generics and package path stripped:
    'RDD[ITile[T]]' -> 'RDD', 'JavaRasterRDD[T]' -> 'JavaRasterRDD',
    'edu.ucr...cg.SpatialRDD' -> 'SpatialRDD', '' -> ''."""
    t = (t or "").strip().split("[")[0].strip()
    m = re.match(r"[A-Za-z_][\w.]*", t)
    return m.group(0).split(".")[-1] if m else ""


def _consumed_type_counts(cfg: AidealConfig) -> dict:
    """How many public defs accept each base type as a PARAMETER — i.e. what the
    library's operations actually need loaded, weighted by demand. A reader whose
    return type has count 0 feeds nothing (a shadow reader, e.g. a Java* wrapper);
    a high count means many ops consume it. Codebase-agnostic: no hardcoded names."""
    from collections import Counter
    from .readme_agent import public_api_details
    c: Counter = Counter()
    for d in public_api_details(cfg):
        if (d.get("visibility") == "public" or d.get("public_exposure_established")):
            for p in (d.get("params") or []):
                b = _base_type(p.get("type", ""))
                if b:
                    c[b] += 1
    return dict(c)


def _useful_readers(names: list, ret_of: dict, counts: dict) -> list:
    """Order reader NAMES by how many documented ops consume each reader's return
    type (desc); drop readers whose return type is consumed by nothing. Returns []
    when there's no type signal, so the caller falls back to the raw candidates —
    this is what makes the Scala mixin reader (return feeds many ops) beat a Java
    wrapper (return feeds none) on a name collision, with no 'Java' rule."""
    scored = [(counts.get(ret_of.get(n, ""), 0), n) for n in names]
    return [n for s, n in sorted(scored, key=lambda sn: -sn[0]) if s > 0]


def _drop_unconsumed_lines(code: str, counts: dict) -> str:
    """Belt-and-suspenders: drop any generated `val x: T = ...` whose type T is
    consumed by no documented op (e.g. the model still reached for a Java wrapper)."""
    if not counts:
        return code
    kept = []
    for ln in code.splitlines():
        m = re.match(r"\s*val\s+\w+\s*:\s*([^=]+?)\s*=", ln)
        if m and _base_type(m.group(1)) and counts.get(_base_type(m.group(1)), 0) == 0:
            continue
        kept.append(ln)
    return "\n".join(kept).strip()


def _resolve_preamble(cfg: AidealConfig, ex: dict, sample_data: dict) -> str:
    """Return the typed-input preamble. `preamble: auto` LLM-generates it ONCE
    (cached to docs/preamble.scala) from the codebase's own documented reader
    APIs — so NO human writes Scala. A literal string is used as-is (still
    supported). Any failure (no key/profile) degrades to '' so the model just
    writes its own I/O guided by io_hints.

    Hardened grounding: readers are ranked by how many documented ops CONSUME their
    return type, shadow readers (return type consumed by nothing — the classic
    JavaRasterRDD/JavaSpatialRDD wrappers) are dropped, the model is told the target
    consumed types explicitly, and any generated line binding to an unconsumed type
    is filtered out. This is the general fix for the reader name-collision that made
    `auto` load Java wrappers and force snippets to invent .toRDD/.toRasterRDD."""
    raw = (ex.get("preamble", "") or "")
    if raw.strip().lower() != "auto":
        return raw.strip()
    cache = cfg.llm_readme.parent / "preamble.scala"
    if cache.exists():
        return cache.read_text(encoding="utf-8").strip()
    try:
        from .llm import invoke_text
        from .readme_agent import parse_readme, public_api_details
        from .profile import require_profile
        require_profile(cfg)
        counts = _consumed_type_counts(cfg)
        ret_of = {target_key(d): _base_type(d.get("returns", "")) for d in public_api_details(cfg)}
        cands = [e for e in parse_readme(cfg.llm_readme)
                 if re.search(r"read|geoTiff|geojson|load|shapefile|spatialFile|wkt|import", e.name, re.I)]
        useful_names = _useful_readers([e.name for e in cands], ret_of, counts)
        by_name = {e.name: e for e in cands}
        readers = ([by_name[n] for n in useful_names] or cands)[:8]
        target_set = sorted({ret_of.get(e.name, "") for e in readers if ret_of.get(e.name)})
        targets = ", ".join(target_set) or "the library's core input types"
        kinds = ", ".join(sorted(sample_data))
        system = (f"You write {cfg.language} that loads sample inputs into typed variables, "
                  "using ONLY the reader APIs documented below. Output only code, no fences, "
                  "one `val <name>: <Type> = <reader>(<pathVar>)` per usable input. Load into the "
                  f"types the library's operations CONSUME ({targets}); do NOT use a reader that "
                  "returns a type not in that list (e.g. a Java* wrapper the operations don't accept).")
        user = (f"Path variables in scope: {kinds}\n\nTarget consumed types: {targets}\n\n"
                "Documented reader APIs:\n" + "\n\n".join(e.body for e in readers)
                + "\n\nWrite the load statements.")
        code = invoke_text(cfg.model_for_role("author"), system, user).strip()
        code = re.sub(r"^```\w*\n?|```$", "", code, flags=re.MULTILINE).strip()
        code = _drop_unconsumed_lines(code, counts)
        if code:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(code, encoding="utf-8")
        return code
    except Exception:
        return ""


def _resolve_io_hints(cfg: AidealConfig, ex: dict, sample_data: dict) -> str:
    """Return the I/O cheat-sheet. `io_hints: auto` LLM-generates it ONCE (cached
    to docs/io_hints.txt) from the codebase's own documented reader/writer APIs —
    so NO human writes it. A literal string is used as-is. Degrades to '' on any
    failure (no key/profile)."""
    raw = (ex.get("io_hints", "") or "")
    if raw.strip().lower() != "auto":
        return raw.strip()
    cache = cfg.llm_readme.parent / "io_hints.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8").strip()
    try:
        from .llm import invoke_text
        from .readme_agent import parse_readme, public_api_details
        from .profile import require_profile
        require_profile(cfg)
        # rank reader/writer entries by how many documented ops consume their return
        # type (central readers like `shapefile` float up) BEFORE the cap, so a
        # high-index-but-central reader isn't truncated away — the bug that made
        # io_hints miss `shapefile` (past the first 12) and always suggest geojson.
        counts = _consumed_type_counts(cfg)
        ret_of = {target_key(d): _base_type(d.get("returns", "")) for d in public_api_details(cfg)}
        cand = [e for e in parse_readme(cfg.llm_readme)
                if re.search(r"read|write|save|load|geoTiff|geojson|shapefile|join", e.name, re.I)]
        cand.sort(key=lambda e: -counts.get(ret_of.get(e.name, ""), 0))
        entries = [e.body for e in cand[:12]]
        system = (f"From the documented APIs below, write a SHORT I/O cheat-sheet for a coder using this "
                  f"{cfg.language} library: how to load each input type, how to write output, and any "
                  "static-object-vs-instance-method gotchas. 4-6 concrete lines with real call forms. No fences.")
        user = "Documented APIs:\n\n" + "\n\n".join(entries)
        txt = invoke_text(cfg.model_for_role("author"), system, user).strip()
        if txt:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(txt, encoding="utf-8")
        return txt
    except Exception:
        return ""


def _execute_sample_data(cfg: AidealConfig, ex: dict) -> tuple[dict[str, str], str, list[str]]:
    """Resolve sample-data bindings for prompts/scaffolds. Uses the configured
    `sample_data` if present; otherwise auto-discovers a `fixtures/` folder.
    Always provides an `output_dir` binding so write APIs have a target.

    Returns (sample_data, available_inputs, warnings). `warnings` flags typed inputs
    whose path is missing or whose extension contradicts the binding's declared type
    (see _validate_sample_data); they're also echoed to stderr so a mis-pinned input is
    obvious on the console, not buried in a downstream compile/runtime failure."""
    def _resolve(v):
        if isinstance(v, dict) and "path" in v and not {"package", "resource"}.intersection(v):
            v = v["path"]
        if isinstance(v, dict):
            package = v.get("package")
            resource = v.get("resource")
            if not package or not resource:
                raise ValueError("sample_data mapping requires both 'package' and 'resource'")
            from importlib.resources import files
            target = files(str(package)).joinpath(str(resource))
            if not target.is_file():
                raise FileNotFoundError(
                    f"package resource not found: {package}:{resource}")
            return str(target)
        if not isinstance(v, str) or not v.strip():
            raise ValueError("sample_data requires a nonempty path or package resource")
        # Even a bare filename belongs to the project. The worker runs in its
        # own directory, which can differ from the launcher's working directory.
        return v if "://" in v or v.startswith(("/", "file:")) else str((cfg.root / v).resolve())

    use_uri = ex.get("local_uris", True)

    def _as_uri(p):
        p = str(p)
        if "://" in p:
            return p
        return Path(p).as_uri() if (use_uri and p.startswith("/")) else p

    # fixtures auto-discovery is the base; explicit `sample_data` entries OVERRIDE
    # per binding — so you can pin just raster_tif and let geojson/csv auto-fill.
    configured = dict(_discover_fixtures(cfg, ex))
    configured.update(ex.get("sample_data", {}) or {})
    configured.setdefault("output_dir", ex.get("output_dir", "/tmp/aideal_apitest_out"))
    # Spark can read URI fixtures while a local writer needs a filesystem
    # path. An explicit choice affects only the isolated writable directory.
    output_format = ex.get("output_dir_format")
    if output_format not in (None, "path", "uri"):
        raise ValueError("execute.output_dir_format must be path or uri")
    sample_data = {k: _as_uri(_resolve(v)) for k, v in configured.items()}
    if output_format:
        directory = fixture_input_paths({"output": sample_data["output_dir"]})["output"]
        if directory is None:
            raise ValueError("An isolated output directory must be local")
        sample_data["output_dir"] = directory.as_uri() if output_format == "uri" else str(directory)
    available_inputs = "\n".join(f"- {k} = {p}" for k, p in sample_data.items()) or "(none configured)"
    # type/existence check on the input paths (raster_tif must be a .tif, etc.) so a
    # bad binding is caught here, not as an opaque Scala error deep in the run.
    outputs = ex.get("output_bindings") or []
    if not isinstance(outputs, list):
        raise ValueError("execute.output_bindings must be a list of sample-data names")
    warnings = _validate_sample_data({k: p for k, p in sample_data.items() if k not in outputs})
    if warnings:
        import sys
        for w in warnings:
            sys.stderr.write(f"  [sample_data] WARNING: {w}\n")
        sys.stderr.flush()
    return sample_data, available_inputs, warnings


def _owner_map(cfg: AidealConfig) -> dict:
    """name -> (owner_type, kind). owner_type is the class/object that DEFINES the
    function (Scala's one-top-level-type-per-file convention: the source file stem).
    kind is 'static' when that type is declared `object <stem>` and NOT also a
    class/trait (call as `Owner.method(...)`), else 'instance' (needs a receiver of
    type Owner: `val r: Owner = ...; r.method(...)`). Qualified class/type entries
    use 'type': their constructor records must not become same-named methods.

    This is the receiver TYPE the flat doc erases into a bare `value.method`, which
    is what sends a snippet calling the method on the wrong type (e.g. `area` on
    IFeature instead of its owner LiteGeometry). Same class grouping `organize`
    already uses — reused here to type the receiver."""
    import os
    from .readme_agent import public_api_details
    file_kind: dict[str, str] = {}
    owners: dict[str, tuple] = {}
    for d in public_api_details(cfg):
        f = d.get("file", "")
        if not f.endswith(".scala"):
            continue
        if d.get("api_id"):
            kind = d.get("owner_kind")
            if d.get("owner") and kind in ("object", "class", "trait"):
                # A constructor record represents the class/type API itself.
                # Its owner is not a receiver on which to call the class name.
                definition_kind = d.get("definition_kind") or d.get("kind")
                receiver_kind = ("type" if definition_kind in ("constructor", "class_constructor")
                                 else "static" if kind == "object" else "instance")
                owners[target_key(d)] = (d["owner"], receiver_kind)
            continue
        stem = os.path.basename(f)[:-6]
        if f not in file_kind:
            try:
                txt = (cfg.root / f).read_text(encoding="utf-8", errors="ignore")
            except Exception:
                txt = ""
            has_object = bool(re.search(rf"^\s*(?:final\s+|case\s+)?object\s+{re.escape(stem)}\b", txt, re.M))
            has_type = bool(re.search(
                rf"^\s*(?:final\s+|sealed\s+|abstract\s+|case\s+)?(?:class|trait)\s+{re.escape(stem)}\b", txt, re.M))
            file_kind[f] = "static" if (has_object and not has_type) else "instance"
        owners[target_key(d)] = (stem, file_kind[f])
    # Bare names cannot distinguish companion methods or identically named
    # methods in different types. A reviewed study may supply source-verified
    # receiver metadata; this changes prompt guidance, never library code.
    overrides = cfg.comprehension.get("owner_overrides", {})
    if not isinstance(overrides, dict):
        raise ValueError("comprehension.owner_overrides must be a mapping")
    for name, override in overrides.items():
        if name not in owners:
            raise ValueError(f"owner override names an unknown Scala API: {name!r}")
        if not isinstance(override, (list, tuple)) or len(override) != 2:
            raise ValueError(f"owner override for {name!r} must be [owner, kind]")
        owner, kind = override
        if (not isinstance(owner, str) or not re.fullmatch(
                r"[A-Za-z_$][\w$]*(?:\.[A-Za-z_$][\w$]*)*", owner)):
            raise ValueError(f"owner override for {name!r} has an invalid owner")
        if kind not in ("static", "instance"):
            raise ValueError(f"owner override for {name!r} must use static or instance")
        owners[name] = (owner, kind)
    return owners


def _receiver_hint(entry_name: str, owner_map: dict) -> str:
    """Render the receiver-typing instruction for the snippet-writer, from _owner_map."""
    own = owner_map.get(entry_name)
    if not own:
        return ""
    typ, kind = own
    if kind == "type":
        # Constructor modifiers do not establish whether the enclosing class is
        # abstract. Keep both documented construction and concrete/subclass use
        # available, without exposing source bodies or inventing a factory.
        return (f"`{entry_name}` denotes the CLASS/TYPE `{typ}`, not a method on an existing value. "
                "Use its documented construction pattern when it is directly constructible. "
                "For an abstract class or trait, use a documented concrete implementation or "
                "a valid subclass instead of directly instantiating the abstract type. "
                "Do not call the class name as a same-named instance method.")
    call_name = entry_name.split(":", 1)[1].rsplit(".", 1)[-1] if ":" in entry_name else entry_name
    if kind == "static":
        return f"`{entry_name}` is a STATIC method on object `{typ}` — call it as `{typ}.{call_name}(...)`."
    return (f"`{entry_name}` is an INSTANCE method on `{typ}` — you need a value of type `{typ}` to "
            f"call it on (obtain one from a preloaded input, or from a sibling method that returns / "
            f"constructs a `{typ}`), then call `.{call_name}` on it. Do NOT call it on an unrelated type.")
