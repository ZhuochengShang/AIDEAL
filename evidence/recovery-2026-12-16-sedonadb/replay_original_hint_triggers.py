"""Check that the control scaffold reproduces the exact three saved native failures."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import textwrap

from scripts.sedonadb.prepare_treatment_controls import open_ledger, validate_hint_trigger
from workflow.source_hint_authoring import _diagnostic_message

release, ready, ledger = map(Path, sys.argv[1:])
template = (release / "scripts/sedonadb/treatment_control_scaffold.py").read_text()
_, records = open_ledger(ledger)
by_case = {row["case_id"]: row for row in records["records"]}
outcomes = []
for case in json.loads(ready.read_bytes())["candidates"]:
    kind, message = _diagnostic_message(case)
    key, code = case["case_id"], case["failed_program_excerpt"]
    validate_hint_trigger({"trigger_code": code, "error_type": kind, "original_message": message},
                          by_case[key])
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "control.py"
        path.write_text(template.replace("        # AIDEAL_CONTROL_CODE", textwrap.indent(code, "        ")))
        run = subprocess.run([sys.executable, "-B", path], cwd=tmp, capture_output=True,
                             text=True, timeout=120)
    markers = [json.loads(line.removeprefix("__AIDEAL_ERROR__"))
               for line in run.stdout.splitlines() if line.startswith("__AIDEAL_ERROR__")]
    if run.returncode == 0 or len(markers) != 1 or (markers[0]["type"], markers[0]["message"]) != (kind, message):
        raise ValueError(f"{key}: saved native diagnostic differs from scaffold replay {markers!r}")
    outcomes.append({"api_id": case["requested_target"]["api_id"], "case_id": key,
                     "native_diagnostic": message, "terminal_type": markers[0]["terminal"]["type"],
                     "original_reproduced": True})
print(json.dumps({"cases": outcomes, "provider_calls": 0, "evaluation_trials": 0,
                  "readiness_sha256": hashlib.sha256(ready.read_bytes()).hexdigest(),
                  "scaffold_sha256": hashlib.sha256(template.encode()).hexdigest()}, indent=2))
