"""Fail-closed preparation of source-hint authoring requests.

This stage performs no model call, source edit, library execution, treatment
installation, or evaluation. It attributes Original R0 development failures to
an actual runtime source frame, exposes a bounded source window, and prepares
small immutable request previews for human review. A later stage may send the
requests; a still later stage must run the four paired controls before any hint
can be installed.

The author model never writes arbitrary source. It may only describe a message
suffix for an already located exception. ``render_message_only_patch`` locally
constructs that one-span edit and proves that every other source byte is
unchanged. This also permits a narrow class of dynamic messages (Python
f-strings and Scala ``s"..."`` strings) without permitting new guards or checks.
"""

from __future__ import annotations

import ast
from collections import Counter
import json
import math
import os
from pathlib import Path
import re
import subprocess

from .ablation import bind, bytes_sha256, digest, load, seal_record, verify_artifact
from .execution import atomic_json, invoke, ownership


SCHEMA = "aideal.source_hint_authoring.v1"
REQUEST_SCHEMA = "aideal.source_hint_authoring_request.v1"
PROMPT = Path(__file__).resolve().parents[1] / "prompts/source_hint_authoring.md"
MAX_DIAGNOSTIC_CHARS = 8_000
MAX_PROGRAM_CHARS = 12_000
MAX_SOURCE_WINDOW_CHARS = 12_000
MARKER = "[AIDEAL fix:"


def _git(root, *args):
    """Run one read-only Git query without repository redirection overrides."""
    forbidden = (
        "GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
        "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_COUNT")
    if any(os.environ.get(key) for key in forbidden):
        raise ValueError("Unset Git repository/index/config overrides")
    process = subprocess.run(
        ["git", "-C", str(root), "-c", "core.hooksPath=/dev/null",
         "-c", "core.fsmonitor=false", "--literal-pathspecs", *args],
        text=True, capture_output=True)
    if process.returncode:
        raise ValueError(process.stderr.strip() or "Git query failed")
    return process.stdout.strip()


def _baseline(root, revision):
    """Require the exact clean pinned source revision used for authoring."""
    root = Path(root).resolve(strict=True)
    if (_git(root, "rev-parse", "--show-toplevel") != str(root)
            or _git(root, "rev-parse", "HEAD") != revision
            or _git(root, "status", "--porcelain=v1", "--untracked-files=all")):
        raise ValueError("Authoring source is not the exact clean pinned revision")
    return root


def _artifact(ref, *, within=None):
    """Resolve one unchanged artifact, optionally constrained to a directory."""
    if not isinstance(ref, dict) or not verify_artifact(ref):
        raise ValueError("Missing or changed authoring evidence")
    path = Path(ref["path"]).resolve(strict=True)
    if within is not None and not path.is_relative_to(Path(within).resolve(strict=True)):
        raise ValueError("Authoring evidence escaped its recorded root")
    return path


def _manifest(path):
    """Read the exact zero-call authoring manifest and its clean source."""
    path = Path(path).resolve(strict=True)
    value = load(path)
    required = {
        "schema_version", "library_id", "source_root", "source_revision",
        "failure_preview", "failure_ledger", "runtime_source_roots",
        "held_out_case_ids", "held_out_api_ids", "authoring",
    }
    optional = {"registered_sql_origin", "array_evidence"}
    if (not isinstance(value, dict) or not required <= set(value)
            or set(value) - required - optional or value["schema_version"] != 1):
        raise ValueError("Expected source-hint authoring manifest schema_version 1")
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", str(value["library_id"])) is None:
        raise ValueError("Unsafe library_id")
    if re.fullmatch(r"[0-9a-f]{40}", str(value["source_revision"])) is None:
        raise ValueError("source_revision must be an exact Git commit")
    root = _baseline(value["source_root"], value["source_revision"])
    for field in ("held_out_case_ids", "held_out_api_ids"):
        values = value[field]
        if (not isinstance(values, list) or len(values) != len(set(values))
                or any(not isinstance(item, str) or not item for item in values)):
            raise ValueError(f"{field} must contain distinct explicit IDs")
    settings = value["authoring"]
    if (not isinstance(settings, dict) or set(settings) != {
            "model", "max_cases_per_batch", "max_batch_input_characters",
            "max_output_tokens_per_call", "temperature"}):
        raise ValueError("Authoring settings use an unknown schema")
    if (not isinstance(settings["model"], str) or not settings["model"]
            or type(settings["max_cases_per_batch"]) is not int
            or not 1 <= settings["max_cases_per_batch"] <= 8
            or type(settings["max_batch_input_characters"]) is not int
            or not 4_000 <= settings["max_batch_input_characters"] <= 100_000
            or type(settings["max_output_tokens_per_call"]) is not int
            or not 256 <= settings["max_output_tokens_per_call"] <= 16_384
            or not isinstance(settings["temperature"], (int, float))
            or not 0 <= settings["temperature"] <= 1):
        raise ValueError("Unsafe authoring batch settings")
    preview = value["failure_preview"]
    ledger = value["failure_ledger"]
    if (preview is None) == (ledger is None):
        raise ValueError("Supply exactly one failure preview or blocker ledger")
    return path, value, root


def _preview(path, root, revision):
    """Open a sealed Original R0 development preview without promoting its skips."""
    path = Path(path).resolve(strict=True)
    value = load(path)
    if (value.get("sha256") != digest({k: v for k, v in value.items() if k != "sha256"})
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))
            or Path(value.get("source_root", "")).resolve() != root
            or value.get("baseline_revision") != revision
            or value.get("split") != "development"
            or value.get("condition") != "original"
            or value.get("round") != 0):
        raise ValueError("Failure preview is not sealed Original development R0 evidence")
    paths = {str(Path(ref["path"]).resolve(strict=True)) for ref in value["artifacts"]}
    return path, value, paths


def _runtime_mappings(root, mappings):
    """Resolve explicitly declared installed-source to pinned-source mappings."""
    if not isinstance(mappings, list):
        raise ValueError("runtime_source_roots must be a list")
    result = []
    for row in mappings:
        if not isinstance(row, dict) or set(row) != {"runtime_root", "source_root"}:
            raise ValueError("Unknown runtime source mapping")
        runtime = Path(row["runtime_root"]).resolve(strict=True)
        relative = Path(row["source_root"])
        source = (root / relative).resolve(strict=True)
        if (not runtime.is_dir() or relative.is_absolute() or ".." in relative.parts
                or not source.is_relative_to(root) or not source.is_dir()):
            raise ValueError("Runtime source mapping escaped a declared root")
        result.append((runtime, source))
    return result


def _python_offset(lines, line, col):
    """Convert Python's UTF-8 AST column to a character offset."""
    return sum(len(part) for part in lines[:line - 1]) + len(
        lines[line - 1].encode()[:col].decode())


def _python_function(text, relative, line, frame_name):
    """Find the unique real Python function containing a traceback line."""
    tree = ast.parse(text)
    matches = []

    def visit(node, owners=()):
        next_owners = (*owners, node.name) if isinstance(node, ast.ClassDef) else owners
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = node.end_lineno or node.lineno
            if node.lineno <= line <= end and node.name == frame_name:
                matches.append((node, owners))
            # A frame cannot belong to a lexically nested function with another
            # code object unless the traceback names that nested function.
        for child in ast.iter_child_nodes(node):
            visit(child, next_owners)

    visit(tree)
    if len(matches) != 1:
        raise ValueError("Runtime frame does not identify one Python function")
    node, owners = matches[0]
    module = Path(relative).with_suffix("").parts
    if module and module[-1] == "__init__":
        module = module[:-1]
    qualified = ".".join((*module, *owners, node.name))
    return node, f"{relative}:{node.lineno}:{qualified}"


