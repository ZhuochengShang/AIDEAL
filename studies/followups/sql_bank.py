"""Fixed SedonaDB SQL checks. Only public_prompt and public_feedback may enter prompts.

The parent observes all verdicts. The only generated content interpreted in the
worker is a bounded tree of allowlisted scalar calls over one row. SQL is
reconstructed from that tree. This is not a sandbox for unrestricted SQL.
Run python -m studies.followups.sql_bank [--python /path/to/python] for controls.
"""
from __future__ import annotations

import argparse
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from decimal import Decimal


BANK = Path(__file__).resolve().with_name("sql_tasks.json")
PIN = {"sedonadb": "0.5.0", "pyarrow": "25.0.1"}
FORMAT = "SELECT <expression> AS value FROM inputs"
SCALARS = frozenset("""
st_touches st_overlaps st_issimple st_equals st_npoints st_dimension st_perimeter
st_linelocatepoint st_centroid st_x st_lineinterpolatepoint st_y st_translate
st_intersects st_intersection st_difference st_numgeometries st_convexhull
st_pointn st_dwithin st_startpoint st_endpoint
""".split())
TOKEN = re.compile(r"[a-z][a-z0-9_]*|[-]?[0-9]+(?:\.[0-9]+)?|[(),+;]|\S", re.ASCII)
NUMBER = re.compile(r"-?[0-9]{1,12}(?:\.[0-9]{1,18})?")
WKT = re.compile(r"[A-Z]+\([A-Z0-9.,() -]+\)")


def tasks():
    bank = json.loads(BANK.read_text(encoding="utf-8"))
    rows = bank["tasks"]
    if (bank["runtime"] != PIN or not rows or len({t["id"] for t in rows}) != len(rows)):
        raise ValueError("Inconsistent SQL bank identity")
    for task in rows:
        required = task["required_apis"]
        if (task["api"] not in required or not {x.lower() for x in required} <= SCALARS
                or task["kind"] != ("micro" if len(required) == 1 else "composition")
                or len(task["hidden"]) < 3):
            raise ValueError("Invalid SQL task or insufficient hidden cases")
        for case in [task["public"], *task["hidden"]]:
            _fixture(task, case)
            if not _matches(case["expected"], case["expected"], task["output"]):
                raise ValueError("Invalid oracle type")
    return rows


def public_prompt(task):
    """An explicit projection. Never serialize the complete task for an audience."""
    sample = task["public"]
    columns = ", ".join(f"{name} {kind}" for name, kind in task["columns"].items())
    example = json.dumps(dict(zip(task["columns"], sample["input"])))
    return (
        f"{task['goal']}\n"
        f"Use {', '.join(task['required_apis'])} in the expression that computes the result.\n"
        f"The one-row table inputs has columns ({columns}). Geometry values are already "
        "typed planar geometries. WKT below is only a display format.\n"
        f"Example row {example}\nExpected {task['output']} value {json.dumps(sample['expected'])}.\n"
        f"Return SQL only, exactly one query of the form {FORMAT}. "
        "Use only the named functions, possibly nested, with unquoted column names "
        "and numeric or boolean literals. Use the same query for every row. "
        "No comments, markdown, casts, other clauses or statements."
    )


def _fixture(task, case):
    """Build a typed, deterministic one-row relation solely from pinned bank data."""
    if len(case["input"]) != len(task["columns"]):
        raise ValueError("Fixture width")
    fields = []
    for (name, kind), value in zip(task["columns"].items(), case["input"]):
        if not re.fullmatch("[a-z][a-z_]*", name):
            raise ValueError("Invalid column")
        if kind in ("INTEGER", "DOUBLE"):
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("Invalid numeric input")
            field = f"CAST({value} AS {kind})"
        else:
            if not WKT.fullmatch(value) or (kind != "GEOMETRY" and not value.startswith(kind + "(")):
                raise ValueError("Invalid geometry input")
            field = f"ST_GeomFromWKT('{value}')"
        fields.append(f"{field} AS {name}")
    return "WITH inputs AS (SELECT " + ", ".join(fields) + ") "


