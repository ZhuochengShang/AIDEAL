"""Offline execution checks for the isolated Python source-hint adapter."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from scripts.source_hint_python_control_adapter import tree_digest
from workflow.ablation import bind, digest
from workflow.execution import invoke
from workflow.treatment_versions import _run


class SourceHintPythonAdapterTests(unittest.TestCase):
    def setUp(self):
        saved = os.environ.pop("GIT_CONFIG_COUNT", None)
        if saved is not None:
            self.addCleanup(os.environ.__setitem__, "GIT_CONFIG_COUNT", saved)
        temporary = tempfile.TemporaryDirectory(prefix="aideal-python-hint-adapter-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.source = self.root / "source"
        package = self.source / "pkg"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("")
        self.baseline = package / "lib.py"
        self.baseline.write_text('''def check(x):
    if x < 0:
        raise ValueError(f"bad {x}")
    return x
''')
        _run(self.source, "init", "-b", "original")
        _run(self.source, "add", ".")
        _run(self.source, "commit", "-m", "Pinned source")
        self.revision = _run(self.source, "rev-parse", "HEAD")
        runtime = self.root / "runtime" / "pkg"
        runtime.mkdir(parents=True)
        (runtime / "__init__.py").write_text("")
        (runtime / "lib.py").write_bytes(self.baseline.read_bytes())
        self.runtime = runtime
        self.candidate = self.root / "candidate.py"
        self.candidate.write_text(self.baseline.read_text().replace(
            'f"bad {x}"', '(f"bad {x}") + " [AIDEAL fix:positive] pass x >= 0"'))
        self.scaffold = self.root / "scaffold.py"
        self.scaffold.write_text('''import json
import sys
try:
    def run():
        __AIDEAL_CODE__
        print("__AIDEAL_REACHED__")
    run()
except Exception as exc:
    print("__AIDEAL_ERROR__" + json.dumps(
        {"type": type(exc).__name__, "message": str(exc)}), file=sys.stderr)
    raise SystemExit(1)
''')
        self.context = self.root / "context.json"
        self.context.write_text(json.dumps({
            "schema_version": 1, "language": "python",
            "interpreter": bind(Path(sys.executable)),
            "source_revision": self.revision,
            "runtime_package_root": str(runtime),
            "runtime_tree_sha256": tree_digest(runtime),
            "package_name": "pkg", "scaffold": bind(self.scaffold),
            "scaffold_marker": "__AIDEAL_CODE__", "timeout_s": 30,
            "artifacts": [],
        }))
        self.adapter = (Path(__file__).resolve().parents[1] / "scripts" /
                        "source_hint_python_control_adapter.py")

    def request(self, variant):
        value = {
            "protocol": "native_hint_development_v1", "case_id": "case-one",
            "role": "trigger", "variant": variant,
            "code": "from pkg.lib import check\ncheck(-1)",
            "source_root": str(self.source),
            "source_overrides": {}, "source_bindings": [bind(self.baseline)],
            "checker_context_path": str(self.context),
        }
        if variant == "candidate":
            value["source_overrides"] = {"pkg/lib.py": bind(self.candidate)}
        return value

    def test_baseline_and_candidate_emit_distinct_bound_diagnostics(self):
        for variant, message in (
                ("baseline", "bad -1"),
                ("candidate", "bad -1 [AIDEAL fix:positive] pass x >= 0")):
            request = self.request(variant)
            process = invoke([sys.executable, str(self.adapter)], request,
                             self.root / variant, 30)
            self.assertEqual(process["status"], "ok")
            payload = process["payload"]
            self.assertEqual(payload["request_sha256"], digest(request))
            self.assertEqual(payload["error_type"], "ValueError")
            self.assertEqual(payload["error_message"], message)
            self.assertFalse(payload["execution_pass"])


if __name__ == "__main__":
    unittest.main()
