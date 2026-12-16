import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SCRIPT = (Path(__file__).resolve().parents[1] / "scripts" / "sedonadb"
          / "run_treatment_authoring_controller.py")
SPEC = importlib.util.spec_from_file_location("sedona_authoring_controller", SCRIPT)
controller = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(controller)


class SedonaTreatmentAuthoringControllerTests(unittest.TestCase):
    def plan(self, root: Path, *, hints=2):
        release = root / "release"
        for relative in controller.REQUIRED_RELEASE_FILES:
            path = release / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# " + relative + "\n")
        key = root / "provider.key"
        key.write_text("unit-test-secret\n")
        alias_request = root / "alias-request.json"
        alias_request.write_text('{"kind":"alias"}\n')
        alias_readiness = root / "alias-readiness.json"
        alias_readiness.write_text(json.dumps({
            "request": controller.bound_file(alias_request),
        }, sort_keys=True) + "\n")
        hint_readiness = root / "hint-readiness.json"
        hint_requests = []
        for number in range(hints):
            request = root / f"hint-request-{number}.json"
            request.write_text(json.dumps({"kind": "hint", "number": number}) + "\n")
            hint_requests.append(request)
        hint_readiness.write_text(json.dumps({
            "request_previews": [controller.bound_file(path) for path in hint_requests],
        }, sort_keys=True) + "\n")
        value = {
            "schema": controller.SCHEMA,
            "release_root": str(release),
            "release_id": "unit-test-release",
            "release_files": {
                relative: {
                    "sha256": controller.sha256(release / relative),
                    "bytes": (release / relative).stat().st_size,
                }
                for relative in controller.REQUIRED_RELEASE_FILES
            },
            "python": sys.executable,
            "key_file": str(key),
            "controller_root": str(root / "controller"),
            "provider_capacity": 3,
            "poll_seconds": 1,
            "stable_samples": 1,
            "worker_markers": [
                {"id": "lane-a", "patterns": ["condition-a-v1", "condition-a-v2"]},
                {"id": "lane-b", "patterns": ["condition-b-v1", "condition-b-v2"]},
            ],
            "alias": {
                "readiness": controller.bound_file(alias_readiness),
                "request": controller.bound_file(alias_request),
                "output": str(root / "alias-result"),
            },
            "hints": [
                {
                    "readiness": controller.bound_file(hint_readiness),
                    "request": controller.bound_file(hint_requests[number]),
                    "output": str(root / f"hint-result-{number}"),
                }
                for number in range(hints)
            ],
        }
        path = root / "plan.json"
        path.write_text(json.dumps(value, sort_keys=True) + "\n")
        return path, value, controller.sha256(path)

    def test_plan_and_release_are_hash_bound(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path, value, digest = self.plan(root)
            self.assertEqual(controller.load_plan(path, digest)["release_id"],
                             "unit-test-release")
            controller.verify_release(value)

            path.write_text(path.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "expected SHA-256"):
                controller.load_plan(path, digest)

    def test_changed_release_file_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path, value, digest = self.plan(root)
            controller.load_plan(path, digest)
            (Path(value["release_root"]) / "workflow" / "model_adapter.py").write_text(
                "# changed\n")
            with self.assertRaisesRegex(ValueError, "Changed release file"):
                controller.verify_release(value)

    def test_provider_keeps_virtual_environment_invocation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _, plan, _ = self.plan(root)
            entrypoint = root / "venv" / "bin" / "python"
            entrypoint.parent.mkdir(parents=True)
            entrypoint.symlink_to(sys.executable)
            plan["python"] = str(entrypoint)
            with patch.object(sys, "executable", str(entrypoint)):
                _, provider_python, _ = controller.verify_release(plan)
                self.assertEqual(provider_python, entrypoint)
            with self.assertRaisesRegex(ValueError, "pinned Python"):
                controller.verify_release(plan)

    def test_changed_bound_request_is_rejected_before_call(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path, value, digest = self.plan(root)
            Path(value["alias"]["request"]["path"]).write_text("{}\n")
            with self.assertRaisesRegex(ValueError, "Changed bound file"):
                controller.load_plan(path, digest)

    def test_plan_change_after_load_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path, value, digest = self.plan(root)
            plan = controller.load_plan(path, digest)
            path.write_text(path.read_text() + " ")
            with self.assertRaisesRegex(ValueError, "expected SHA-256"):
                controller.verify_runtime_inputs(plan, path, digest)

    def test_request_change_during_provider_boundary_fails_closed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_path, value, digest = self.plan(root, hints=1)

            def mutate_request(readiness, command, output, timeout_s):
                Path(value["alias"]["request"]["path"]).write_text("{}\n")
                return {}

            aliases = SimpleNamespace(
                AUTHORING_SCHEMA="aideal.registered-sql-alias-authoring/v1",
                verify_alias_authoring=lambda path: json.loads(Path(path).read_text()),
                run_alias_authoring_request=mutate_request)
            hints = SimpleNamespace(
                verify_source_hint_authoring=lambda path: json.loads(Path(path).read_text()),
                run_source_hint_authoring_request=lambda *args, **kwargs: {})
            with patch.object(controller, "import_release_modules",
                              return_value=(aliases, hints)), patch.object(
                                  controller, "wait_for_slot", return_value={}):
                with self.assertRaisesRegex(ValueError, "Changed bound file"):
                    controller.run(plan_path, digest)

    def test_worker_lane_counts_shell_and_child_once_and_accepts_successor(self):
        markers = [
            {"id": "lane-a", "patterns": ["condition-a-v1", "condition-a-v2"]},
            {"id": "lane-b", "patterns": ["condition-b-v1", "condition-b-v2"]},
            {"id": "lane-c", "patterns": ["condition-c-v1"]},
        ]
        rows = [
            (10, "sh -c python condition-a-v1"),
            (11, "python condition-a-v1"),
            (12, "python condition-b-v2"),
            (13, "python unrelated"),
        ]
        active = controller.active_markers(markers, rows)
        self.assertEqual(active, {"lane-a": [10, 11], "lane-b": [12], "lane-c": []})
        self.assertEqual(sum(bool(pids) for pids in active.values()), 2)

    def test_private_key_is_temporary_and_plan_leak_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            key = Path(temporary) / "key"
            key.write_text("private-test-key\n")
            with patch.dict(os.environ, {"GOOGLE_API_KEY": "old-google",
                                         "GEMINI_API_KEY": "old-gemini"}, clear=False):
                with controller.private_provider_key(key):
                    self.assertEqual(os.environ["GOOGLE_API_KEY"], "private-test-key")
                    self.assertNotIn("GEMINI_API_KEY", os.environ)
                self.assertEqual(os.environ["GOOGLE_API_KEY"], "old-google")
                self.assertEqual(os.environ["GEMINI_API_KEY"], "old-gemini")
                with self.assertRaisesRegex(ValueError, "may not appear"):
                    with controller.private_provider_key(
                            key, forbidden_text="accidental private-test-key disclosure"):
                        pass

    def test_run_orders_alias_then_hints_and_preserves_receipts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_path, _, digest = self.plan(root, hints=2)
            calls = []

            plan = json.loads(plan_path.read_text())

            def save_receipt(kind, readiness, request, command, output):
                output = Path(output)
                output.mkdir(parents=True)
                receipt = controller.seal_record({
                    "schema": ("aideal.registered-sql-alias-authoring/v1" if kind == "alias"
                               else "aideal.source_hint_authoring_result.v1"),
                    "status": "response_validated_source_unchanged",
                    "provider_calls": 1,
                    "provider_command": command,
                    "readiness": readiness,
                    "request": request,
                    "source_modified": False,
                    "installation_performed": False,
                    "usage": {"input_tokens": 10, "output_tokens": 2},
                    "artifacts": [readiness, request],
                })
                (output / "AUTHORING.json").write_text(json.dumps(receipt) + "\n")
                calls.append(kind)
                return receipt

            aliases = SimpleNamespace(
                AUTHORING_SCHEMA="aideal.registered-sql-alias-authoring/v1",
                verify_alias_authoring=lambda path: json.loads(Path(path).read_text()),
                run_alias_authoring_request=lambda readiness, command, output,
                timeout_s: save_receipt(
                    "alias", plan["alias"]["readiness"],
                    plan["alias"]["request"], command, output))
            hints = SimpleNamespace(
                verify_source_hint_authoring=lambda path: json.loads(Path(path).read_text()),
                run_source_hint_authoring_request=lambda readiness, request, command,
                output, timeout_s: save_receipt(
                    "hint", plan["hints"][len(calls) - 1]["readiness"],
                    plan["hints"][len(calls) - 1]["request"], command, output))
            with patch.object(controller, "import_release_modules",
                              return_value=(aliases, hints)), patch.object(
                                  controller, "wait_for_slot", return_value={}):
                result = controller.run(plan_path, digest)

            self.assertEqual(result["status"], "complete")
            self.assertEqual(calls, ["alias", "hint", "hint"])
            state = json.loads((root / "controller" / "STATE.json").read_text())
            self.assertEqual(state["status"], "complete")
            self.assertEqual([row["provider_calls"] for row in state["jobs"]], [1, 1, 1])
            for row in state["jobs"]:
                self.assertEqual(controller.sha256(Path(row["receipt"])),
                                 row["receipt_sha256"])

    def test_restart_reuses_exact_alias_receipt_without_second_call(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_path, value, digest = self.plan(root, hints=1)
            command = [sys.executable,
                       str(Path(value["release_root"]).resolve()
                           / "workflow/model_adapter.py")]
            calls = []

            def write_receipt(kind, job, output):
                output = Path(output)
                output.mkdir(parents=True, exist_ok=True)
                receipt = controller.seal_record({
                    "schema": ("aideal.registered-sql-alias-authoring/v1" if kind == "alias"
                               else "aideal.source_hint_authoring_result.v1"),
                    "status": "response_validated_source_unchanged",
                    "provider_calls": 1,
                    "provider_command": command,
                    "readiness": job["readiness"],
                    "request": job["request"],
                    "source_modified": False,
                    "installation_performed": False,
                    "artifacts": [job["readiness"], job["request"]],
                })
                (output / "AUTHORING.json").write_text(json.dumps(receipt) + "\n")
                return receipt

            def alias_once(readiness, provider_command, output, timeout_s):
                calls.append("alias")
                write_receipt("alias", value["alias"], output)
                raise RuntimeError("simulated crash after paid alias receipt")

            aliases = SimpleNamespace(
                AUTHORING_SCHEMA="aideal.registered-sql-alias-authoring/v1",
                verify_alias_authoring=lambda path: json.loads(Path(path).read_text()),
                run_alias_authoring_request=alias_once)
            hints = SimpleNamespace(
                verify_source_hint_authoring=lambda path: json.loads(Path(path).read_text()),
                run_source_hint_authoring_request=lambda readiness, request, command,
                output, timeout_s: write_receipt("hint", value["hints"][0], output))
            with patch.object(controller, "import_release_modules",
                              return_value=(aliases, hints)), patch.object(
                                  controller, "wait_for_slot", return_value={}):
                with self.assertRaisesRegex(RuntimeError, "simulated crash"):
                    controller.run(plan_path, digest)

            aliases.run_alias_authoring_request = lambda *args, **kwargs: calls.append(
                "duplicate-alias")
            with patch.object(controller, "import_release_modules",
                              return_value=(aliases, hints)), patch.object(
                                  controller, "wait_for_slot", return_value={}):
                result = controller.run(plan_path, digest)
            self.assertEqual("complete", result["status"])
            self.assertEqual(["alias"], calls)
            self.assertEqual("reused_exact_receipt",
                             result["jobs"][0]["controller_action"])
            self.assertEqual("provider_called", result["jobs"][1]["controller_action"])


if __name__ == "__main__":
    unittest.main()