def _python_message_site(text, relative, line, frame_name):
    """Locate a literal or f-string exception argument at the traceback line."""
    function, function_id = _python_function(text, relative, line, frame_name)

    def walk(node):
        yield node
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                      ast.ClassDef, ast.Lambda)):
                yield from walk(child)

    raises = [node for node in walk(function) if isinstance(node, ast.Raise)
              and node.lineno <= line <= (node.end_lineno or node.lineno)]
    if len(raises) != 1:
        raise ValueError("Python frame is not an existing explicit raise")
    call = raises[0].exc
    if (not isinstance(call, ast.Call) or len(call.args) != 1 or call.keywords
            or not isinstance(call.func, (ast.Name, ast.Attribute))):
        raise ValueError("Only one-argument exception construction is supported")
    expression = call.args[0]
    if isinstance(expression, ast.Constant) and isinstance(expression.value, str):
        kind = "python_literal"
    elif isinstance(expression, ast.JoinedStr):
        kind = "python_fstring"
    elif (isinstance(expression, ast.Call) and not expression.keywords
          and isinstance(expression.func, ast.Attribute)
          and expression.func.attr == "format"
          and isinstance(expression.func.value, (ast.Constant, ast.JoinedStr))
          and (not isinstance(expression.func.value, ast.Constant)
               or isinstance(expression.func.value.value, str))):
        # ``str.format`` is a string-producing expression. Wrapping that exact
        # expression and appending a constant evaluates every original format
        # argument once and in the same order; no guard or valid path changes.
        kind = "python_format_string"
    else:
        raise ValueError("Python exception message is not a proven string expression")
    lines = text.splitlines(keepends=True)
    start = _python_offset(lines, expression.lineno, expression.col_offset)
    end = _python_offset(lines, expression.end_lineno, expression.end_col_offset)
    original = text[start:end]
    if not original or MARKER in original:
        raise ValueError("Exception message is empty or already annotated")
    return {
        "function_id": function_id, "declaration_line": function.lineno,
        "error_line": line, "message_kind": kind, "message_start": start,
        "message_end": end, "message_expression": original,
        "exception_statement": ast.get_source_segment(text, raises[0]) or "",
    }


def _masked_jvm(text):
    """Hide comments/literals while preserving offsets; reject hard syntax."""
    if '"""' in text or re.search(r"\\u+[0-9a-fA-F]{4}", text):
        raise ValueError("Text blocks and Unicode source escapes are unsupported")
    tokens = r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''
    return re.sub(tokens, lambda m: re.sub(r"[^\n]", " ", m[0]), text)


def _balanced_end(masked, start, opening="(", closing=")"):
    depth = 0
    for index in range(start, len(masked)):
        if masked[index] == opening:
            depth += 1
        elif masked[index] == closing:
            depth -= 1
            if depth == 0:
                return index
    raise ValueError("Unbalanced source expression")


def _jvm_declaration(text, relative, line, frame_owner):
    """Bind a JVM frame to one enclosing braced method declaration."""
    method = frame_owner.rsplit(".", 1)[-1]
    method = method.split("$", 1)[0]
    if not method or method in {"<init>", "<clinit>"}:
        raise ValueError("Constructor and synthetic JVM frames are unsupported")
    masked = _masked_jvm(text)
    lines = text.splitlines(keepends=True)
    target = sum(len(part) for part in lines[:line - 1])
    patterns = [
        re.compile(r"\bdef\s+" + re.escape(method)
                   + r"\b[^={;]*(?:=\s*)?\{", re.M),
        # Exclude the preceding member's delimiter and blank lines from the ID.
        re.compile(r"(?:^|(?<=[;{}]))[ \t]*(?:public|protected|private|static|final|synchronized|"
                   r"abstract|native|default|[\w.$<>\[\],?]+\s+)+"
                   + re.escape(method) + r"\s*\([^;{}]*\)\s*(?:throws\s+[^{}]+)?\{", re.M),
    ]
    candidates = []
    for pattern in patterns:
        for match in pattern.finditer(masked):
            brace = masked.find("{", match.start(), match.end())
            if brace < 0:
                continue
            try:
                end = _balanced_end(masked, brace, "{", "}")
            except ValueError:
                continue
            if brace < target < end:
                declaration_line = text.count("\n", 0, match.start()) + 1
                candidates.append((declaration_line, end))
    candidates = list(dict.fromkeys(candidates))
    if len(candidates) != 1:
        raise ValueError("JVM frame does not identify one braced function")
    declaration_line, _ = candidates[0]
    return method, declaration_line, f"{relative}:{declaration_line}:{method}"


def _jvm_message_site(text, relative, line, frame_owner):
    """Locate a one-argument literal or Scala interpolated throw message."""
    method, declaration_line, function_id = _jvm_declaration(
        text, relative, line, frame_owner)
    lines = text.splitlines(keepends=True)
    line_start = sum(len(part) for part in lines[:line - 1])
    line_end = line_start + len(lines[line - 1])
    masked = _masked_jvm(text)
    match = re.search(r"\bthrow\s+new\s+[\w.$]+\s*\(", masked[line_start:line_end])
    if match is None:
        raise ValueError("JVM frame is not an existing explicit throw")
    opening = line_start + match.end() - 1
    closing = _balanced_end(masked, opening)
    expression_start = opening + 1
    while expression_start < closing and text[expression_start].isspace():
        expression_start += 1
    expression_end = closing
    while expression_end > expression_start and text[expression_end - 1].isspace():
        expression_end -= 1
    expression = text[expression_start:expression_end]
    # A top-level comma would add a cause or second constructor argument.
    depth = 0
    for char in masked[expression_start:expression_end]:
        depth += char in "([{"
        depth -= char in ")]}"
        if char == "," and depth == 0:
            raise ValueError("Multiple exception arguments are unsupported")
    if re.fullmatch(r'"(?:\\.|[^"\\\n])*"', expression):
        kind = "jvm_literal"
    elif Path(relative).suffix == ".scala" and re.fullmatch(
            r's"(?:\\.|[^"\\\n])*"', expression):
        kind = "scala_interpolated"
    else:
        raise ValueError("JVM exception message is not a proven string expression")
    if MARKER in expression:
        raise ValueError("Exception message is already annotated")
    return {
        "function_id": function_id, "declaration_line": declaration_line,
        "error_line": line, "message_kind": kind,
        "message_start": expression_start, "message_end": expression_end,
        "message_expression": expression,
        "exception_statement": text[line_start:closing + 1].strip(),
        "frame_method": method,
    }


def _rust_lexical_tokens(text):
    """Return code-aware Rust comments, characters, and standard strings.

    A regular expression cannot safely tokenize Rust here: a quote in a line
    comment can otherwise pair with a later error literal and hide executable
    source.  This small scanner recognizes only the lexical forms needed for
    the message proof and rejects unsupported or unterminated forms.
    """
    tokens, index, size = [], 0, len(text)

    def add(kind, start, end):
        tokens.append({"kind": kind, "start": start, "end": end,
                       "text": text[start:end]})

    while index < size:
        if text.startswith("//", index):
            end = text.find("\n", index + 2)
            end = size if end < 0 else end
            add("comment", index, end)
            index = end
            continue
        if text.startswith("/*", index):
            end = text.find("*/", index + 2)
            nested = text.find("/*", index + 2, end if end >= 0 else size)
            if end < 0 or nested >= 0:
                raise ValueError("Nested or unterminated Rust block comment is unsupported")
            end += 2
            add("comment", index, end)
            index = end
            continue
        raw = re.match(r"(?:br|r)#+?\"|(?:br|r)\"", text[index:])
        if raw is not None:
            raise ValueError("Rust raw strings require a dedicated lexer")
        byte = text.startswith('b"', index)
        if text[index] == '"' or byte:
            start = index
            index += 2 if byte else 1
            while index < size:
                if text[index] == "\\":
                    index += 2
                    continue
                if text[index] == '"':
                    index += 1
                    add("byte_string" if byte else "string", start, index)
                    break
                index += 1
            else:
                raise ValueError("Unterminated Rust string literal")
            continue
        # Treat only a complete one-codepoint character as a literal.  An
        # apostrophe without the immediate closing quote is a Rust lifetime.
        char_start = index + 1 if text.startswith("b'", index) else index
        if char_start < size and text[char_start] == "'":
            cursor = char_start + 1
            cursor += 2 if cursor < size and text[cursor] == "\\" else 1
            if cursor < size and text[cursor] == "'":
                end = cursor + 1
                add("character", index, end)
                index = end
                continue
        index += 1
    return tokens


def _masked_rust(text):
    """Hide ordinary Rust comments and literals while preserving offsets.

    Raw strings and nested block comments are deliberately rejected.  They are
    valid Rust, but accepting them without a full lexer would make the
    message-only byte proof ambiguous.
    """
    tokens = _rust_lexical_tokens(text)
    pieces, cursor = [], 0
    for token in tokens:
        pieces.extend((text[cursor:token["start"]],
                       re.sub(r"[^\n]", " ", token["text"])))
        cursor = token["end"]
    pieces.append(text[cursor:])
    return "".join(pieces)


