"""Isolate function-name and input-type errors in the saved RS_DimSize example."""
from argparse import ArgumentParser
import ast
from hashlib import sha256
import json
from pathlib import Path
import re
import sys


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    study = args.study.resolve(strict=True)
    base = study / "ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2/original"
    folder = base / "apis/e2a0ead71eeaf1bc5820/round_00"
    stable = json.loads((folder / "STABLE.json").read_bytes())
    sources = {Path(b["path"]).name: b for b in stable["bindings"]}
    def verified(name):
        binding = sources[name]
        data = Path(binding["path"]).read_bytes()
        if sha256(data).hexdigest() != binding["sha256"]:
            raise ValueError(f"Source changed: {name}")
        return data
    if (sha256((base / "completion.json").read_bytes()).hexdigest()
            != "cb7d8b88f3b56b2fe48b07e9a9c169ef82b12abd50d2f708e67e1d0e87a599fc"
            or b"RS_FromGeoTiff(ST_ReadRaster('{raster_test4_tif}'))" not in verified("response.txt")):
        raise ValueError("Expected the recorded Original R0 loader expression")
    assignments = [node for node in ast.walk(ast.parse(verified("ApiTest.py")))
                   if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name)
                   and t.id == "raster_test4_tif" for t in node.targets)]
    assignment, = assignments
    fixture = Path(ast.literal_eval(assignment.value)).resolve(strict=True)
    if fixture.name != "test4.tiff":
        raise ValueError("Unexpected raster fixture")
    prefix = study / "review_snapshot/review/qualified-plan/libraries/sedonadb/runtime"
    sys.path.insert(0, str(prefix))
    from sedona_runtime import initialize_sedona
    db = initialize_sedona().connect()
    from sedonadb._lib import SedonaError
    content = fixture.read_bytes()
    path_sql = "'" + str(fixture).replace("'", "''") + "'"
    variants = {
        "recorded_loader": f"RS_FromGeoTiff(ST_ReadRaster({path_sql}))",
        "canonical_name_only": f"RS_FromGDALRaster(ST_ReadRaster({path_sql}))",
        "canonical_with_path": f"RS_FromGDALRaster({path_sql})",
        "canonical_with_bytes": f"RS_FromGDALRaster(X'{content.hex()}')",
        "documented_path_loader": f"RS_FromPath({path_sql})",
    }
    observed = {}
    for label, expression in variants.items():
        query = f"SELECT RS_DimSize(rast, 'x') FROM (SELECT {expression} AS rast)"
        try:
            width = db.sql(query).to_arrow_table().column(0)[0].as_py()
        except SedonaError as error:
            # Keep the native diagnostic without duplicating the file bytes.
            detail = re.sub(r"(?i)[a-f0-9]{80,}", "<hex content>", str(error))
            observed[label] = {"error": detail[:1000]}
        else:
            observed[label] = {"width": width}
    if ("invalid function 'rs_fromgeotiff'" not in observed["recorded_loader"].get("error", "").lower()
            or "invalid function 'st_readraster'" not in observed["canonical_name_only"].get("error", "").lower()
            or not observed["canonical_with_path"].get("error")
            or any(observed[name] != {"width": 10}
                   for name in ("canonical_with_bytes", "documented_path_loader"))):
        raise ValueError("The observed controls differ: " + json.dumps(observed))
    with args.output.open("x") as f:
        json.dump({"api": "sql:RS_DimSize", "scope": "Matched SQL expression controls on Original",
                   "trace_source": sources["response.txt"], "fixture": fixture.name,
                   "fixture_sha256": sha256(content).hexdigest(), "fixture_bytes": len(content),
                   "runtime_helper_sha256": sha256((prefix / "sedona_runtime.py").read_bytes()).hexdigest(),
                   "observed": observed, "provider_calls": 0, "scored_trials": 0}, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
