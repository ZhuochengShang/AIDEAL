"""Find single-expression SQL equivalence controls in the pinned Apache documentation.

Only a SELECT expression with constant inputs and local geometry/raster operators
is considered. Run it on the measured Original and save the result and diagnostic.
These development controls do not enter the audience prompts or accuracy totals.
"""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

from scripts.sedonadb.prepare_treatment_controls import TOKEN, template
from sedona_runtime import initialize_sedona

REVISION = "751453f04cd6e09842adf3073b2b3dac7d1777bc"


def constant_expression(block, names):
    match = re.fullmatch(r"\s*SELECT\s+(.+?)\s*;?\s*", block, re.S | re.I)
    if not match:
        return None
    expr = match[1]
    tokens = [t.group() for t in TOKEN.finditer(expr)]
    for i, token in enumerate(tokens):
        name = token.casefold()
        if token.startswith("'") and re.fullmatch(r"'[a-zA-Z0-9.,() +:_=-]*'", token):
            continue
        if re.fullmatch(r"[0-9]+", token) or token in ("(", ")", ",", "+", "-", "."):
            continue
        if name in ("true", "false", "null", "is", "not"):
            continue
        if (name in names and i + 1 < len(tokens) and tokens[i+1] == "("
                and not re.search(r"path|read|write|load|file|url|export|import|random", name)):
            continue
        return None
    return expr


def main():
    source, request = (Path(p).resolve(strict=True) for p in sys.argv[1:3])
    def git(*args):
        return subprocess.check_output(["git", "-C", str(source), *args])
    if git("rev-parse", "HEAD").decode().strip() != REVISION:
        raise ValueError("Different SedonaDB source revision")
    db = initialize_sedona().connect()
    from sedonadb import _lib
    functions = {n.casefold() for n in db._impl.list_scalar_udfs()
                 if n.casefold().startswith(("st_", "rs_", "s2_", "sd_"))}
    cases, skipped = {}, []
    for api in json.loads(request.read_bytes())["user"]["apis"]:
        target = api["name"]
        doc = "docs/reference/sql/" + target.lower() + ".qmd"
        if not (source / doc).is_file():
            skipped.append(api["api_id"]); continue
        content = git("show", REVISION + ":" + doc)
        for block in re.findall(r"^```sql[ \t]*\n(.*?)\n```", content.decode(), re.I | re.S | re.M):
            expr = constant_expression(block, functions)
            if not expr:
                continue
            valid = "SELECT " + expr + " AS observed_value"
            try:
                pair = template(valid, target)
            except ValueError:
                continue
            try:
                table = db.sql(valid).to_arrow_table()
            except _lib.SedonaError:
                continue
            if table.num_columns != 1 or table.num_rows != 1 or table.column(0).null_count:
                continue
            invalid = "SELECT " + target + "(" + ", ".join(["NULL"] * 17) + ") AS observed_value"
            try:
                db.sql(invalid).to_arrow_table()
            except _lib.SedonaError as error:
                if target.casefold() not in str(error).casefold():
                    continue
                cases[api["api_id"]] = {
                    "valid_sql_template": pair, "error_sql_template": template(invalid, target),
                    "source_doc": doc, "source_sha256": hashlib.sha256(content).hexdigest(),
                    "rows_sha256": hashlib.sha256(repr(table.to_pylist()).encode()).hexdigest(),
                    "schema": str(table.schema), "error_type": "sedonadb._lib.SedonaError",
                    "error_message": str(error)}
                break
        if api["api_id"] not in cases:
            skipped.append(api["api_id"])
    print(json.dumps({"source_revision": REVISION, "request_sha256": hashlib.sha256(request.read_bytes()).hexdigest(),
                      "native_binary_sha256": hashlib.sha256(Path(_lib.__file__).read_bytes()).hexdigest(),
                      "purpose": "reference SQL for alias equivalence on the development split", "cases": cases,
                      "unsupported": skipped, "provider_calls": 0, "evaluation_trials": 0}, indent=2))


if __name__ == "__main__":
    main()
