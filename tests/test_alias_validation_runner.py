import hashlib
import json
from pathlib import Path
import sys

from workflow.alias_validation_runner import COMMAND_CHECKS, PLAN_SCHEMA, run_validation_plan


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True) + "\n")
    return path


def binding(path):
    data = path.read_bytes()
    return {"path": str(path.resolve()), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def test_plan_runs_without_shell_and_emits_full_receipt(tmp_path):
    source = tmp_path / "proposal" / "alias.py"
    source.parent.mkdir()
    source.write_text("def clearer(value):\n    return value\n")
    interface = source.with_name("ALIASES.md")
    interface.write_text("clearer\n")
    proposal = write_json(source.with_name("proposal.json"), {
        "artifacts": {"alias": {**binding(source), "target": "package/alias.py"},
                      "alias_interface": binding(interface)},
        "aliases": [{"alias_id": "a-1", "name": "clearer", "target_function": "x"}],
    })
    selected = write_json(tmp_path / "selected.json", ["x"])
    ledger = write_json(tmp_path / "ledger.json", {"records": []})
    support = tmp_path / "check.py"
    support.write_text("print('PASS')\n")
    commands = {name: {"argv": [sys.executable, "{support}/check.py"],
                       "cwd": "workspace", "marker": "PASS"}
                for name in COMMAND_CHECKS}
    plan = write_json(tmp_path / "plan.json", {
        "schema": PLAN_SCHEMA,
        "proposal": binding(proposal), "selected_manifest": binding(selected),
        "ledger": binding(ledger), "source_artifact": binding(source),
        "source_target": "package/alias.py", "covered_alias_ids": ["a-1"],
        "support_files": [{"artifact": binding(support), "target": "check.py"}],
        "commands": commands, "timeout_seconds": 30,
    })
    result = run_validation_plan(plan, tmp_path / "result")
    assert result["status"] == "passed"
    assert set(result["checks"]) == set(COMMAND_CHECKS) | {"installation"}
    assert all(row["status"] == "passed" for row in result["checks"].values())
    assert (tmp_path / "result" / "workspace" / "installed" / "package" / "alias.py").exists()
