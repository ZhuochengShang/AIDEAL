"""Opt-in authoring for development callers with one fit and one array query.

Only the failing argument can change. The model supplies the expression and
the guidance. This module checks the proposed dimensions without executing
model code. An accepted edit still needs all paired execution controls.
"""
import ast
import math
import re

from .ablation import bytes_sha256, load, verify_artifact

PROTOCOL = "array-query-v1"
QUERY = {"kneighbors", "predict", "transform", "predict_proba", "radius_neighbors"}


def _arguments(program):
    """Locate two different, directly supplied inputs on the same estimator."""
    tree = ast.parse(program)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)]
    fit, = [n for n in calls if n.func.attr == "fit"]
    query, = [n for n in calls if n.func.attr in QUERY and n.func.value.id == fit.func.value.id]
    if (fit.lineno >= query.lineno or any(not c.args or not isinstance(c.args[0], ast.Name)
                                          for c in (fit, query))):
        raise ValueError("Expected fit followed by one direct array query")
    a, b = fit.args[0], query.args[0]
    checks = [n for n in ast.walk(tree) if isinstance(n, ast.Assert)]
    if (a.id == b.id or not checks or any(query in ast.walk(c) for c in checks)
            or any(isinstance(n, ast.Name) and n.id in (a.id, b.id, "np")
                   and not isinstance(n.ctx, ast.Load) for n in ast.walk(tree))
            or not any(isinstance(n, ast.Import) and any(x.name == "numpy" and x.asname == "np"
                       for x in n.names) for n in tree.body)):
        raise ValueError("Expected immutable fixtures, NumPy and separate caller assertions")
    return a, b


def contract(case, evidence, revision):
    """Copy dimensions only. Keep paths, raw inputs and controls out of the prompt."""
    if (evidence.get("protocol") != PROTOCOL or evidence.get("split") != "development"
            or evidence.get("case_id") != case["case_id"]
            or evidence.get("source_revision") != revision
            or evidence.get("caller_sha256") != case["failed_program_sha256"]
            or bytes_sha256(case["failed_program_excerpt"].encode()) != case["failed_program_sha256"]
            or not case["requested_target"]["api_id"].startswith("python:")):
        raise ValueError("Fixture evidence is not bound to this development caller")
    a, b = _arguments(case["failed_program_excerpt"])
    shapes = evidence["shapes"]
    if set(shapes) != {a.id, b.id} or any(
            not isinstance(s, list) or not 2 <= len(s) <= 4
            or not all(type(x) is int and 0 < x < 1000000 for x in s) for s in shapes.values()):
        raise ValueError("Invalid measured fixture dimensions")
    fitted, query = shapes[a.id], shapes[b.id]
    if fitted[1:] == query[1:] or len(fitted) != len(query):
        raise ValueError("Expected a non-sample dimension mismatch")
    return {"protocol": PROTOCOL, "fit_input": a.id, "query_input": b.id,
            "caller_shapes": shapes, "elements": {n: math.prod(s) for n, s in shapes.items()}}


def attach(cases, ref, revision):
    """This protocol accepts exactly one measured development case per request."""
    if len(cases) != 1 or not verify_artifact(ref):
        raise ValueError("One verified array fixture observation is required")
    evidence = load(ref["path"])
    refs = evidence["artifacts"]
    if not refs or not all(verify_artifact(r) for r in refs):
        raise ValueError("Changed development fixture binding")
    cases[0]["array_contract"] = contract(cases[0], evidence, revision)
    return [ref, *refs]