def _parse(task, sql):
    """Parse the entire answer, then emit canonical SQL and the input-dependent calls.

    The grammar admits no conditionals, comments, strings, table functions,
    subqueries or arbitrary names. Every call is on the single result path.
    NOT and a trailing + 1 support deterministic wrong-output checks.
    """
    if not isinstance(sql, str) or len(sql) > 2048 or not sql.isascii():
        raise ValueError("Invalid SQL response")
    tokens = TOKEN.findall(sql.lower())
    if len(tokens) > 80:
        raise ValueError("Too many tokens")
    pos = 0
    required = {a.lower() for a in task["required_apis"]}
    used = set()

    def peek():
        return tokens[pos] if pos < len(tokens) else ""

    def take(expected=None):
        nonlocal pos
        token = peek()
        if not token or (expected is not None and token != expected):
            raise ValueError("Unexpected token")
        pos += 1
        return token

    def expression(depth=0):
        token = take()
        if depth > 6:
            raise ValueError("Nesting limit")
        if token in task["columns"]:
            return token, True
        if token in ("true", "false") or NUMBER.fullmatch(token):
            return token, False
        if token not in SCALARS or token not in required:
            raise ValueError("Unknown function or column")
        take("(")
        args = [expression(depth + 1)]
        while peek() == ",":
            take(",")
            args.append(expression(depth + 1))
        take(")")
        depends = any(arg[1] for arg in args)
        if depends:
            used.add(token)
        return token + "(" + ", ".join(arg[0] for arg in args) + ")", depends

    take("select")
    negate = peek() == "not"
    if negate:
        take("not")
    body, _ = expression()
    if negate:
        body = "NOT " + body
    if peek() == "+":
        take("+")
        take("1")
        body += " + 1"
    for token in ("as", "value", "from", "inputs"):
        take(token)
    if peek() == ";":
        take(";")
    if peek():
        raise ValueError("Extra statement or text")
    return f"SELECT {body} AS value FROM inputs", required <= used


def _matches(actual, expected, output):
    if output == "boolean":
        return type(actual) is bool and actual is expected
    if output == "integer":
        return type(actual) is int and actual == expected
    return (output == "number" and type(actual) in (int, float, Decimal)
            and math.isfinite(actual) and math.isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9))


def _invalid():
    return dict(passed=False, status="invalid_sql", public_feedback=(
        f"Use {FORMAT} with the named functions and columns only. "
        "Remove any extra text, statements, comments or aliases."),
        execution_ok=False, oracle_ok=False, required_api_ok=False, forbidden_api_ok=False)


def _evaluate(connection, task, sql, *, literal_control=False):
    """Only offline controls may substitute a different answer literal per fixture."""
    verdicts = []
    for case in [task["public"], *task["hidden"]]:
        if literal_control:
            sql = f"SELECT {json.dumps(case['expected'])} AS value FROM inputs"
        try:
            query, used = _parse(task, sql)
        except ValueError:
            return _invalid()
        fixture = _fixture(task, case)
        try:
            result = connection.sql(fixture + query).to_arrow_table()
            if result.num_rows != 1 or result.column_names != ["value"]:
                raise ValueError("Unexpected scalar shape")
            value = result.column(0)[0].as_py()
        except Exception:
            # Native messages can quote the entire fixture. Never forward them.
            verdicts.append((False, False, used))
        else:
            verdicts.append((True, _matches(value, case["expected"], task["output"]), used))

    public_exec, public_value, public_api = verdicts[0]
    if not public_exec:
        feedback = "The public row failed to execute. Check argument types, order and arity."
    elif not public_api:
        feedback = "Use every required operation on input data in the result expression."
    elif not public_value:
        feedback = "The public row returned the wrong value or type. Check the example and output type."
    else:
        feedback = "The public example passed. Check that the query generalizes to all valid inputs."
    execution, oracle, api = (all(flags) for flags in zip(*verdicts))
    status = ("execution_error" if not execution else "missing_api" if not api
              else "wrong_output" if not oracle else "passed")
    return dict(passed=status == "passed", status=status, public_feedback=feedback,
                execution_ok=execution, oracle_ok=oracle, required_api_ok=api,
                forbidden_api_ok=True, cases=len(verdicts),
                matched=sum(row[1] for row in verdicts))