def _rust_declaration(text, relative, line, frame_owner=None):
    """Bind a Rust source location to one enclosing braced function."""
    masked = _masked_rust(text)
    lines = text.splitlines(keepends=True)
    if not 1 <= line <= len(lines):
        raise ValueError("Rust frame line is outside the source file")
    target = sum(len(part) for part in lines[:line - 1])
    expected = None
    if frame_owner:
        expected = frame_owner.rsplit("::", 1)[-1]
        expected = expected.split("<", 1)[0]
        if expected in {"{{closure}}", "{{async}}", ""}:
            expected = None
    pattern = re.compile(
        r"(?:^|[;{}])\s*(?:pub(?:\([^)]*\))?\s+)?(?:const\s+)?"
        r"(?:async\s+)?(?:unsafe\s+)?(?:extern\s+\"[^\"]+\"\s+)?"
        r"fn\s+([A-Za-z_]\w*)\b[^;{}]*\{", re.M)
    candidates = []
    for match in pattern.finditer(masked):
        name = match[1]
        if expected is not None and name != expected:
            continue
        brace = masked.find("{", match.start(), match.end())
        try:
            end = _balanced_end(masked, brace, "{", "}")
        except ValueError:
            continue
        if brace < target <= end:
            declaration_line = text.count("\n", 0, match.start()) + 1
            candidates.append((name, declaration_line, brace, end))
    candidates = list(dict.fromkeys(candidates))
    if not candidates:
        raise ValueError("Rust frame does not identify one braced function")
    # Rust permits an item function inside another function.  A source-only
    # attribution has no backtrace owner, so select the unique innermost
    # declaration containing the error site.  When an owner was supplied, the
    # name filter above still requires exactly one matching declaration.
    if expected is None:
        inner_brace = max(row[2] for row in candidates)
        candidates = [row for row in candidates if row[2] == inner_brace]
    if len(candidates) != 1:
        raise ValueError("Rust frame does not identify one braced function")
    name, declaration_line, _, _ = candidates[0]
    return name, declaration_line, f"{relative}:{declaration_line}:{name}"


_RUST_ERROR_MACROS = (
    "exec_err", "plan_err", "internal_err", "not_impl_err",
    "exec_datafusion_err", "plan_datafusion_err", "sedona_internal_err",
    "sedona_internal_datafusion_err",
)


def _rust_invocations(text):
    """Yield supported Rust error expressions and their first format literal."""
    tokens = _rust_lexical_tokens(text)
    masked = _masked_rust(text)
    names = "|".join(map(re.escape, _RUST_ERROR_MACROS))
    patterns = [
        ("rust_error_macro", re.compile(rf"\b(?:{names})!\s*\(")),
        ("rust_datafusion_error", re.compile(
            r"\bDataFusionError::(?:Execution|Plan|Configuration|Internal|NotImplemented)\s*\(")),
    ]
    for form, pattern in patterns:
        for match in pattern.finditer(masked):
            opening = masked.find("(", match.start(), match.end())
            try:
                closing = _balanced_end(masked, opening)
            except ValueError:
                continue
            body_start = opening + 1
            body_end = closing
            token = next((token for token in tokens
                          if body_start <= token["start"] and token["end"] <= body_end
                          and token["kind"] in {"string", "byte_string"}), None)
            if token is None:
                continue
            # A supported error macro takes the format literal as its first
            # argument.  This excludes strings nested in an arbitrary helper
            # call and strings that appear only inside comments.
            prefix = masked[body_start:token["start"]].strip()
            if form == "rust_error_macro" and prefix:
                continue
            # For direct DataFusion variants, accept either a direct literal or
            # a format!(literal, ...) expression.  Arbitrary constructors fail.
            if (form == "rust_datafusion_error" and prefix
                    and re.fullmatch(r"format\s*!\s*\(", prefix) is None):
                continue
            yield {
                "form": form, "start": match.start(), "end": closing + 1,
                "message_start": token["start"], "message_end": token["end"],
                "message_expression": token["text"],
            }


def _rust_message_site(text, relative, line, frame_owner=None):
    """Locate one standard Rust format literal at a proven error expression."""
    name, declaration_line, function_id = _rust_declaration(
        text, relative, line, frame_owner)
    lines = text.splitlines(keepends=True)
    target = sum(len(part) for part in lines[:line - 1])
    target_end = target + len(lines[line - 1])
    matches = [row for row in _rust_invocations(text)
               if row["start"] < target_end and target < row["end"]]
    if len(matches) != 1:
        raise ValueError("Rust frame is not one supported existing error expression")
    row = matches[0]
    expression = row["message_expression"]
    if expression.startswith('b"'):
        raise ValueError("Byte-string diagnostics are unsupported")
    if MARKER in expression:
        raise ValueError("Rust diagnostic is already annotated")
    return {
        "function_id": function_id, "declaration_line": declaration_line,
        "error_line": line, "message_kind": "rust_format_literal",
        "message_start": row["message_start"], "message_end": row["message_end"],
        "message_expression": expression,
        "exception_statement": text[row["start"]:row["end"]].strip(),
        "frame_method": name, "rust_error_form": row["form"],
    }


def _map_python(path, root, mappings):
    """Map a traceback path to pinned source, requiring complete byte equality."""
    resolved = Path(path).resolve(strict=True)
    if resolved.is_relative_to(root):
        return resolved, None
    for runtime, source in mappings:
        if resolved.is_relative_to(runtime):
            counterpart = (source / resolved.relative_to(runtime)).resolve(strict=True)
            if (not counterpart.is_relative_to(root) or not counterpart.is_file()
                    or bind(resolved)["sha256"] != bind(counterpart)["sha256"]):
                raise ValueError("Installed runtime source differs from pinned source")
            return counterpart, bind(resolved)
    raise ValueError("Python frame is outside explicit source mappings")


def _map_jvm(filename, owner, root):
    """Map a JVM source filename using its package/owner suffix, without guessing."""
    if not re.fullmatch(r"[\w$]+\.(?:java|scala)", filename):
        raise ValueError("Invalid JVM source filename")
    package, _, cls = owner.rsplit(".", 1)[0].rpartition(".")
    stem = Path(filename).stem
    if cls != stem and not cls.startswith(stem + "$"):
        raise ValueError("JVM frame owner does not match the source filename")
    suffix = package.replace(".", "/") + "/" + filename if package else filename
    # _git uses --literal-pathspecs. Match package suffixes in the index
    # ourselves, without interpreting any frame text as a Git pattern.
    tracked = _git(root, "ls-files", "-z").split("\0")
    candidates = [root / item for item in tracked
                  if item == suffix or item.endswith("/" + suffix)]
    if len(candidates) != 1:
        raise ValueError("JVM frame source file is absent or ambiguous")
    source = candidates[0]
    if source.resolve(strict=True) != source or not source.is_file():
        raise ValueError("JVM source must be a regular file without symlinks")
    return source


def _map_rust(location, root):
    """Map an exact Rust backtrace path into the pinned tracked checkout."""
    path = Path(location)
    if path.is_absolute():
        resolved = path.resolve(strict=True)
        if resolved.is_relative_to(root) and resolved.suffix == ".rs":
            return resolved
        raise ValueError("Rust frame is outside the pinned source root")
    normalized = Path(str(path).removeprefix("./"))
    if normalized.is_absolute() or ".." in normalized.parts or normalized.suffix != ".rs":
        raise ValueError("Unsafe Rust frame path")
    exact = (root / normalized).resolve()
    candidates = []
    if exact.is_file() and exact.is_relative_to(root):
        candidates.append(exact)
    if not candidates:
        tracked = _git(root, "ls-files", "--", f"*{normalized.name}").splitlines()
        candidates = [(root / item).resolve() for item in tracked
                      if item == normalized.as_posix()
                      or item.endswith("/" + normalized.as_posix())]
    candidates = list(dict.fromkeys(candidates))
    if len(candidates) != 1:
        raise ValueError("Rust frame source file is absent or ambiguous")
    return candidates[0]


def _source_frames(diagnostic):
    """Return ordered Python, JVM, and explicit Rust runtime frames."""
    frames = []
    for match in re.finditer(
            r'^\s*File "([^"]+)", line (\d+), in ([\w<>]+)\s*$', diagnostic, re.M):
        frames.append((match.start(), "python", match[1], int(match[2]), match[3]))
    for match in re.finditer(r"^\s*at ([\w.$]+)\(([^():]+):(\d+)\)\s*$", diagnostic, re.M):
        frames.append((match.start(), "jvm", match[2], int(match[3]), match[1]))
    # Common Rust backtrace form: an owner line followed by `at path.rs:L:C`.
    for match in re.finditer(
            r"^\s*\d+:\s+([^\n]+)\n\s+at\s+(.+?\.rs):(\d+)(?::\d+)?\s*$",
            diagnostic, re.M):
        frames.append((match.start(), "rust", match[2], int(match[3]), match[1].strip()))
    # Also accept an explicitly recorded single-line Rust source frame.
    for match in re.finditer(
            r"^\s*at\s+(.+?\.rs):(\d+)(?::\d+)?(?:\s+in\s+([\w:<>]+))?\s*$",
            diagnostic, re.M):
        frames.append((match.start(), "rust", match[1], int(match[2]), match[3] or ""))
    # The single-line Rust pattern also matches the second line of the common
    # two-line backtrace form.  Keep one source location and prefer the record
    # that carries its function owner.
    unique = {}
    for frame in sorted(frames):
        position, language, location, line, owner = frame
        key = language, location, line
        previous = unique.get(key)
        if previous is None or (owner and not previous[4]):
            unique[key] = (position, language, location, line, owner)
    return sorted(unique.values())


