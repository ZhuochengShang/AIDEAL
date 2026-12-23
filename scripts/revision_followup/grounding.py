"""Bind a D1 citation to the named declaration, without reading trial data."""

from __future__ import annotations

import ast
import re
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

_CITATION = re.compile(r"^_Source: source/([^:\n]+):([1-9]\d{0,7})_[ \t]*$", re.M)
_PRIVATE = re.compile(r"/(?:home|Users|private|tmp)/|GOOGLE_API_KEY|GEMINI_API_KEY|oracle\.json")
_SUFFIX = {
    "python": {".py", ".pyx"},
    "scala": {".scala"},
    "java": {".java"},
    "sql": {".rs", ".qmd"},
}


@lru_cache(maxsize=16)
def _definitions(text):
    """Include decorated Python definitions, keeping methods under their owner."""
    sites = {}

    def visit(body, parents):
        for node in body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                names = parents + [node.name]
                for start in [node, *node.decorator_list]:
                    sites[start.lineno] = (names, node.end_lineno)
                if isinstance(node, ast.ClassDef):
                    visit(node.body, names)
            elif isinstance(node, (ast.If, ast.Try)):
                visit(node.body, parents)
                visit(node.orelse, parents)

    visit(ast.parse(text).body, [])
    return sites


def _python(path, text, lines, line, name):
    if path.suffix == ".py":
        names, end = _definitions(text).get(line, ([], None))
    else:
        # Python's AST does not parse Cython. Check the declaration and its
        # enclosing non-indented class after skipping any Cython decorators.
        i = line - 1
        while i < len(lines) and lines[i].lstrip().startswith("@"):
            i += 1
        if i == len(lines):
            return None
        declaration = re.match(r"^(\s*)(?:cdef class|class|def|cpdef [\w.]+)\s+(\w+)\b", lines[i])
        if not declaration:
            return None
        names, end = [declaration[2]], i + 96
        if declaration[1]:
            parent = next((s for s in reversed(lines[:i]) if re.match(r"^[a-zA-Z_]", s)), "")
            owner = re.match(r"^(?:cdef )?class\s+(\w+)", parent)
            if not owner:
                return None
            names.insert(0, owner[1])
    parts = name.split(".")
    if not names or len(parts) <= len(names) or parts[-len(names) :] != names:
        return None
    module = parts[: -len(names)]
    file = path.parent if path.name == "__init__.py" else path.with_suffix("")
    return end if file.parts[-len(module) :] == tuple(module) else None


# Ignore examples inside comments and string literals while tracking nested
# owners. Keep line boundaries for exact matches against one-based citations.
_SKIP = re.compile(r'//[^\n]*|/\*.*?\*/|""".*?"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])\'', re.S)


@lru_cache(maxsize=16)
def _jvm_lines(text):
    return _SKIP.sub(lambda m: " " + "\n" * m[0].count("\n"), text).splitlines()


def _jvm(text, line, name, owner_kind, scala):
    lines = _jvm_lines(text)
    if line > len(lines) or not lines[line - 1].strip():
        return False  # Do not advance a stale or commented citation to another line.
    before = "\n".join(lines[: line - 1])
    package = re.search(r"(?m)^\s*package\s+([\w.]+)", before)
    if not package:
        return False
    stack, pending, depth = [], None, 0
    for token in re.finditer(r"\b(class|trait|object|interface|enum)\s+(\w+)|[{}()]", before):
        # A Scala superclass argument can itself contain a braced expression.
        if token[0] == "(":
            depth += 1
        elif token[0] == ")":
            depth -= 1
        elif depth:
            continue
        elif token[1]:
            pending = (token[1], token[2])
        elif token[0] == "{":
            stack.append(pending)
            pending = None
        elif stack:
            stack.pop()
    owners = [item for item in stack if item]
    if depth or len(owners) != len(stack):
        return False  # A local function inside another method is not a public member.
    if owner_kind and (not owners or owners[-1][0] != owner_kind):
        return False
    prefix = ".".join([package[1], *(o[1] for o in owners)])
    # A constructor names the owner itself. Other targets name one direct member.
    constructor = name == prefix and bool(owners)
    if not constructor and name.rpartition(".")[0] != prefix:
        return False
    block = "\n".join(lines[line - 1 : line + 5]).strip()
    block = re.sub(r"^(?:@[\w.]+(?:\([^\n]*?\))?\s+)*", "", block)
    leaf = re.escape(name.split(".")[-1])
    if scala:
        symbol = r"def\s+this" if constructor else rf"(?:def|class|trait|object)\s+{leaf}"
        return bool(
            re.match(
                rf"(?:(?:override|final|abstract|case|implicit|sealed|lazy)\s+)*{symbol}\b", block
            )
        )
    return bool(re.match(rf"public\s+(?:[\w.<>?,\[\] ]+\s+)?{leaf}\s*\(", block))


