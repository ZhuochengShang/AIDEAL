"""No-network tests for the independent microbenchmark runner."""

import fcntl
import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

if __package__:
    from . import independent as run
else:
    import independent as run

meter = run.meter


def example(lib):
    if run.HAS_WORKERS:
        from studies.discovery.bank import module

        return next(c for c in module(lib).cases() if c["kind"] == "micro")
    # Simulate the shape of receipts only. These data are unrelated to the bank.
    from studies.discovery_protocol.bank import CATALOG

    return dict(
        targets=[next(iter(CATALOG[lib]["routes"]))],
        kind="micro",
        reference="private reference",
        output_contract="Return a number",
        fixtures=[dict(input=[i], expected=i + 3) for i in range(3)],
    )


def receipts(lib, case, matched=True, target=True):
    kind = (
        "compiled_call_sites"
        if lib in run.wrappers.SIGNATURE
        else "executed_scalar_expression"
        if lib == "sedonadb"
        else "python_profile"
    )
    return [
        dict(
            fixture=run.fingerprint(f),
            ran=True,
            checker="ok",
            trace="verified",
            matched=matched,
            evidence=kind,
            library_used=target,
            calls=case["targets"] if target else [],
        )
        for f in case["fixtures"]
    ]


class IndependentTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        switch = patch.object(meter, "HERE", self.root)
        switch.start()
        self.addCleanup(switch.stop)
        self.lib = "mir_eval"
        self.case = example(self.lib)
        (self.target,) = self.case["targets"]
        self.item = dict(bank=self.lib, task="public_case", targets=[self.target], prompt="Test")
        self.first = "## API Test: `" + self.target + "`\nFirst entry"
        self.second = self.first.replace("First", "Second")

    def test_live_references_reject_bad_environment_before_new_calls(self):
        pending = [self.item]
        cases = {self.item["task"]: self.case}
        with (
            patch.object(run, "execute", return_value=receipts(self.lib, self.case, matched=False)),
            patch.object(meter, "ask") as ask,
        ):
            with self.assertRaisesRegex(RuntimeError, "Failed control"):
                run.live_references(pending, cases)
            ask.assert_not_called()
        correct = receipts(self.lib, self.case)
        _, wrong, bypass = run.probes(self.lib, self.case)
        with patch.object(run, "execute", side_effect=[correct, receipts(self.lib, wrong[1])]):
            with self.assertRaisesRegex(RuntimeError, "wrong_output"):
                run.live_references(pending, cases)
        answers = [correct, receipts(self.lib, wrong[1], matched=False),
                   receipts(self.lib, bypass[1], target=False)]
        with patch.object(run, "execute", side_effect=answers) as check:
            run.live_references(pending, cases)
            for stage in run.STAGES:
                meter.save(self.root / self.lib / "independent" / self.item["task"] / stage / "result.json", {})
            run.live_references(pending, cases)
            self.assertEqual(check.call_count, 3)

    def test_target_required_on_every_fixture(self):
        rows = receipts(self.lib, self.case)
        rows[-1].update(calls=[], library_used=False)
        self.assertTrue(run.grade(self.lib, self.case, rows, False)["pass"])
        self.assertFalse(run.score(self.lib, self.case, rows)["passed"])
        with self.assertRaises(ValueError):
            run.score(self.lib, self.case, rows[:-1])
        rows[-1]["fixture"] = "stale"
        with self.assertRaises(ValueError):
            run.score(self.lib, self.case, rows)

    def test_static_calls_are_not_runtime_evidence(self):
        for lib in ("thumbnailator", "rdpro", "tslearn", "sedonadb", "mir_eval", "mdanalysis"):
            case = example(lib)
            verdict = run.score(lib, case, receipts(lib, case))
            self.assertTrue(verdict["passed"])
            self.assertEqual(verdict["runtime_target_verified"], lib not in run.wrappers.SIGNATURE)
            self.assertFalse(run.score(lib, case, receipts(lib, case, matched=False))["passed"])
            self.assertFalse(run.score(lib, case, receipts(lib, case, target=False))["passed"])
            ref, wrong, bypass = run.probes(lib, case)
            self.assertEqual(ref[2], wrong[2])
            self.assertNotEqual(ref[2], bypass[2])
            for expected, corrupt in zip(ref[1]["fixtures"], wrong[1]["fixtures"]):
                self.assertEqual(expected["input"], corrupt["input"])
                self.assertNotEqual(expected["expected"], corrupt["expected"])

    def test_regrade_controls_before_launch(self):
        checks = [receipts(self.lib, self.case)]
        _, wrong, bypass = run.probes(self.lib, self.case)
        checks += [
            receipts(self.lib, wrong[1], matched=False),
            receipts(self.lib, bypass[1], target=False),
        ]
        with (
            patch.object(meter, "ask", side_effect=AssertionError),
            patch.object(run, "execute", side_effect=checks) as execute,
        ):
            paths = run.controls(self.item, self.case, True)
            self.assertEqual(paths, run.controls(self.item, self.case, False))
            self.assertEqual(execute.call_count, 3)
            data = meter.read(self.root / paths[0])
            data["checks"][0]["matched"] = False
            meter.save(self.root / paths[0], data)
            with self.assertRaisesRegex(RuntimeError, "Failed control"):
                run.controls(self.item, self.case, False)

    def test_freeze_requires_complete_doc_and_separate_approval(self):
        dest = self.root / self.lib
        dest.mkdir()
        first, second = dest / "D1.md", dest / "D2.md"
        first.write_text(self.first)
        second.write_text(self.second)
        meter.save(dest / "eligible.json", [self.target])
        audit = dict(document=run.sha(second), bank=self.lib, changes=[self.target], complete=False)
        release = dict(files={self.lib + "/D1.md": run.sha(first)})
        meter.save(dest / "verified.json", audit)
        with self.assertRaisesRegex(RuntimeError, "Unverified README"):
            run.documents(self.lib, release)
        meter.save(dest / "verified.json", dict(audit, complete=True))
        docs = run.documents(self.lib, release)
        token = run.publish(docs, None)
        with self.assertRaisesRegex(RuntimeError, "approval"):
            run.publish(docs, "another-protocol")
        self.assertFalse((self.root / "independent-release.json").exists())
        self.assertEqual(token, run.publish(docs, token))
        self.assertFalse((self.root / "evaluation-release.json").exists())
        first.write_text(self.second)
        with self.assertRaisesRegex(RuntimeError, "Unverified README"):
            run.documents(self.lib, release)
        with self.assertRaisesRegex(RuntimeError, "Private material"):
            run.prompt(self.item, self.first + "\n/home/private/input.txt")

    def test_parallel_banks_wait_for_shared_release_and_recheck_it(self):
        # A different bank can be publishing this same approved proposal.
        proposal = {"example": "unchanged"}
        token = run.publish(proposal, None)
        attempted = Event()
        real_lock = fcntl.flock

        def observe(handle, flags):
            attempted.set()
            return real_lock(handle, flags)

        with ThreadPoolExecutor(max_workers=1) as pool:
            with run.ownership(self.root / "independent-gate"):
                with patch.object(fcntl, "flock", side_effect=observe):
                    waiting = pool.submit(run.publish, proposal, token)
                    self.assertTrue(attempted.wait(timeout=5))
                self.assertFalse((self.root / "independent-release.json").exists())
            self.assertEqual(token, waiting.result(timeout=5))

        # Waiting is allowed only at the shared release, never for duplicate output.
        with run.ownership(self.root / "mir_eval/independent"):
            with self.assertRaises(ValueError):
                with run.ownership(self.root / "mir_eval/independent"):
                    self.fail("duplicate writer entered")
        with self.assertRaisesRegex(RuntimeError, "changed"):
            run.publish({"example": "different"}, token)

    def test_crash_after_receipt_never_regenerates(self):
        docs = {"eval_d1": {self.target: self.first}, "eval_d2": {self.target: self.second}}
        prompts = {
            stage: run.fingerprint([run.SYSTEM, run.prompt(self.item, docs[stage][self.target])])
            for stage in docs
        }
        proposal = dict(prompts={self.item["task"]: prompts})
        meter.save(self.root / "release.json", {})
        token = run.publish(proposal, None)
        run.publish(proposal, token)

        def fake(bank, task, stage, folder, system, user, max_tokens):
            self.assertNotIn(self.case["reference"], user)
            self.assertNotIn("expected", user)
            request = dict(
                model=meter.MODEL,
                temperature=0,
                max_output_tokens=max_tokens,
                system=system,
                prompt=user,
            )
            response = dict(code="print(1)", finish_reason="STOP", usage={"input_tokens": 2})
            meter.save(folder / "request.json", request)
            meter.save(folder / "response.json", response)
            key = meter.digest(json.dumps([bank, task, stage]).encode())
            ticket = dict(
                bank=bank,
                api=task,
                stage=stage,
                folder=str(folder.relative_to(self.root)),
                request=meter.digest(json.dumps(request, sort_keys=True).encode()),
                release=run.sha(self.root / "release.json"),
                evaluation_release=token,
                state="reported",
                response=run.sha(folder / "response.json"),
                started=1,
                ended=2,
            )
            meter.save(self.root / "meter" / bank / (key + ".json"), ticket)

        def trial(stage):
            return run.attempt(self.item, self.case, stage, docs, proposal, token)

        checks = receipts(self.lib, self.case)
        with (
            patch.object(meter, "ask", side_effect=fake) as ask,
            patch.object(run, "execute", side_effect=[TimeoutError(), checks, checks]) as worker,
        ):
            with self.assertRaises(TimeoutError):
                trial("eval_d1")
            first = trial("eval_d1")
            self.assertEqual(first, trial("eval_d1"))
            self.assertTrue(trial("eval_d2")["passed"])
            self.assertEqual(ask.call_count, 2)
            self.assertEqual(worker.call_count, 3)
            self.assertNotEqual(ask.call_args_list[0].args[5], ask.call_args_list[1].args[5])
            path = self.root / self.lib / "independent/public_case/eval_d1/response.json"
            meter.save(path, {})
            with self.assertRaisesRegex(RuntimeError, "Unsettled"):
                trial("eval_d1")
            self.assertEqual(ask.call_count, 2)


if __name__ == "__main__":
    unittest.main()