def _window(text, declaration_line, error_line):
    """Return a bounded exact source window containing declaration and error."""
    lines = text.splitlines(keepends=True)
    start = max(1, min(declaration_line, error_line) - 8)
    end = min(len(lines), max(declaration_line, error_line) + 24)
    value = "".join(lines[start - 1:end])
    if len(value) > MAX_SOURCE_WINDOW_CHARS:
        raise ValueError("Required source window exceeds authoring ceiling")
    return value, start, end


def _diagnostic_excerpt(diagnostic, _frame_position):
    """Keep exact diagnostic headline/final-error lines, without stack paths.

    Full diagnostics remain hash-bound evidence. The author request only needs
    the emitted error text; the already parsed failing-function record carries
    the source path and line. This removes unrelated infrastructure paths while
    preserving each selected line byte-for-byte.
    """
    segments, offset = [], 0
    for line in diagnostic.splitlines(keepends=True):
        end = offset + len(line)
        content = line.rstrip("\r\n")
        if ("__RUN_ERR__" in content
                or re.match(r"^\s*(?:[\w.$]+)?(?:Error|Exception):\s*.+", content)):
            segments.append((offset, end, line))
        offset = end
    # Preserve order but remove repeated identical diagnostic lines.
    unique = []
    for start, end, line in segments:
        if line not in [row[2] for row in unique]:
            unique.append((start, end, line))
    if not unique:
        end = min(len(diagnostic), MAX_DIAGNOSTIC_CHARS)
        unique = [(0, end, diagnostic[:end])]
    excerpt = "".join(row[2] for row in unique)
    if len(excerpt) > MAX_DIAGNOSTIC_CHARS:
        raise ValueError("Distilled diagnostic exceeds authoring ceiling")
    return excerpt, [[row[0], row[1]] for row in unique]


