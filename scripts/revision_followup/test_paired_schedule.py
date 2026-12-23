"""Exercise bank releases, API ownership and resume with an offline provider."""

import fcntl
import json
import os
import sys
import tempfile
import unittest
from contextlib import ExitStack, contextmanager
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import continue_study as queue
import evaluate as ev
import revise

m = ev.meter


class PairedWorkers(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        # Do not present simulated progress as a real worker update.
        stack.enter_context(patch.object(ev, "print", create=True))
        self.root = Path(stack.enter_context(tempfile.TemporaryDirectory())).resolve()
        self.bank = "tslearn"
        self.dest = self.root / self.bank
        self.apis = ["python:lib.api" + str(i) for i in range(5)]
        sections = {a: f"## API Test: `{a}`\n### Valid Call Patterns\nExample\n" for a in self.apis}
        m.save(self.dest / "eligible.json", self.apis)
        m.save(self.dest / "inventory.json", self.apis)
        for filename in ["D1.md", "D2.md"]:
            (self.dest / filename).write_text("".join(sections.values()))
        for filename in ["meter.py", "evaluate.py"]:
            (self.root / filename).write_text("offline test")
        files = ["meter.py", "tslearn/D1.md", "tslearn/eligible.json", "tslearn/inventory.json"]
        m.save(
            self.root / "release.json",
            dict(
                model=m.MODEL,
                cap_usd=30,
                counts={self.bank: 5},
                files={f: ev.fingerprint(self.root / f) for f in files},
            ),
        )
        for a in self.apis:
            m.save(
                self.dest / "development" / ev.key(a) / "summary.json",
                dict(api=a, decision="passed", release=ev.fingerprint(self.root / "release.json")),
            )
        m.save(
            self.dest / "verified.json",
            dict(
                complete=True,
                bank=self.bank,
                changes=[],
                document=ev.fingerprint(self.dest / "D2.md"),
            ),
        )
        for module, key in [(m, "HERE"), (ev, "ROOT"), (ev.n, "ROOT"), (revise, "ROOT")]:
            stack.enter_context(patch.object(module, key, self.root))
        self.env = (None, None, None, None, sections, sections, None)
        stack.enter_context(patch.object(ev.n, "setup", return_value=(self.env, self.apis)))
        stack.enter_context(patch.object(ev, "document_config", return_value=self.env))
        stack.enter_context(patch.object(ev.n, "native_attempt", self.offline_executor))
        self.send = stack.enter_context(
            patch.object(
                m,
                "invoke",
                return_value=dict(
                    code="snippet",
                    usage=dict(input_tokens=30, output_tokens=4),
                    finish_reason="STOP",
                ),
            )
        )
        stack.enter_context(patch.object(m, "worker_lease", self.offline_lease))
        ev.freeze(self.bank)
        self.assertFalse((self.root / "evaluation-release.json").exists())

    @contextmanager
    def offline_lease(self):
        (self.root / f"meter/slots/{os.getpid()}").mkdir(parents=True, exist_ok=True)
        with patch.object(m, "_lease", (os.getpid(), None, None, None)):
            yield

    def offline_executor(self, env, bank, api, dest, invoke):
        invoke("test system", "Documentation:\n" + env[5][api] + "task")
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "stdout.txt").write_text(f"__CHECK__ {api} 42\n")
        m.save(dest / "execution.json", dict(exit_code=0))
        return dict(
            path=str(dest.relative_to(self.root)),
            passed=True,
            rc=0,
            category="pass",
            status="pass",
            witness="42",
        )

    def test_partitioned_resume_and_single_worker_are_identical(self):
        with (
            patch.object(ev, "check", side_effect=InterruptedError),
            self.assertRaises(InterruptedError),
        ):
            ev.run(self.bank, 0)
        self.assertEqual(self.send.call_count, 1)
        for part in [2, 0, 1]:
            self.assertFalse((self.dest / "evaluated.json").exists())
            ev.run(self.bank, part)
        self.assertEqual(m.read(self.dest / "evaluated.json")["targets"], 5)
        self.assertEqual(self.send.call_count, 10)
        ev.run(self.bank)
        self.assertEqual(self.send.call_count, 10)
        self.assertEqual(m.read(self.root / "meter/total.json")["settled"], 10)

    def test_other_bank_can_change_but_template_drift_stops_resume(self):
        m.save(self.root / "mir_eval/verified.json", {"complete": False})
        ev.run(self.bank, 2)
        pair = self.dest / "native" / ev.key(self.apis[2])
        m.save(pair / "template.json", dict(user="stale", system="stale"))
        with self.assertRaisesRegex(RuntimeError, "Saved prompt"):
            ev.run(self.bank, 2)
        self.assertEqual(self.send.call_count, 2)

    def test_no_overlapping_owners(self):
        with (self.dest / "evaluation.lock").open("a") as gate:
            fcntl.flock(gate, fcntl.LOCK_SH)
            with self.assertRaises(BlockingIOError):
                ev.run(self.bank)
            with (self.dest / "evaluation-0.lock").open("a") as owner:
                fcntl.flock(owner, fcntl.LOCK_EX)
                with self.assertRaises(BlockingIOError):
                    ev.run(self.bank, 0)
                ev.run(self.bank, 2)
        self.assertEqual(self.send.call_count, 2)

    def test_incomplete_pair_and_cross_attempt_rejected(self):
        ev.run(self.bank, 2)
        f = self.dest / "native" / ev.key(self.apis[2])
        target = f / "eval_d2/verdict.json"
        row = m.read(target)
        row["result"]["path"] = m.read(f / "eval_d1/verdict.json")["result"]["path"]
        m.save(target, row)
        with self.assertRaises(RuntimeError):
            ev.run(self.bank, 2)
        self.assertFalse((self.dest / "evaluated.json").exists())
        self.assertEqual(self.send.call_count, 2)

    def test_release_and_stop_checks(self):
        (self.root / "STOP").touch()
        with self.assertRaisesRegex(RuntimeError, "stopped"):
            ev.run(self.bank, 0)
        (self.root / "STOP").unlink()
        (self.dest / "D2.md").write_text("different")
        with self.assertRaisesRegex(RuntimeError, "Released file changed"):
            ev.run(self.bank, 0)
        self.send.assert_not_called()

    def test_no_edited_entry_without_three_checked_examples_and_variation(self):
        api = self.apis[0]
        base = self.dest / "development" / ev.key(api)

        def example(folder, code, value=None):
            path = folder / "trial-1"
            passed = value is not None
            m.save(path / "execution.json", dict(exit_code=0 if passed else 1))
            (path / "stdout.txt").write_text(f"__CHECK__ {api} {value}\n")
            result = dict(
                path=str(path.relative_to(self.root)),
                passed=passed,
                rc=0 if passed else 1,
                status="pass" if passed else "fail",
                category="pass" if passed else "assert",
                witness=value,
            )
            m.save(
                folder / "verdict.json",
                dict(
                    result=result,
                    code=m.digest(code.encode()),
                    files={x.name: ev.fingerprint(x) for x in path.iterdir()},
                ),
            )

        for i in range(3):
            folder = base / f"R{i}"
            m.save(folder / "response.json", dict(code="failed", finish_reason="STOP"))
            example(folder, "failed")
        codes = [f'x=api0({i})\nassert x=={i}\nprint("__CHECK__ {api} ",x)' for i in range(3)]
        prop = dict(diagnosis="index", guidance="Use integer inputs.", examples=codes)
        author = base / "author"
        m.save(author / "response.json", dict(code=json.dumps(prop), finish_reason="STOP"))
        for i, code in enumerate(codes, 1):
            example(author / f"example-{i}", code, "1")
        entries = dict(self.env[4])
        entries[api] = revise.revised_entry(self.bank, api, entries[api], prop)
        (self.dest / "D2.md").write_text("".join(entries.values()))
        m.save(
            self.dest / "verified.json",
            dict(
                complete=True,
                bank=self.bank,
                changes=[api],
                document=ev.fingerprint(self.dest / "D2.md"),
            ),
        )
        m.save(
            base / "summary.json",
            dict(
                api=api,
                release=ev.fingerprint(self.root / "release.json"),
                history=["assert"] * 3,
                decision="accepted",
                edit=entries[api],
            ),
        )
        with self.assertRaisesRegex(RuntimeError, "No variation"):
            ev.validate_bank(self.bank)
        example(author / "example-3", codes[2], "2")
        self.assertEqual(len(ev.validate_bank(self.bank)), len(self.apis))
        (author / "example-1/trial-1/stdout.txt").write_text("changed")
        with self.assertRaises(RuntimeError):
            ev.validate_bank(self.bank)