def _value(n, shapes):
    """Read bounded integer dimensions, never evaluate an arbitrary expression."""
    if isinstance(n, (ast.Tuple, ast.List)):
        return tuple(_value(x, shapes) for x in n.elts)
    if isinstance(n, ast.Constant) and type(n.value) is int and abs(n.value) <= 1000000:
        return n.value
    if isinstance(n, ast.Subscript) and isinstance(n.value, ast.Attribute) and n.value.attr == "shape":
        obj, index = n.value.value, n.slice
        if (isinstance(obj, ast.Name) and obj.id in shapes and isinstance(index, ast.Constant)
                and type(index.value) is int and 0 <= index.value < len(shapes[obj.id])):
            return shapes[obj.id][index.value]
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Sub, ast.Add)):
        x, y = _value(n.left, shapes), _value(n.right, shapes)
        if type(x) is int and type(y) is int:
            return x - y if isinstance(n.op, ast.Sub) else x + y
    raise ValueError("Unsupported dimension expression")


def render(case, proposal):
    """Keep every byte outside the argument, including all original assertions."""
    info = case["array_contract"]
    program = case["failed_program_excerpt"]
    a, b = _arguments(program)
    expr = proposal.get("argument_expression")
    if (info["protocol"] != PROTOCOL or (a.id, b.id) != (info["fit_input"], info["query_input"])
            or not isinstance(expr, str) or not 1 <= len(expr) <= 384
            or not expr.isascii() or not expr.isprintable() or "#" in expr):
        raise ValueError("Expected a single array argument expression")
    try:
        call = ast.parse(expr, mode="eval").body
    except (SyntaxError, RecursionError) as exc:
        raise ValueError("Invalid query expression") from exc
    shapes = info["caller_shapes"]
    old = tuple(shapes[b.id])
    expected = (old[0], *shapes[a.id][1:])
    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Attribute)
            or not isinstance(call.func.value, ast.Name) or call.func.value.id != "np"
            or len(call.args) != 2 or not isinstance(call.args[0], ast.Name)
            or call.args[0].id != b.id or len(list(ast.walk(call))) > 80):
        raise ValueError("Expected one NumPy operation on the complete query")
    operation = call.func.attr
    dims = _value(call.args[1], shapes)
    if operation == "reshape" and not call.keywords:
        if math.prod(old) != math.prod(expected) or dims != expected:
            raise ValueError("Reshape cannot change element count or leave mismatched axes")
    elif operation == "pad":
        if (not isinstance(dims, tuple) or len(dims) != len(old)
                or any(not isinstance(p, tuple) or len(p) != 2
                       or any(type(i) is not int or i < 0 for i in p) for p in dims)
                or tuple(n + sum(p) for n, p in zip(old, dims)) != expected):
            raise ValueError("Proposed widths change sample count or fail to match fitted axes")
        if (len(call.keywords) > 1 or any(k.arg != "mode" or not isinstance(k.value, ast.Constant)
                or k.value.value not in ("constant", "edge", "reflect", "symmetric", "wrap")
                for k in call.keywords)):
            raise ValueError("Unsupported boundary mode")
    else:
        raise ValueError("Unsupported shape operation")
    action = proposal.get("action")
    if (not isinstance(action, str) or not re.search(r"\b" + operation, action, re.I)
            or any(re.search(r"\b" + re.escape(n) + r"\b", action) for n in shapes)
            or (operation == "pad" and re.search(r"\breshape\b", action, re.I))):
        raise ValueError("Guidance must name the operation and avoid fixture-specific names")
    raw = program.encode()
    start = sum(map(len, raw.splitlines(keepends=True)[:b.lineno - 1])) + b.col_offset
    end = start + len(b.id.encode())
    # Reject comment/line continuation tricks or changes to neighboring syntax.
    new = (raw[:start] + expr.encode() + raw[end:]).decode()
    parsed = ast.parse(program)
    node = next(n for n in ast.walk(parsed) if isinstance(n, ast.Name)
                and (n.lineno, n.col_offset) == (b.lineno, b.col_offset))
    class Replace(ast.NodeTransformer):
        def visit_Name(self, item):
            return call if item is node else item
    if ast.dump(Replace().visit(parsed)) != ast.dump(ast.parse(new)):
        raise ValueError("Program changed outside the argument")
    return new