def reference(base: Path, target: str, section: str) -> dict | None:
    """Return a bounded source window and a hash of the complete cited file.

    An absent or ambiguous declaration leaves the case eligible for development
    but provides no authority for an automatic documentation edit.
    """
    if ":" not in target:
        return None
    language, *kind, name = target.split(":")
    hits = _CITATION.findall(section)
    if (
        len(hits) != 1
        or re.findall(r"^## API Test: `([^`\n]+)`[ \t]*$", section, re.M) != [target]
        or kind
        and (language != "scala" or kind not in (["class"], ["object"]))
    ):
        return None
    source, number = hits[0]
    rel, line = Path(source), int(number)
    if rel.is_absolute() or ".." in rel.parts or rel.suffix not in _SUFFIX.get(language, ()):
        return None
    try:
        root = (base / "source").resolve(strict=True)
        path = root / rel
        if not path.is_file():  # Some D1 paths use dots for package separators.
            path = root / (str(rel.with_suffix("")).replace(".", "/") + rel.suffix)
        path = path.resolve(strict=True)
        if root not in path.parents or not path.is_file() or path.suffix != rel.suffix:
            return None
        raw = path.read_bytes()
        text = raw.decode("utf-8")
        lines = text.splitlines()
        if line > len(lines):
            return None
        start, end = line - 1, line + 95
        if language == "python":
            end = _python(path.relative_to(root), text, lines, line, name)
            if not end:
                return None
        elif language in {"scala", "java"}:
            if not _jvm(text, line, name, kind[0] if kind else None, language == "scala"):
                return None
        elif path.suffix == ".qmd":
            if not re.fullmatch(rf"title:\s*{re.escape(name)}\s*", lines[line - 1], re.I):
                return None
        else:
            # SQL inventory lines can point to the string passed to the Rust
            # constructor. Accept only its matching named UDF definition.
            start = max(0, line - 3)
            rust = "\n".join(lines[start:line])
            symbol = re.escape(name)
            if not re.fullmatch(
                rf"\s*pub fn {symbol}_udf\(\) -> SedonaScalarUDF\s*\{{"
                rf'\s*SedonaScalarUDF::new\(\s*"{symbol}",\s*',
                rust,
                re.I,
            ):
                return None  # A registry name or test assertion alone is insufficient.
    except (OSError, RuntimeError, UnicodeError, SyntaxError, ValueError):
        return None
    excerpt = "\n".join(lines[start : min(line + 95, end)])[:10000]
    private = _PRIVATE.search(excerpt)
    if private:
        excerpt = excerpt[: private.start()].rpartition("\n")[0]
    if path.suffix == ".qmd" and not re.search(r"^kernels:\s*\n", excerpt, re.M):
        return None  # A page title alone cannot substantiate a SQL signature.
    if not excerpt or (
        name.split(".")[-1].lower() not in excerpt.lower() and "def this(" not in excerpt
    ):
        return None
    return {
        "kind": "SQL reference" if path.suffix == ".qmd" else "source",
        "excerpt": excerpt,
        "source": str(path.relative_to(root)),
        "line": line,
        "sha256": sha256(raw).hexdigest(),
    }
