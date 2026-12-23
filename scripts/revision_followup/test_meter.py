"""Offline checks. No secrets, lab files or provider connections are required."""

import contextlib
import fcntl
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import meter
else:
    import meter


class FakeScheduler:
    @contextlib.contextmanager
    def provider_slot(self, config, ref, location, state):
        self.receipt_location = location
        yield "offline"

    def verify_plan_inputs(self, ref, config):
        pass

    @contextlib.contextmanager
    def private_provider_environment(self, key):
        yield {"GOOGLE_API_KEY": "offline", "AIDEAL_GOOGLE_MAX_RETRIES": "2"}


class MeterTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.here = Path(temp.name).resolve() / "staged"
        self.bank = self.here / "tslearn"
        self.bank.mkdir(parents=True)
        self.total = self.here / "meter/total.json"
        self.stop = self.here / "STOP"
        self.folder = self.bank / "development/test/R0"
        self.config = dict(model=meter.MODEL, cap_usd=30, files={})
        meter.save(self.bank / "eligible.json", ["api1", "api2"])
        (self.here / "meter.py").write_bytes(Path(meter.__file__).read_bytes())
        for f in ("tslearn/eligible.json", "meter.py"):
            self.config["files"][f] = meter.digest((self.here / f).read_bytes())
        meter.save(self.here / "release.json", self.config)
        self.mock = FakeScheduler()
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        fake = SimpleNamespace(
            APP=self.here,
            ADAPTER="fake.py",
            preflight=lambda: (self.mock, {"key_file": "unused"}, {}),
        )
        self.stack.enter_context(patch.object(meter, "HERE", self.here))
        self.stack.enter_context(patch.object(meter, "shared", return_value=fake))
        self.send = self.stack.enter_context(patch.object(meter.subprocess, "run"))
        self.response = dict(
            usage=dict(input_tokens=120, output_tokens=20),
            finish_reason="STOP",
            truncated=False,
            code="answer",
        )
        self.send.return_value = subprocess.CompletedProcess([], 0, json.dumps(self.response))

    def ask(self, **changes):
        args = dict(
            bank="tslearn",
            api="api1",
            stage="R0",
            folder=self.folder,
            system="system",
            user="public problem",
        )
        return meter.ask(**{**args, **changes})

    def test_resume_uses_one_ticket_without_requesting_a_key(self):
        with self.assertRaisesRegex(RuntimeError, "lease"):
            self.ask()
        with meter.worker_lease():
            self.assertEqual(self.ask(), "answer")
        self.assertEqual(self.ask(), "answer")
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(self.send.call_args.kwargs["env"]["AIDEAL_GOOGLE_MAX_RETRIES"], "1")
        self.assertTrue(self.mock.receipt_location.is_relative_to(self.here))
        self.assertNotIn("offline", (self.folder / "request.json").read_text())
        data = meter.read(self.total)
        self.assertEqual((data["charged_or_held"], data["requests"], data["settled"]), (240, 1, 1))
        for change in (
            dict(user="different"),
            dict(max_tokens=15),
            dict(folder=self.folder.parent / "new"),
        ):
            with self.assertRaisesRegex(RuntimeError, "Changed request"):
                self.ask(**change)
        meter.save(self.folder / "response.json", {"code": "altered"})
        with self.assertRaisesRegex(RuntimeError, "evidence"):
            self.ask()
        self.assertTrue(self.stop.exists())
        self.assertEqual(self.send.call_count, 1)

    def test_development_and_paired_evaluation_have_distinct_tickets(self):
        with meter.worker_lease():
            for stage in ("R0", "R1", "R2", "author"):
                self.ask(stage=stage, folder=self.folder.parent / stage)
            with self.assertRaises(FileNotFoundError):
                self.ask(stage="eval_d1", api="problem")
            meter.save(
                self.here / "independent-release.json",
                dict(self.config, problems={"tslearn": ["problem"]}),
            )
            with self.assertRaisesRegex(RuntimeError, "problem"):
                self.ask(stage="eval_d1", api="other")
            for stage in ("eval_d1", "eval_d2"):
                self.ask(stage=stage, api="problem", folder=self.bank / "test" / stage)
        self.assertEqual(meter.read(self.total)["settled"], 6)
        self.assertEqual(self.send.call_count, 6)

    def test_native_banks_have_separate_release_ids_but_share_the_meter(self):
        banks = ("tslearn", "mdanalysis")
        (self.here / "evaluate.py").write_text("test")
        for name in banks:
            meter.save(self.here / name / "eligible.json", ["api1", "api2"])
            filename = name + "/eligible.json"
            self.config["files"][filename] = meter.digest((self.here / filename).read_bytes())
        meter.save(self.here / "release.json", self.config)
        dev = meter.release("release.json")[1]
        with meter.worker_lease():
            for name in banks:
                path = self.here / name
                meter.save(path / "verified.json", {"complete": True})
                (path / "D2.md").write_text(name)
                files = {
                    f: meter.digest((self.here / f).read_bytes())
                    for f in ("evaluate.py", name + "/verified.json", name + "/D2.md")
                }
                release = dict(
                    self.config,
                    files=files,
                    development=dev,
                    repairs=0,
                    problems={name: ["native-q"]},
                )
                meter.save(path / "evaluation-release.json", release)
                self.ask(
                    bank=name, api="native-q", stage="eval_d1", folder=path / "native/q/eval_d1"
                )
            total = meter.read(self.total)
            self.assertEqual(total["charged_or_held"], 480)
            self.assertEqual(set(total["native_releases"]), set(banks))
            meter.save(path / "evaluation-release.json", dict(release, changed=True))
            with self.assertRaisesRegex(RuntimeError, "Native release changed"):
                self.ask(
                    bank=name, api="native-q", stage="eval_d2", folder=path / "native/q/eval_d2"
                )
            meter.save(self.total, dict(total, evaluation_release="prior-release"))
            with self.assertRaisesRegex(RuntimeError, "global evaluation"):
                self.ask(
                    bank=name, api="native-q", stage="eval_d2", folder=path / "native/q/eval_d2"
                )
        self.assertEqual(self.send.call_count, 2)

    def test_refuse_unapproved_inputs_and_release_drift(self):
        with meter.worker_lease():
            for change in (
                dict(api="not_in_bank"),
                dict(stage="R3"),
                dict(max_tokens=0),
                dict(folder=self.here.parent),
                dict(stage="test"),
            ):
                with self.assertRaises(RuntimeError):
                    self.ask(**change)
            meter.save(self.here / "release.json", dict(self.config, cap_usd=31))
            with self.assertRaises(RuntimeError):
                self.ask()
            meter.save(self.here / "release.json", self.config)
            meter.save(self.bank / "eligible.json", ["api1", "api2", "api3"])
            with self.assertRaisesRegex(RuntimeError, "Released file"):
                self.ask()
        self.send.assert_not_called()

    def test_global_cap_includes_settled_requests(self):
        with meter.worker_lease(), patch.object(meter, "LIMIT", 25_900):
            self.ask()
            with self.assertRaisesRegex(RuntimeError, "authorization"):
                self.ask(api="api2", folder=self.folder.parent / "next")
        self.assertEqual(self.send.call_count, 1)
        self.assertTrue(self.stop.exists())

    def test_second_worker_respects_live_reservation(self):
        owner = "meter/slots/other/active.lock"
        path = self.here / owner
        path.parent.mkdir(parents=True)
        with path.open("a") as stream, meter.worker_lease():
            fcntl.flock(stream, fcntl.LOCK_EX)
            meter.save(
                self.total,
                dict(
                    charged_or_held=meter.LIMIT - 100,
                    requests=1,
                    settled=0,
                    pending={"other": owner},
                ),
            )
            with self.assertRaisesRegex(RuntimeError, "authorization"):
                self.ask()
        self.send.assert_not_called()

    def test_prior_study_binding_is_read_only(self):
        prior = self.here.parent / "baseline"
        prior.mkdir()
        legacy = prior / "budget.py"
        legacy.write_text("def preflight(): return 'offline'")
        self.stack.close()
        with (
            patch.object(meter, "HERE", self.here),
            patch.object(meter, "directory", return_value=prior),
        ):
            with self.assertRaisesRegex(RuntimeError, "binding changed"):
                meter.preflight()
            with patch.object(meter, "SHARED_SHA", meter.digest(legacy.read_bytes())):
                self.assertEqual(meter.preflight(), "offline")
        self.assertEqual(list(prior.iterdir()), [legacy])

    def test_ambiguous_request_remains_reserved_even_if_stop_removed(self):
        self.send.side_effect = subprocess.TimeoutExpired("mock", 340)
        with meter.worker_lease(), self.assertRaisesRegex(RuntimeError, "TimeoutExpired"):
            self.ask()
        self.assertTrue(self.stop.exists())
        self.assertGreater(meter.read(self.total)["charged_or_held"], 240)
        self.assertEqual(meter.read(self.total)["settled"], 0)
        self.stop.unlink()
        with meter.worker_lease(), self.assertRaisesRegex(RuntimeError, "Unsettled"):
            self.ask(api="api2", folder=self.folder.parent / "next")
        self.assertTrue(self.stop.exists())
        self.assertEqual(self.send.call_count, 1)

    def test_provider_error_is_redacted(self):
        self.send.return_value = subprocess.CompletedProcess([], 1, "", "secret RESOURCE_EXHAUSTED")
        with meter.worker_lease(), self.assertRaisesRegex(RuntimeError, "RESOURCE_EXHAUSTED"):
            self.ask()
        self.assertNotIn("secret", (self.folder / "provider_error.json").read_text())
        self.assertTrue(self.stop.exists())

    def test_unusable_response_costs_tokens_but_does_not_execute(self):
        self.response.update(finish_reason="MAX_TOKENS", truncated=True)
        self.send.return_value.stdout = json.dumps(self.response)
        with meter.worker_lease():
            self.assertEqual(self.ask(), "")
        self.assertEqual(meter.read(self.total)["settled"], 1)
        self.assertFalse(self.stop.exists())

    def test_missing_usage_stops_and_preserves_response(self):
        del self.response["usage"]
        self.send.return_value.stdout = json.dumps(self.response)
        with meter.worker_lease(), self.assertRaises(RuntimeError):
            self.ask()
        self.assertEqual(meter.read(self.folder / "response.json"), self.response)
        self.assertTrue(self.stop.exists())
        self.assertEqual(meter.read(self.total)["settled"], 0)

    def test_missing_ledger_stops_new_dispatch(self):
        with meter.worker_lease():
            self.ask()
            self.total.unlink()
            with self.assertRaisesRegex(RuntimeError, "ledger missing"):
                self.ask(api="api2", folder=self.folder.parent / "new")
        self.assertTrue(self.stop.exists())
        self.assertEqual(self.send.call_count, 1)


if __name__ == "__main__":
    unittest.main()
