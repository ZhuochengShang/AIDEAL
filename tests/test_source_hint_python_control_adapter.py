"""Offline execution checks for the isolated Python source-hint adapter."""

import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from scripts.source_hint_python_control_adapter import bound_trigger, tree_digest
from workflow.ablation import bind, digest
from workflow.execution import invoke
from workflow.native_hints import _check_pair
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
        raise ValueError(
            f"bad {x}"
        )
    if x == 0:
        raise ValueError("bad -1")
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
            "trigger_site": {"path": "pkg/lib.py", "function": "check", "line": 3},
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

    def control(self, variant, role="trigger", code=None, folder=None):
        request = self.request(variant)
        request["role"] = role
        if code is not None:
            request["code"] = code
        process = invoke([sys.executable, str(self.adapter)], request,
                         self.root / (folder or role) / variant, 30)
        self.assertEqual(process["status"], "ok", process)
        self.assertEqual(process["payload"]["request_sha256"], digest(request))
        return process["payload"]

    def test_baseline_and_candidate_emit_distinct_bound_diagnostics(self):
        pair = []
        for variant, message in (
                ("baseline", "bad -1"),
                ("candidate", "bad -1 [AIDEAL fix:positive] pass x >= 0")):
            payload = self.control(variant)
            pair.append(payload)
            self.assertEqual(payload["error_type"], "ValueError")
            self.assertEqual(payload["error_message"], message)
            self.assertFalse(payload["execution_pass"])
            self.assertTrue(payload["target_reached"])
            self.assertEqual(payload["verified_trigger_site"],
                             json.loads(self.context.read_text())["trigger_site"])
            self.assertNotIn(str(self.root), payload["public_feedback"])
        hint = {"original_message": "bad -1",
                "emitted_message": "bad -1 [AIDEAL fix:positive] pass x >= 0"}
        self.assertTrue(_check_pair(hint, "trigger", *pair))

    def test_other_controls_still_compare_baseline_and_candidate(self):
        for role, arg in (("corrected", 1), ("valid", 2), ("nearby_negative", 0)):
            code = f"from pkg.lib import check\nassert check({arg}) == {arg}"
            pair = [self.control(variant, role, code) for variant in ("baseline", "candidate")]
            self.assertTrue(_check_pair({}, role, *pair))
            for outcome in pair:
                self.assertEqual(outcome["target_reached"], role != "nearby_negative")

    def test_same_text_does_not_prove_reach(self):
        cases = {
            "caller": 'print("__AIDEAL_REACHED__")\nraise ValueError("bad -1")',
            "other-line": "from pkg.lib import check\ncheck(0)",
            "earlier-error": ('from pkg.lib import check\ntry:\n    check(-1)\n'
                              'except ValueError:\n    raise ValueError("bad -1")'),
            "caller-exit": ('from pkg.lib import check\ntry:\n    check(-1)\n'
                            'except ValueError:\n'
                            '    print(\'__AIDEAL_ERROR__{"type":"ValueError","message":"bad -1"}\', '
                            'file=sys.stderr)\n    raise SystemExit(1)'),
            "duplicate": ('from pkg.lib import check\nprint(\'__AIDEAL_ERROR__{}\')\ncheck(-1)'),
        }
        for name, code in cases.items():
            with self.subTest(name=name):
                result = self.control("baseline", code=code, folder=name)
                self.assertFalse(result["execution_pass"])
                self.assertFalse(result["target_reached"])
                self.assertIsNone(result["verified_trigger_site"])

    def test_site_requires_bound_isolated_source(self):
        site = json.loads(self.context.read_text())["trigger_site"]
        request = self.request("baseline")
        for path in (str(self.baseline), "pkg/../lib.py", "another/lib.py", "pkg/__init__.py"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                bound_trigger(dict(site, path=path), request, self.source, self.runtime)
        with self.assertRaises(ValueError):
            bound_trigger(site, self.request("candidate"), self.source, self.runtime)

    def test_unpinned_or_mismatched_site_is_not_attributed(self):
        context = json.loads(self.context.read_text())
        for name in ("wrong-function", "missing-binding"):
            if name == "wrong-function":
                context["trigger_site"]["function"] = "other"
            else:
                del context["trigger_site"]
            self.context.write_text(json.dumps(context))
            result = self.control("baseline", folder=name)
            self.assertEqual(result["error_message"], "bad -1")
            self.assertFalse(result["target_reached"])


if __name__ == "__main__":
    unittest.main()