class Scheduling(unittest.TestCase):
    def setUp(self):
        quiet = patch.object(queue, "print", create=True)
        quiet.start()
        self.addCleanup(quiet.stop)

    def test_coordinator_script_is_an_exact_filename(self):
        with patch.object(queue.Path, "read_text", return_value="123"):
            for command, expected in [
                (b"python\0-B\0revise.py\0develop\0--bank\0tslearn\0", True),
                (b"python\0/opt/study/revise.py\0develop\0--bank\0tslearn\0", True),
                (b"python\0/opt/study/other_revise.py\0--bank\0tslearn\0", False),
                (b"python\0revise.py\0--bank\0mir_eval\0", False),
            ]:
                with (
                    self.subTest(command=command),
                    patch.object(queue.Path, "read_bytes", return_value=command),
                ):
                    self.assertEqual(queue.alive("tslearn"), expected)

    def test_ready_bank_runs_first_without_opening_independent_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            here = Path(tmp)
            banks = ("mdanalysis", "tslearn")
            m.save(here / "tslearn/verified.json", {"complete": True})
            barrier = Barrier(3, timeout=3)
            events = []

            def command(script, *args, label):
                if args[0] == "freeze":
                    events.append(label)
                elif script == "independent.py":
                    events.append("independent")
                else:
                    bank = args[args.index("--bank") + 1]
                    events.append(label)
                    if bank == "tslearn":
                        barrier.wait()
                        if args[-1] == "0":
                            m.save(here / "mdanalysis/verified.json", {"complete": True})
                        barrier.wait()
                    if args[-1] == "1":
                        m.save(here / bank / "evaluated.json", {"complete": True})
                return 0

            with (
                patch.object(queue, "BANKS", banks),
                patch.object(queue, "HERE", here),
                patch.object(queue, "command", command),
                patch.object(queue, "alive", return_value=True),
                patch.object(queue, "audit_independent", return_value="verified"),
            ):
                queue.schedule({})
            self.assertIn("tslearn/paired-native-0", events[:4])
            self.assertLess(
                events.index("mdanalysis/native-validation"), events.index("independent")
            )
            self.assertEqual(events.count("independent"), 2)
            self.assertEqual(len([v for v in events if "paired-native" in v]), 6)
            self.assertEqual(m.read(here / "queue.json")["stage"], "complete")

    def test_holdout_gate_and_queue_drift(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(queue, "HERE", Path(d)),
            patch.object(queue, "command") as start,
        ):
            p = Path(d) / "evaluate.py"
            p.write_text("changed")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                queue.schedule({"evaluate.py": "old"})
            start.assert_not_called()

    def test_blocked_holdout_allows_native_pairs(self):
        with (
            tempfile.TemporaryDirectory() as d,
            patch.object(queue, "HERE", Path(d)),
            patch.object(queue, "BANKS", ("tslearn",)),
            patch.object(queue, "command", return_value=0) as cmd,
            patch.object(queue, "audit_independent", side_effect=RuntimeError("review")),
        ):
            m.save(Path(d) / "tslearn/verified.json", {"complete": True})
            queue.schedule({})
            self.assertTrue(all(call.args[0] == "evaluate.py" for call in cmd.call_args_list))
            self.assertEqual(sum(call.args[1] == "run" for call in cmd.call_args_list), 3)
            self.assertEqual(m.read(Path(d) / "queue.json")["stage"], "review")