def _controls(connection, bank):
    """Contrast value correctness, input-dependent API use and statement safety."""
    records = []
    for task in bank:
        sql = task["reference_sql"]
        wrong = (sql.replace("SELECT ", "SELECT NOT ", 1) if task["output"] == "boolean"
                 else sql.replace(" AS value", " + 1 AS value", 1))
        cases = {
            "reference": (_evaluate(connection, task, sql), (True, True, True, True)),
            "wrong": (_evaluate(connection, task, wrong), (True, False, True, True)),
            "literal": (_evaluate(connection, task, "", literal_control=True), (True, True, False, True)),
            "extra_statement": (_evaluate(connection, task, sql + "; SELECT 1"), (False,) * 4),
        }
        keys = ("execution_ok", "oracle_ok", "required_api_ok", "forbidden_api_ok")
        for label, (verdict, expected) in cases.items():
            if (tuple(verdict[k] for k in keys) != expected or verdict["passed"] != (label == "reference")
                    or (label == "wrong" and verdict.get("matched") != 0)):
                raise RuntimeError(f"Control failure for {task['id']} {label} {verdict['status']}")
        records.append(dict(id=task["id"], kind=task["kind"],
                            inputs=1 + len(task["hidden"]),
                            controls={key: row[0]["status"] for key, row in cases.items()}))
    return dict(passed=True, runtime=PIN, tasks=len(bank), inputs=sum(r["inputs"] for r in records),
                provider_calls=0, bank_sha256=hashlib.sha256(BANK.read_bytes()).hexdigest(),
                checker_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), results=records)


def _worker(payload):
    if {name: version(name) for name in PIN} != PIN:
        raise RuntimeError(f"Expected pinned runtime {PIN}")
    import sedonadb
    connection = sedonadb.connect()
    bank = tasks()
    if payload.get("controls"):
        return _controls(connection, bank)
    task = next(t for t in bank if t["id"] == payload["id"])
    return _evaluate(connection, task, payload["sql"])


def _run(payload, python):
    # Preserve the venv invocation path. Do not pass provider keys or PYTHONPATH.
    executable = os.path.abspath(python or sys.executable)
    with tempfile.TemporaryDirectory(prefix="aideal-sql-") as work:
        try:
            child = subprocess.run(
                [executable, "-IB", str(Path(__file__).resolve()), "--worker"],
                input=json.dumps(payload), text=True, capture_output=True, check=True,
                cwd=work, timeout=90 if payload.get("controls") else 20,
                env={"HOME": work, "TMPDIR": work, "PATH": os.defpath,
                     "OPENBLAS_NUM_THREADS": "1", "RAYON_NUM_THREADS": "1"})
            return json.loads(child.stdout)
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            raise RuntimeError(f"SQL worker unavailable or interrupted. Check runtime {PIN}.") from exc


def check(task, sql, *, python=None):
    """Score a fixed bank task, with infrastructure errors left unscored."""
    try:
        _parse(task, sql)
    except ValueError:
        return _invalid()
    return _run({"id": task["id"], "sql": sql}, python)


def controls(*, python=None):
    return _run({"controls": True}, python)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--python", help="Interpreter containing the pinned SQL runtime")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    print(json.dumps(_worker(json.load(sys.stdin)) if args.worker else controls(python=args.python)))
