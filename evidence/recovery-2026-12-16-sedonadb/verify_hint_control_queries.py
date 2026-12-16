"""Replay the published development fixtures on the measured SedonaDB wheel."""
import hashlib
import json
from pathlib import Path
import sys

from sedona_runtime import initialize_sedona

corpus = Path(sys.argv[1])
fixtures = json.loads(corpus.read_bytes())
module = initialize_sedona()
from sedonadb import _lib

db = module.connect()
cases = {}
for target, case in fixtures["cases"].items():
    values = db.sql(case["valid_sql"]).to_arrow_table().column(0).to_pylist()
    if values != case["expected_values"]:
        raise ValueError(f"{target}: unexpected output {values!r}")
    try:
        db.sql(case["nearby_sql"]).to_arrow_table()
    except _lib.SedonaError as error:
        if str(error) != case["expected_error"]:
            raise ValueError(f"{target}: unexpected diagnostic {str(error)!r}") from error
        cases[target] = {"values": values, "error_type": "sedonadb._lib.SedonaError",
                         "error_message": str(error)}
    else:
        raise ValueError(f"{target}: invalid input accepted")
print(json.dumps({"source_revision": fixtures["source_revision"],
                  "fixtures_sha256": hashlib.sha256(corpus.read_bytes()).hexdigest(),
                  "native_binary_sha256": hashlib.sha256(Path(_lib.__file__).read_bytes()).hexdigest(),
                  "development_control_executions": 2 * len(cases),
                  "evaluation_trials": 0, "provider_calls": 0, "cases": cases}, indent=2))