def _program_excerpt(code, target):
    """Keep an exact bounded program slice around the requested target name."""
    if len(code) <= MAX_PROGRAM_CHARS:
        return code, 0, len(code)
    needle = str(target.get("qualified_name") or target.get("api_id") or "").rsplit(".", 1)[-1]
    at = code.find(needle) if needle else -1
    at = at if at >= 0 else len(code) // 2
    start = max(0, at - MAX_PROGRAM_CHARS // 2)
    end = min(len(code), start + MAX_PROGRAM_CHARS)
    start = max(0, end - MAX_PROGRAM_CHARS)
    return code[start:end], start, end


def _target(request, api_id):
    """Verify and retain the frozen requested API owner/signature."""
    target = request.get("requested_target_declaration")
    if (not isinstance(target, dict) or target.get("api_id") != api_id
            or target.get("target_fingerprint") != digest(
                {k: v for k, v in target.items() if k != "target_fingerprint"})
            or not all(isinstance(target.get(k), str) for k in
                       ("qualified_name", "owner", "signature"))):
        raise ValueError("Native request lacks a bound target owner/signature")
    return {key: target.get(key) for key in (
        "api_id", "qualified_name", "owner", "signature", "parameters",
        "preferred_public_path", "source_commit", "source_tree_sha256",
        "target_fingerprint") if key in target}


def _attribute_case(row, preview_paths, root, mappings, held_cases, held_apis):
    """Attribute one skipped Original R0 failure to an editable exception site."""
    case_id, api_id = row.get("case_id"), row.get("api_id")
    if case_id in held_cases or api_id in held_apis:
        raise ValueError("held_out")
    if row.get("round") not in (None, 0) or row.get("provider_status") != "returned":
        raise ValueError("not_returned_original_r0")
    evidence = row.get("evidence")
    needed = {"provider_request", "response", "execution_process", "stdout",
              "stderr", "executed_program"}
    if not isinstance(evidence, dict) or not needed <= set(evidence):
        raise ValueError("incomplete_bound_execution_evidence")
    for ref in evidence.values():
        path = _artifact(ref)
        if str(path) not in preview_paths:
            raise ValueError("evidence_not_bound_by_preview")
    request = load(evidence["provider_request"]["path"])
    if request.get("round") != 0 or request.get("api") != api_id:
        raise ValueError("request_is_not_original_r0_target")
    target = _target(request, api_id)
    process = load(evidence["execution_process"]["path"])
    if type(process.get("exit_code")) is not int or process["exit_code"] in (0, 124):
        raise ValueError("not_a_non_timeout_runtime_failure")
    stdout = Path(evidence["stdout"]["path"]).read_text()
    stderr = Path(evidence["stderr"]["path"]).read_text()
    diagnostic = stdout + "\n" + stderr
    executed_code = Path(evidence["executed_program"]["path"]).read_text()
    # The provider response is the audience-authored program. The executed
    # scaffold contains infrastructure paths and repeated setup that do not
    # help diagnose an API requirement.
    code = Path(evidence["response"]["path"]).read_text()
    failures = []
    for position, language, location, line, frame_owner in _source_frames(diagnostic):
        try:
            runtime_ref = None
            if language == "python":
                source, runtime_ref = _map_python(location, root, mappings)
                relative = source.relative_to(root).as_posix()
                text = source.read_text()
                site = _python_message_site(text, relative, line, frame_owner)
            elif language == "jvm":
                source = _map_jvm(location, frame_owner, root)
                relative = source.relative_to(root).as_posix()
                text = source.read_text()
                site = _jvm_message_site(text, relative, line, frame_owner)
            else:
                source = _map_rust(location, root)
                relative = source.relative_to(root).as_posix()
                text = source.read_text()
                site = _rust_message_site(text, relative, line, frame_owner)
            window, window_start, window_end = _window(
                text, site["declaration_line"], site["error_line"])
            diag, diag_ranges = _diagnostic_excerpt(diagnostic, position)
            program, program_start, program_end = _program_excerpt(code, target)
            candidate = {
                "case_id": case_id,
                "requested_target": target,
                "failing_function": {
                    "function_id": site["function_id"], "path": relative,
                    "declaration_line": site["declaration_line"],
                    "error_line": site["error_line"],
                },
                "exception_site": {key: site[key] for key in (
                    "message_kind", "message_start", "message_end",
                    "message_expression", "exception_statement")},
                "source_window": window,
                "source_window_start_line": window_start,
                "source_window_end_line": window_end,
                "diagnostic_excerpt": diag,
                "diagnostic_excerpt_ranges": diag_ranges,
                "diagnostic_sha256": bytes_sha256(diagnostic.encode()),
                "failed_program_excerpt": program,
                "failed_program_excerpt_range": [program_start, program_end],
                "failed_program_sha256": bytes_sha256(code.encode()),
                "executed_program_sha256": bytes_sha256(executed_code.encode()),
                "oracle_status": "not_independently_recorded",
                "source": bind(source),
                "evidence": {key: evidence[key] for key in sorted(needed)},
                "message_edit_proof": _message_edit_proof(text, relative, site),
            }
            if runtime_ref is not None:
                candidate["runtime_source"] = runtime_ref
            return candidate
        except (ValueError, SyntaxError, OSError) as exc:
            failures.append(str(exc))
    if not failures:
        raise ValueError("no_runtime_source_frame")
    raise ValueError("no_supported_existing_exception_site: " + " | ".join(dict.fromkeys(failures)))


def _suffix(requirement_id, action):
    if re.fullmatch(r"[A-Za-z0-9_.-]+", str(requirement_id)) is None:
        raise ValueError("Unsafe requirement identifier")
    if (not isinstance(action, str) or not action.strip() or len(action) > 1_000
            or any(ord(char) < 32 for char in action)):
        raise ValueError("Guidance must be a bounded single line")
    return f" [AIDEAL fix:{requirement_id}] {action.strip()}"


def _replacement(site, suffix):
    """Construct a constant suffix while evaluating the original expression once."""
    expression = site["message_expression"]
    if site["message_kind"] in {"python_literal", "jvm_literal"}:
        # Preserve the decoded original by appending at the expression level;
        # this same form also avoids language-specific escape decoding here.
        return f"({expression}) + {json.dumps(suffix)}"
    if site["message_kind"] in {
            "python_fstring", "python_format_string", "scala_interpolated"}:
        return f"({expression}) + {json.dumps(suffix)}"
    if site["message_kind"] == "rust_format_literal":
        if not re.fullmatch(r'"(?:\\.|[^"\\\n])*"', expression):
            raise ValueError("Rust diagnostic must remain one standard string literal")
        # Rust error macros treat the first literal as a format string.  Escape
        # braces in constant guidance so they cannot become format arguments.
        escaped = (suffix.replace("\\", "\\\\").replace('"', '\\"')
                   .replace("{", "{{").replace("}", "}}"))
        return expression[:-1] + escaped + '"'
    raise ValueError("Unsupported message expression kind")


def _message_edit_proof(text, relative, site):
    """Prove a placeholder suffix changes one message-expression span only."""
    suffix = " [AIDEAL fix:proof] reviewed guidance"
    start, end = site["message_start"], site["message_end"]
    replacement = _replacement(site, suffix)
    edited = text[:start] + replacement + text[end:]
    if text[:start] != edited[:start] or text[end:] != edited[start + len(replacement):]:
        raise ValueError("Message-only reconstruction changed surrounding source")
    if Path(relative).suffix == ".py":
        ast.parse(edited)
    # JVM lexical proof: exact prefix/suffix equality, one pre-located argument,
    # unchanged throw/constructor/guard, and a constant suffix expression.
    return {
        "method": "single_exception_argument_expression_suffix",
        "original_source_sha256": bytes_sha256(text.encode()),
        "proof_candidate_sha256": bytes_sha256(edited.encode()),
        "changed_span": [start, end],
        "unchanged_prefix_sha256": bytes_sha256(text[:start].encode()),
        "unchanged_suffix_sha256": bytes_sha256(text[end:].encode()),
        "exception_class_unchanged": True,
        "guard_and_control_flow_unchanged": True,
        "original_expression_evaluated_once": True,
    }


def render_message_only_patch(source_text, relative, candidate, requirement_id, action):
    """Render one locally constrained proposal; arbitrary model patches are forbidden."""
    site = {**candidate["exception_site"],
            "message_start": candidate["exception_site"]["message_start"],
            "message_end": candidate["exception_site"]["message_end"]}
    start, end = site["message_start"], site["message_end"]
    suffix = _suffix(requirement_id, action)
    replacement = _replacement(site, suffix)
    edited = source_text[:start] + replacement + source_text[end:]
    if source_text[:start] != edited[:start] or source_text[end:] != edited[start + len(replacement):]:
        raise ValueError("Proposal changed source outside the message expression")
    if Path(relative).suffix == ".py":
        ast.parse(edited)
    return edited, {
        "changed_span": [start, end], "replacement": replacement,
        "candidate_sha256": bytes_sha256(edited.encode()),
        "source_bytes_outside_message_unchanged": True,
        "control_flow_edit_permitted": False,
    }


def _case_for_prompt(case):
    """Remove filesystem/evidence references while retaining bounded public evidence."""
    public = {key: case[key] for key in (
        "case_id", "requested_target", "failing_function", "exception_site",
        "source_window", "source_window_start_line", "source_window_end_line",
        "diagnostic_excerpt", "diagnostic_excerpt_ranges", "diagnostic_sha256",
        "failed_program_excerpt", "failed_program_excerpt_range",
        "failed_program_sha256", "executed_program_sha256", "oracle_status",
        "message_edit_proof")}
    if "array_contract" in case:
        public["array_contract"] = case["array_contract"]
    return public


def _rust_template_matches(token, message):
    """Match one emitted diagnostic to a standard Rust format literal."""
    if not re.fullmatch(r'"(?:\\.|[^"\\\n])*"', token):
        return False
    try:
        template = json.loads(token)
    except json.JSONDecodeError:
        return False
    pattern, index = [], 0
    has_literal_word = False
    while index < len(template):
        if template.startswith("{{", index):
            pattern.append(re.escape("{")); index += 2; continue
        if template.startswith("}}", index):
            pattern.append(re.escape("}")); index += 2; continue
        if template[index] == "{":
            end = template.find("}", index + 1)
            if end < 0:
                return False
            pattern.append(r".*?"); index = end + 1; continue
        has_literal_word |= template[index].isalnum()
        pattern.append(re.escape(template[index])); index += 1
    # A forwarder such as map_err(|e| plan_err!("{e}")) accepts every
    # diagnostic. Only fixed text can tie the message to this source site.
    return has_literal_word and re.fullmatch("".join(pattern), message, re.S) is not None


def _sedona_error_message(diagnostic):
    """Extract one public Sedona error message; assertions are not hint sites."""
    matches = re.findall(r"(?:^|\n)sedonadb\._lib\.SedonaError:\s*([^\n]+)", diagnostic)
    if len(matches) != 1 or not matches[0].strip():
        raise ValueError("registered_sql_failure_lacks_one_sedona_error_message")
    return matches[0].strip()


def _rust_site_for_message(text, relative, message):
    """Find exactly one supported Rust error literal that emitted `message`."""
    matches = []
    for row in _rust_invocations(text):
        if not _rust_template_matches(row["message_expression"], message):
            continue
        line = text.count("\n", 0, row["start"]) + 1
        try:
            site = _rust_message_site(text, relative, line)
        except ValueError:
            continue
        if (site["message_start"], site["message_end"]) == (
                row["message_start"], row["message_end"]):
            matches.append(site)
    if len(matches) != 1:
        raise ValueError("registered_sql_error_message_not_unique_in_bound_source")
    return matches[0]


def _registered_sql_origin(path, root, revision):
    """Open a source-bound registered-SQL origin audit without trusting docs."""
    path = Path(path).resolve(strict=True)
    value = load(path)
    if (not isinstance(value, dict) or value.get("schema") != 2
            or value.get("kind") != "registered_sql_origin_audit"
            or value.get("source_commit") != revision
            or not isinstance(value.get("records"), list)):
        raise ValueError("Registered SQL origin audit does not bind this source revision")
    records, refs = {}, [bind(path)]
    for row in value["records"]:
        if not isinstance(row, dict):
            raise ValueError("Registered SQL origin audit has a malformed record")
        api_id = row.get("api_id")
        if not isinstance(api_id, str) or api_id in records:
            raise ValueError("Registered SQL origin audit has invalid API identities")
        # A registry audit may retain a selected API whose implementation could
        # not be source-bound.  Keep that row so its own failure is rejected as
        # unsupported; do not let it block independently proven APIs.
        bindings = row.get("source_registration_bindings", [])
        if not isinstance(bindings, list):
            raise ValueError("Registered SQL origin audit has malformed bindings")
        for binding in bindings:
            if not isinstance(binding, dict):
                raise ValueError("Registered SQL origin audit has a malformed binding")
            relative = Path(binding.get("defining_file", ""))
            source = (root / relative).resolve(strict=True)
            if (relative.is_absolute() or ".." in relative.parts
                    or not source.is_relative_to(root) or source.suffix != ".rs"
                    or bind(source)["sha256"] != binding.get("source_sha256")):
                raise ValueError("Registered SQL source binding changed or escaped root")
            refs.append(bind(source))
        records[api_id] = row
    return path, records, list({ref["path"]: ref for ref in refs}.values())


def _registered_sql_attempt(row, origin, root, revision, held_cases, held_apis):
    """Attribute one ledger failure using exact attempt and Rust-origin evidence."""
    api_id = row.get("api_id")
    if api_id in held_apis:
        raise ValueError("held_out")
    attempts = row.get("attempts")
    if (row.get("status") != "fail" or not isinstance(attempts, list)
            or len(attempts) != 1):
        raise ValueError("registered_sql_failure_lacks_one_bound_attempt")
    directory = Path(attempts[0]).resolve(strict=True)
    files = {
        "provider_request": directory / "request.json",
        "provider_process": directory / "provider.json",
        "response": directory / "response.txt",
        "execution_process": directory / "execution.json",
        "stdout": directory / "stdout.txt", "stderr": directory / "stderr.txt",
        "executed_program": directory / "ApiTest.py",
    }
    if not all(path.is_file() for path in files.values()):
        raise ValueError("registered_sql_failure_attempt_is_incomplete")
    # Every file consulted below remains hash-bound in the readiness receipt,
    # including the provider status used to prove that this was a returned R0
    # answer rather than an infrastructure failure.
    evidence = {key: bind(path) for key, path in files.items()}
    request = load(files["provider_request"])
    provider = load(files["provider_process"])
    process = load(files["execution_process"])
    case_id = "registered-sql-" + digest([api_id, str(directory)])[:24]
    if case_id in held_cases:
        raise ValueError("held_out")
    if (request.get("api") != api_id or request.get("round") != 0
            or provider.get("status") != "returned"
            or type(process.get("exit_code")) is not int
            or process["exit_code"] in (0, 124)):
        raise ValueError("registered_sql_failure_is_not_returned_original_r0_runtime")
    target = _target(request, api_id)
    # Older registered-SQL requests bind the API identity and selection receipt
    # but do not repeat the source commit.  The origin audit supplies that exact
    # commit binding.  If a newer request does carry a commit, it must agree.
    if target.get("source_commit") not in (None, revision):
        raise ValueError("registered_sql_request_targets_different_source_revision")
    stdout = files["stdout"].read_text()
    stderr = files["stderr"].read_text()
    diagnostic = stdout + "\n" + stderr
    recorded = row.get("diagnostic")
    if not isinstance(recorded, str) or not recorded or recorded not in diagnostic:
        raise ValueError("registered_sql_ledger_diagnostic_differs_from_attempt")
    message = _sedona_error_message(diagnostic)
    sources = []
    for binding in origin.get("source_registration_bindings") or []:
        relative = Path(binding["defining_file"])
        source = (root / relative).resolve(strict=True)
        text = source.read_text()
        try:
            site = _rust_site_for_message(text, relative.as_posix(), message)
        except ValueError:
            continue
        sources.append((source, text, site))
    if len(sources) != 1:
        raise ValueError("registered_sql_failure_lacks_unique_bound_rust_error_site")
    source, text, site = sources[0]
    relative = source.relative_to(root).as_posix()
    window, window_start, window_end = _window(
        text, site["declaration_line"], site["error_line"])
    diag, diag_ranges = _diagnostic_excerpt(diagnostic, 0)
    code = files["response"].read_text()
    program, program_start, program_end = _program_excerpt(code, target)
    executed = files["executed_program"].read_text()
    return {
        "case_id": case_id, "requested_target": target,
        "failing_function": {
            "function_id": site["function_id"], "path": relative,
            "declaration_line": site["declaration_line"],
            "error_line": site["error_line"],
        },
        "exception_site": {key: site[key] for key in (
            "message_kind", "message_start", "message_end",
            "message_expression", "exception_statement")},
        "source_window": window, "source_window_start_line": window_start,
        "source_window_end_line": window_end,
        "diagnostic_excerpt": diag, "diagnostic_excerpt_ranges": diag_ranges,
        "diagnostic_sha256": bytes_sha256(diagnostic.encode()),
        "failed_program_excerpt": program,
        "failed_program_excerpt_range": [program_start, program_end],
        "failed_program_sha256": bytes_sha256(code.encode()),
        "executed_program_sha256": bytes_sha256(executed.encode()),
        "oracle_status": "not_independently_recorded", "source": bind(source),
        "evidence": evidence,
        "message_edit_proof": _message_edit_proof(text, relative, site),
    }


def _request(settings, library_id, number, cases, system):
    user = json.dumps({
        "library_id": library_id,
        "development_split": "original_r0",
        "held_out_content_included": False,
        "cases": [_case_for_prompt(case) for case in cases],
    }, sort_keys=True, indent=2)
    value = {
        "schema": REQUEST_SCHEMA,
        "request_id": f"{library_id}-source-hint-{number:04d}",
        "sent": False,
        "provider_calls": 0,
        "model": settings["model"],
        "temperature": settings["temperature"],
        "max_output_tokens": settings["max_output_tokens_per_call"],
        "system": system,
        "user": user,
        "case_ids": [case["case_id"] for case in cases],
        "input_characters": len(system) + len(user),
        "input_utf8_bytes": len(system.encode()) + len(user.encode()),
        "estimated_input_tokens": math.ceil((len(system) + len(user)) / 4),
        "token_estimate_formula": "ceil((system_characters + user_characters) / 4)",
    }
    if value["input_characters"] > settings["max_batch_input_characters"]:
        raise ValueError("Authoring request exceeds configured character ceiling")
    return value


def _build(manifest_path):
    """Build deterministic candidates and unsent requests entirely in memory."""
    manifest_path, manifest, root = _manifest(manifest_path)
    settings = manifest["authoring"]
    prompt = PROMPT.with_name("source_hint_array_authoring.md") if "array_evidence" in manifest else PROMPT
    system = prompt.read_text()
    artifacts = [bind(manifest_path), bind(prompt), bind(Path(__file__))]
    rejected, candidates, intake_summary = [], [], Counter()
    if manifest["failure_preview"] is not None:
        preview_path, preview, preview_paths = _preview(
            manifest["failure_preview"], root, manifest["source_revision"])
        artifacts.append(bind(preview_path))
        mappings = _runtime_mappings(root, manifest["runtime_source_roots"])
        for row in preview.get("intake", []):
            if row.get("disposition") != "no_supported_source_exception_frame":
                intake_summary[row.get("disposition", "unspecified")] += 1
                continue
            try:
                candidate = _attribute_case(
                    row, preview_paths, root, mappings,
                    set(manifest["held_out_case_ids"]), set(manifest["held_out_api_ids"]))
                candidates.append(candidate)
                artifacts.extend(candidate["evidence"].values())
                artifacts.append(candidate["source"])
                if candidate.get("runtime_source"):
                    artifacts.append(candidate["runtime_source"])
            except (ValueError, SyntaxError, OSError) as exc:
                reason = str(exc)
                rejected.append({"case_id": row.get("case_id"),
                                 "api_id": row.get("api_id"), "reason": reason})
                intake_summary[reason.split(":", 1)[0]] += 1
    else:
        ledger = Path(manifest["failure_ledger"]).resolve(strict=True)
        value = load(ledger)
        if (not isinstance(value, dict) or not isinstance(value.get("records"), list)
                or not isinstance(value.get("scope"), str)):
            raise ValueError("Failure ledger lacks explicit records and development scope")
        artifacts.append(bind(ledger))
        origin_path = manifest.get("registered_sql_origin")
        if origin_path is None:
            rejected.extend({"case_id": None, "api_id": row.get("api_id"),
                             "reason": "registered_sql_failure_lacks_bound_source_function"}
                            for row in value["records"])
            intake_summary["registered_sql_failure_lacks_bound_source_function"] = len(value["records"])
        else:
            _, origins, origin_refs = _registered_sql_origin(
                origin_path, root, manifest["source_revision"])
            artifacts.extend(origin_refs)
            for row in value["records"]:
                api_id = row.get("api_id")
                try:
                    origin = origins.get(api_id)
                    if origin is None or origin.get("selection_status") != "selected":
                        raise ValueError("registered_sql_api_lacks_selected_origin")
                    candidate = _registered_sql_attempt(
                        row, origin, root, manifest["source_revision"],
                        set(manifest["held_out_case_ids"]),
                        set(manifest["held_out_api_ids"]))
                    candidates.append(candidate)
                    artifacts.extend(candidate["evidence"].values())
                    artifacts.append(candidate["source"])
                    intake_summary["registered_sql_unique_rust_error_site"] += 1
                except (ValueError, SyntaxError, OSError) as exc:
                    reason = str(exc)
                    rejected.append({"case_id": None, "api_id": api_id,
                                     "reason": reason})
                    intake_summary[reason.split(":", 1)[0]] += 1
    if len({case["case_id"] for case in candidates}) != len(candidates):
        raise ValueError("Attributed development cases overlap")
    if "array_evidence" in manifest:
        from . import source_hint_arrays
        artifacts.append(bind(source_hint_arrays.__file__))
        artifacts.extend(source_hint_arrays.attach(
            candidates, manifest["array_evidence"], manifest["source_revision"]))
    candidates.sort(key=lambda row: row["case_id"])
    batches, oversized = [], []
    pending = []
    for case in candidates:
        trial = pending + [case]
        try:
            # Check the proposed batch size before adding this case.
            _request(settings, manifest["library_id"], len(batches) + 1, trial, system)
        except ValueError:
            if pending:
                batches.append(_request(settings, manifest["library_id"], len(batches) + 1,
                                        pending, system))
                pending = []
            try:
                _request(settings, manifest["library_id"], len(batches) + 1, [case], system)
            except ValueError:
                oversized.append({"case_id": case["case_id"],
                                  "reason": "single_case_exceeds_batch_ceiling"})
                continue
            pending = [case]
        else:
            if len(trial) > settings["max_cases_per_batch"]:
                batches.append(_request(settings, manifest["library_id"], len(batches) + 1,
                                        pending, system))
                pending = [case]
            else:
                pending = trial
    if pending:
        batches.append(_request(settings, manifest["library_id"], len(batches) + 1,
                                pending, system))
    unique_artifacts = list({ref["path"]: ref for ref in artifacts}.values())
    if not all(verify_artifact(ref) for ref in unique_artifacts):
        raise ValueError("Authoring evidence changed during preparation")
    status = "ready_for_human_review_before_provider" if batches else "blocked_no_authorable_source_failure"
    blockers = [] if batches else ["no_failure_at_a_proven_message_only_exception_site"]
    return {
        "schema": SCHEMA, "library_id": manifest["library_id"], "status": status,
        "source_root": str(root), "source_revision": manifest["source_revision"],
        "split": "development", "condition": "original", "round": 0,
        "provider_calls": 0, "requests_sent": 0, "source_modified": False,
        "library_executions": 0, "installation_performed": False,
        "evaluation_performed": False, "held_out_content_included": False,
        "model": settings["model"], "estimated_provider_calls": len(batches),
        "estimated_input_tokens": sum(row["estimated_input_tokens"] for row in batches),
        "maximum_output_tokens": len(batches) * settings["max_output_tokens_per_call"],
        "token_estimate_formula": "sum ceil((system_characters + user_characters) / 4)",
        "counts": {"attributed_cases": len(candidates), "rejected_cases": len(rejected),
                   "oversized_cases": len(oversized), "batches": len(batches)},
        "intake_dispositions": dict(sorted(intake_summary.items())),
        "candidates": candidates, "rejected_cases": rejected,
        "oversized_cases": oversized, "blockers": blockers,
        "required_later_controls": ["trigger", "corrected", "valid", "nearby_negative"],
        "requests": batches, "artifacts": unique_artifacts,
    }


def prepare_source_hint_authoring(manifest_path, output):
    """Write an immutable, unsent authoring package in a fresh directory."""
    output = Path(output).resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new source-hint authoring output directory")
    built = _build(manifest_path)
    requests = built.pop("requests")
    with ownership(output):
        prompt_preview = {
            "schema": REQUEST_SCHEMA, "system": requests[0]["system"] if requests else PROMPT.read_text(),
            "sent": False, "provider_calls": 0,
            "forbidden": ["new guard", "new check", "control-flow edit",
                          "changed exception class", "held-out task or oracle"],
        }
        atomic_json(output / "PROMPT.json", prompt_preview)
        request_refs = []
        for number, request in enumerate(requests, 1):
            path = output / "requests" / f"batch-{number:04d}.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_json(path, seal_record(request))
            request_refs.append(bind(path))
        built["prompt_preview"] = bind(output / "PROMPT.json")
        built["request_previews"] = request_refs
        built["artifacts"] = built["artifacts"] + [built["prompt_preview"], *request_refs]
        receipt = seal_record(built)
        atomic_json(output / "READINESS.json", receipt)
    return {"receipt": str(output / "READINESS.json"), "status": receipt["status"],
            "estimated_provider_calls": receipt["estimated_provider_calls"],
            "provider_calls": 0}


def verify_source_hint_authoring(path):
    """Verify an unsent package and every immutable request hash."""
    path = Path(path).resolve(strict=True)
    value = load(path)
    if (value.get("schema") != SCHEMA
            or value.get("sha256") != digest({k: v for k, v in value.items() if k != "sha256"})
            or value.get("provider_calls") != 0 or value.get("requests_sent") != 0
            or value.get("source_modified") is not False
            or value.get("held_out_content_included") is not False
            or not all(verify_artifact(ref) for ref in value.get("artifacts", []))):
        raise ValueError("Changed or unsafe source-hint authoring package")
    for ref in value.get("request_previews", []):
        request = load(_artifact(ref))
        if (request.get("schema") != REQUEST_SCHEMA
                or request.get("sha256") != digest({k: v for k, v in request.items() if k != "sha256"})
                or request.get("sent") is not False or request.get("provider_calls") != 0
                or request.get("input_characters") != len(request["system"]) + len(request["user"])
                or request.get("estimated_input_tokens") != math.ceil(request["input_characters"] / 4)):
            raise ValueError("Changed or unsafe authoring request preview")
    _baseline(value["source_root"], value["source_revision"])
    return value


def _check_caller_correction(case, proposal):
    """Reject installer instructions and library exceptions posing as caller fixes."""
    action = proposal["action"].strip()
    if re.match(r"^(?:append|add|insert)\s+(?:(?:a|the|constant|corrective)\s+)*"
                r"(?:guidance suffix|message suffix|hint suffix)\b", action, re.I) \
            or action.lower() in {"message_suffix_only", "message_only", "append"}:
        raise ValueError("Hint action must tell the caller how to correct the call")
    if not case["requested_target"]["api_id"].startswith("python:"):
        return
    try:
        statements = ast.parse(proposal["corrected_program"]).body
    except SyntaxError as exc:
        raise ValueError("Expected a Python caller snippet") from exc
    if not statements or any(isinstance(statement, ast.Raise) for statement in statements):
        raise ValueError("Expected a corrected caller, not an unconditional exception")


def validate_authoring_response(request_path, response):
    """Validate model JSON without accepting arbitrary source/control-flow edits."""
    request = load(request_path) if isinstance(request_path, (str, Path)) else request_path
    if (request.get("schema") != REQUEST_SCHEMA or request.get("sent") is not False
            or request.get("provider_calls") != 0):
        raise ValueError("Use one immutable unsent authoring request preview")
    if isinstance(response, str):
        response = json.loads(response)
    if not isinstance(response, dict) or set(response) != {"schema_version", "proposals"} \
            or response["schema_version"] != 1 or not isinstance(response["proposals"], list):
        raise ValueError("Unknown authoring response schema")
    case_ids = request["case_ids"]
    if (not all(isinstance(row, dict) for row in response["proposals"])
            or [row.get("case_id") for row in response["proposals"]] != case_ids):
        raise ValueError("Authoring response must cover the exact ordered batch")
    cases = {row["case_id"]: row for row in json.loads(request["user"])["cases"]}
    validated = []
    for proposal in response["proposals"]:
        decision = proposal.get("decision")
        if decision == "unsupported":
            if set(proposal) != {"case_id", "decision", "reason"} \
                    or not isinstance(proposal["reason"], str) or not proposal["reason"].strip():
                raise ValueError("Malformed unsupported authoring response")
            validated.append(proposal)
            continue
        required = {"case_id", "decision", "requirement_id", "violated_requirement",
                    "action", "source_quote", "corrected_program"}
        case = cases[proposal["case_id"]]
        if "array_contract" in case:
            from .source_hint_arrays import render
            if set(proposal) != (required - {"corrected_program"}) | {"argument_expression"}:
                raise ValueError("Only the query argument may change")
            proposal = {**proposal, "corrected_program": render(case, proposal)}
            del proposal["argument_expression"]
        if decision != "propose" or set(proposal) != required:
            raise ValueError("Proposal may not contain a source patch, new guard, or invented check")
        if (not isinstance(proposal["violated_requirement"], str)
                or not proposal["violated_requirement"].strip()
                or not isinstance(proposal["source_quote"], str)
                or not proposal["source_quote"].strip()
                or proposal["source_quote"] not in case["source_window"]
                or not isinstance(proposal["corrected_program"], str)
                or not proposal["corrected_program"].strip()):
            raise ValueError("Proposal is not grounded in the supplied source and correction")
        _suffix(proposal["requirement_id"], proposal["action"])
        _check_caller_correction(case, proposal)
        validated.append({**proposal, "status": "unvalidated",
                          "permitted_source_change": "message_suffix_only"})
    return validated


def run_source_hint_authoring_request(readiness_path, request_path, command,
                                      output, timeout_s=300):
    """Send one reviewed request exactly once and retain its complete evidence.

    This boundary deliberately does not edit source or install a hint.  A
    provider failure, refusal, or incomplete response becomes a terminal receipt
    in this namespace; retrying requires a new explicit output namespace.
    """
    readiness_path = Path(readiness_path).resolve(strict=True)
    readiness = verify_source_hint_authoring(readiness_path)
    request_path = Path(request_path).resolve(strict=True)
    request_ref = bind(request_path)
    if request_ref not in readiness.get("request_previews", []):
        raise ValueError("Request is not bound by this authoring package")
    request = load(request_path)
    if (not isinstance(command, (list, tuple)) or not command
            or any(not isinstance(part, str) or not part for part in command)
            or type(timeout_s) is not int or timeout_s <= 0):
        raise ValueError("Pin a provider command and positive timeout")
    command_artifacts = [bind(part) for part in command if Path(part).is_file()]
    if not command_artifacts:
        raise ValueError("Provider command must contain a hash-bound executable or script")
    output = Path(output).resolve()
    provider_request = {
        "model": request["model"], "system": request["system"],
        "prompt": request["user"], "temperature": request["temperature"],
        "max_output_tokens": request["max_output_tokens"],
    }
    with ownership(output):
        receipt_path = output / "AUTHORING.json"
        if receipt_path.exists():
            receipt = load(receipt_path)
            if (receipt.get("sha256") != digest(
                    {k: v for k, v in receipt.items() if k != "sha256"})
                    or not all(verify_artifact(ref) for ref in receipt.get("artifacts", []))):
                raise ValueError("Saved authoring receipt changed")
            return receipt
        attempt = output / "provider" / "attempt_0001"
        process = invoke(list(command), provider_request, attempt, timeout_s)
        # Recheck all development inputs after the external boundary.
        verify_source_hint_authoring(readiness_path)
        if bind(request_path) != request_ref:
            raise ValueError("Authoring request changed during provider call")
        artifacts = [bind(readiness_path), request_ref, *command_artifacts,
                     bind(attempt / "request.json"), bind(attempt / "process.json"),
                     bind(attempt / "stdout.txt"), bind(attempt / "stderr.txt")]
        payload = process.get("payload") if process.get("status") == "ok" else None
        from .response_status import solution_state, strip_code_fence
        state = solution_state(payload or {})
        receipt = {
            "schema": "aideal.source_hint_authoring_result.v1",
            "request_id": request["request_id"], "request": request_ref,
            "readiness": bind(readiness_path), "provider_calls": 1,
            "provider_command": list(command),
            "provider_command_artifacts": command_artifacts,
            "provider_process_status": process.get("status"),
            "solution_state": state, "usage": (payload or {}).get("usage"),
            "source_modified": False, "installation_performed": False,
            "validation_performed": False, "artifacts": artifacts,
        }
        if not state["executable"]:
            receipt["status"] = "provider_response_not_usable"
            receipt = seal_record(receipt)
            atomic_json(receipt_path, receipt)
            return receipt
        raw = strip_code_fence(payload["code"]).strip()
        raw_path = output / "response.txt"
        raw_path.write_text(raw + "\n")
        receipt["response"] = bind(raw_path)
        receipt["artifacts"].append(receipt["response"])
        try:
            proposals = validate_authoring_response(request, raw)
        except (ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            receipt.update({
                "status": "response_rejected",
                "rejection": {"type": type(exc).__name__, "message": str(exc)[:2000]},
            })
            receipt = seal_record(receipt)
            atomic_json(receipt_path, receipt)
            return receipt
        proposal_path = output / "validated_proposals.json"
        atomic_json(proposal_path, {"schema_version": 1, "proposals": proposals})
        receipt.update({
            "status": "response_validated_source_unchanged",
            "validated_proposals": bind(proposal_path),
        })
        receipt["artifacts"].append(receipt["validated_proposals"])
        receipt = seal_record(receipt)
        atomic_json(receipt_path, receipt)
        return receipt


def _diagnostic_message(case):
    """Extract the exact public exception type/message from a distilled case."""
    match = re.search(r"^\s*(?:__RUN_ERR__\s+)?([\w.$]+):\s*(.*)$",
                      case["diagnostic_excerpt"], re.M)
    if match is None or not match[2]:
        raise ValueError("Authoring case lacks an exact public exception message")
    return match[1], match[2]


def prepare_source_hint_candidate(readiness_path, authoring_result_path, output):
    """Render validated model guidance as message-only candidate source copies.

    The model supplies text fields only.  This function constructs every source
    edit locally from the pre-attributed exception span and proves that the
    surrounding source bytes remain unchanged.  The result is still unvalidated.
    """
    readiness_path = Path(readiness_path).resolve(strict=True)
    readiness = verify_source_hint_authoring(readiness_path)
    authoring_result_path = Path(authoring_result_path).resolve(strict=True)
    result = load(authoring_result_path)
    if (result.get("schema") != "aideal.source_hint_authoring_result.v1"
            or result.get("status") != "response_validated_source_unchanged"
            or result.get("sha256") != digest(
                {k: v for k, v in result.items() if k != "sha256"})
            or not all(verify_artifact(ref) for ref in result.get("artifacts", []))
            or result.get("readiness") != bind(readiness_path)):
        raise ValueError("Use one verified completed authoring result")
    proposals_value = load(_artifact(result["validated_proposals"]))
    proposals = proposals_value.get("proposals")
    if not isinstance(proposals, list):
        raise ValueError("Missing validated authoring proposals")
    candidates = {row["case_id"]: row for row in readiness["candidates"]}
    output = Path(output).resolve()
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new source-hint candidate output directory")
    supported = [row for row in proposals if row["decision"] == "propose"]
    grouped = {}
    hints = []
    refs = [bind(readiness_path), bind(authoring_result_path), bind(Path(__file__)),
            result["validated_proposals"]]
    for proposal in supported:
        case = candidates.get(proposal["case_id"])
        if case is None:
            raise ValueError("Authoring proposal references an unknown case")
        relative = case["failing_function"]["path"]
        source = Path(readiness["source_root"]) / relative
        if bind(source) != case["source"]:
            raise ValueError("Attributed baseline source changed")
        source_text = source.read_text()
        # Render once here to validate the exact span and Python syntax.  Grouped
        # edits are applied together below for the rare multi-case same-file batch.
        _, edit = render_message_only_patch(
            source_text, relative, case, proposal["requirement_id"], proposal["action"])
        span = tuple(edit["changed_span"])
        replacement = edit["replacement"]
        grouped.setdefault(relative, {"source": source, "text": source_text,
                                      "edits": []})["edits"].append(
                                          (span, replacement, proposal, case))
        error_type, original_message = _diagnostic_message(case)
        suffix = _suffix(proposal["requirement_id"], proposal["action"])
        hints.append({
            "evidence_id": proposal["case_id"],
            "function_id": case["failing_function"]["function_id"],
            "error_line": case["failing_function"]["error_line"],
            "requirement_id": proposal["requirement_id"],
            "requirement": proposal["violated_requirement"],
            "action": proposal["action"], "source_quote": proposal["source_quote"],
            "trigger_code": case["failed_program_excerpt"],
            "corrected_code": proposal["corrected_program"],
            "error_type": error_type, "original_message": original_message,
            "emitted_message": original_message + suffix,
            "message_kind": case["exception_site"]["message_kind"],
            "message_edit_proof": case["message_edit_proof"],
        })
        refs.extend(case["evidence"].values())
        refs.append(case["source"])
    with ownership(output):
        sources = []
        for relative, group in grouped.items():
            edits = sorted(group["edits"], key=lambda row: row[0])
            if any(left[0][1] > right[0][0] for left, right in zip(edits, edits[1:])):
                raise ValueError("Overlapping source-hint message spans")
            edited = group["text"]
            for (start, end), replacement, _, _ in reversed(edits):
                edited = edited[:start] + replacement + edited[end:]
            if Path(relative).suffix == ".py":
                ast.parse(edited)
            candidate_path = output / "source" / relative
            candidate_path.parent.mkdir(parents=True, exist_ok=True)
            candidate_path.write_text(edited)
            source_record = {
                "path": relative, "baseline": bind(group["source"]),
                "candidate": bind(candidate_path),
                "candidate_sha256": bytes_sha256(edited.encode()),
                "changed_spans": [list(row[0]) for row in edits],
                "edits": [{"evidence_id": row[2]["case_id"],
                           "changed_span": list(row[0]),
                           "replacement": row[1]} for row in edits],
                "source_bytes_outside_message_spans_unchanged": True,
            }
            sources.append(source_record)
            refs.extend([source_record["baseline"], source_record["candidate"]])
        proposal_record = seal_record({
            "schema_version": 2, "status": "unvalidated",
            "delivery": "native_exception_message",
            "patch_protocol": "pre_attributed_message_expression_suffix_v1",
            "source_root": readiness["source_root"],
            "source_revision": readiness["source_revision"],
            "hints": hints, "sources": sources,
            "unsupported": [row for row in proposals if row["decision"] == "unsupported"],
            "required_later_controls": ["trigger", "corrected", "valid", "nearby_negative"],
            "source_modified": False, "installation_performed": False,
            "artifacts": list({ref["path"]: ref for ref in refs}.values()),
        })
        atomic_json(output / "proposal.json", proposal_record)
    return {"proposal": str(output / "proposal.json"),
            "status": "unvalidated" if hints else "no_supported_proposals",
            "hint_count": len(hints)}
