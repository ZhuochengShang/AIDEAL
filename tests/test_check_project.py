"""The project checker must discover pytest functions as well as unittest cases."""
import importlib.util
from pathlib import Path

import pytest

path = Path(__file__).resolve().parents[1] / 'scripts/check_project.py'
spec = importlib.util.spec_from_file_location('project_check_under_test', path)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


@pytest.mark.parametrize('passing', [False, True])
def test_actual_pytest_discovery_and_exit_status(tmp_path, passing):
    root = tmp_path / 'project'
    files = {
        'scripts/aideal': 'print("synthetic CLI")\n',
        'vendor/aideal_engine/src/aideal/__init__.py': '',
        'vendor/aideal_engine/src/aideal/cli.py': 'print("synthetic engine")\n',
        'tests/test_sample.py': 'def test_pytest_function():\n    assert ' + str(passing) + '\n',
        'tests/test_code_map_ui.cjs': 'require("node:test")("synthetic UI", () => {});\n',
        'scripts/build_code_map.py': 'print("synthetic code map")\n',
        'workflow/example.py': 'print("synthetic source")\n',
    }
    for name, content in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    result = checker.check(root, tmp_path / 'report', tests=True)
    python = next(row for row in result['checks'] if row['name'] == 'python_tests')
    assert python['status'] == ('pass' if passing else 'fail')
    assert python['tests_run'] == 1
    assert python['tests_failed'] == (0 if passing else 1)
    assert python['tests_errors'] == 0 and python['tests_skipped'] == 0
    assert any(row['path'] == 'workflow/example.py' for row in result['source_files'])
    if not passing:
        assert not result['passed']


def test_checker_includes_research_suites_without_importing_them_together(tmp_path):
    root = tmp_path / "checkout"
    for directory in ("tests", "studies/followups", "scripts/revision_followup"):
        suite = root / directory
        suite.mkdir(parents=True)
        (suite / "test_sample.py").write_text("def test_ok(): pass\n")
    # This fixture exercises discovery and receipts. It has no controller or UI.
    report = checker.check(root, tmp_path / "report", tests=True)
    actual = {row["name"]: row["tests_run"] for row in report["checks"] if "tests_run" in row}
    assert actual == {"python_tests": 1, "followup_tests": 1, "revision_tests": 1}
