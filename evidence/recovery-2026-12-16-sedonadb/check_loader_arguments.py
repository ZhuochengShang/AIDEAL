"""Check the inner SQL function names in R0 programs that reported a missing loader."""
import argparse
import ast
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

from audit_baseline_treatment_opportunities import source_error, verified
from audit_paired_documentation import ARMS, load_condition


# Scalar expressions from the five saved calls whose first argument did not
# name an unavailable inner function. RS_Stack also needs its original column.
CASE_EXPRESSIONS = {
    ("original", "sql:RS_SRID"): "RS_FromGeoTiff(ST_MakeEnvelope(0, 0, 10, 10, 4326))",
    ("generated_d1", "sql:RS_AsGeoTiff"): "RS_FromGeoTiff(ST_MakeEnvelope(0, 0, 10, 10, 4326), '{raster_cea_tif}')",
    ("generated_d1", "sql:RS_Clip"): "RS_FromGeoTiff(ST_MakeEnvelope(0, 0, 100, 100, 4326), '{raster_test4_tif}')",
    ("generated_d1", "sql:RS_Slice"): "RS_FromGeoTiff(RS_MakeEmptyRaster(1, 'd', 0, 0, 1, 1, 0, 0, 0, 0, 4326))",
    ("generated_d1", "sql:RS_Stack"): "RS_FromGeoTiff(path) as rast FROM (SELECT '{raster_cea_tif}' as path UNION ALL SELECT '{raster_test4_tif}' as path)",
}


def compare_outer_names(db, error_type, program, expression):
    if expression not in program.decode():
        raise ValueError("Replay expression differs from the saved program")
    fixtures = {}
    for assignment in ast.walk(ast.parse(program)):
        if not isinstance(assignment, ast.Assign):
            continue
        for target in assignment.targets:
            if isinstance(target, ast.Name) and "{" + target.id + "}" in expression:
                path = Path(ast.literal_eval(assignment.value)).resolve(strict=True)
                fixtures[target.id] = str(path).replace("'", "''")
    query = "SELECT " + expression.format(**fixtures)
    observed = {}
    for name in ("RS_FromGeoTiff", "RS_FromGDALRaster"):
        try:
            rows = db.sql(query.replace("RS_FromGeoTiff", name, 1)).to_arrow_table().num_rows
        except error_type as error:
            observed[name] = {"diagnostic": str(error)}
        else:
            observed[name] = {"rows": rows}
    if "Invalid function 'rs_fromgeotiff'." not in observed["RS_FromGeoTiff"].get("diagnostic", ""):
        raise ValueError("The original expression did not reproduce the recorded diagnostic")
    return {"expression": expression, "outcomes": observed}


def inner_names(program, loader):
    # Read literal parts of the audience's SQL, including f-strings. A dynamic
    # argument or a column does not identify an inner function.
    snippet = program.decode().split("# TODO API_TEST_START", 1)[1].split("# TODO API_TEST_END", 1)[0]
    tree = ast.parse("if True:\n" + snippet)
    pattern = re.compile(r"\b" + re.escape(loader) + r"\s*\(\s*", re.I)
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            for match in pattern.finditer(node.value):
                inner = re.match(r"([a-zA-Z_][a-zA-Z_0-9]*)\s*\(", node.value[match.end():])
                found.add(inner[1].lower() if inner else "(other argument)")
    return sorted(found)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("diagnostic_audit", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    diagnostics = args.diagnostic_audit.read_bytes()
    if sha256(diagnostics).hexdigest() != "da71740f6c33390ace6d360fe48e2852ff2dd7a19dcb8a3cb724fef99e283241":
        raise ValueError("Expected the published Original/D1 diagnostic audit")
    audit = json.loads(diagnostics)
    base = args.study / "ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2"
    runtime = args.study / "review_snapshot/review/qualified-plan/libraries/sedonadb/runtime"
    sys.path.insert(0, str(runtime))
    from sedona_runtime import initialize_sedona
    db = initialize_sedona().connect()
    from sedonadb._lib import SedonaError
    probes = {}

    def probe(name):
        if name not in probes:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                raise ValueError("Expected a literal SQL function name")
            # Only ask the planner to resolve an identifier. Never execute a
            # saved program, interpolate a fixture path, or evaluate a file read.
            query = f"EXPLAIN SELECT {name}(NULL)"
            try:
                db.sql(query).to_arrow_table()
            except SedonaError as error:
                detail = str(error)
                missing = f"Invalid function '{name}'." in detail
            else:
                detail, missing = "", False
            probes[name] = {"query": query, "missing_name": missing, "diagnostic": detail}
        return probes[name]["missing_name"]

    if not probe("aideal_missing_name_control") or probe("rs_fromgdalraster"):
        raise ValueError("The planner did not distinguish the positive and negative name controls")
    cases, summary, expression_checks = [], {}, {}
    for arm in ARMS:
        rows, _ = load_condition(base, arm)
        counts = {}
        for event in audit["conditions"][arm]["events"]:
            loader, api = event["diagnostic"], event["api"]
            if event["round"] != 0 or loader not in ("rs_fromgeotiff", "st_fromgeoraster"):
                continue
            attempt = base / arm / event["attempt"]
            first = rows[api][0]
            if str(attempt) not in first["metrics"]["attempt_evidence"] or first["outcome"] != "fail":
                raise ValueError(f"Expected a checked R0 failure for {api}")
            stable = json.loads((Path(first["result"]).parent / "STABLE.json").read_bytes())
            refs = {Path(item["path"]): item["sha256"] for item in stable["bindings"]}
            stderr = verified(attempt / "stderr.txt", refs)
            if sha256(stderr).hexdigest() != event["stderr_sha256"] or loader not in source_error(stderr.decode()):
                raise ValueError(f"Diagnostic no longer matches for {api}")
            program = verified(attempt / "ApiTest.py", refs)
            names = inner_names(program, loader)
            absent = [name for name in names if not name.startswith("(") and probe(name)]
            classification = "all visible calls use an unavailable inner name" if names and names == absent else "other or unresolved"
            if classification == "other or unresolved":
                expression = CASE_EXPRESSIONS[(arm, api)]
                expression_checks[arm + "/" + api] = compare_outer_names(db, SedonaError, program, expression)
            counts.setdefault(loader, Counter())[classification] += 1
            cases.append(dict(condition=arm, api=api, missing_loader=loader, inner_names=names,
                              unavailable_inner_names=absent, finding=classification,
                              program_sha256=sha256(program).hexdigest(), attempt=event["attempt"]))
        summary[arm] = counts
    if len(expression_checks) != len(CASE_EXPRESSIONS):
        raise ValueError("The five expression controls must cover exactly the remaining cases")
    with args.output.open("x") as stream:
        json.dump(dict(scope="R0 native missing-loader diagnostics and literal call shapes in the saved programs. Planner probes check inner name resolution on Original. These are not new audience outcomes.",
                       summary=summary, probes=probes, name_substitution_checks=expression_checks,
                       cases=cases, model_calls=0, scored_trials=0),
                  stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
