"""Exercise real process isolation with a tiny in-memory engine and no model."""

import fcntl
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import revise as r

BANK = "tslearn"
APIS = [f"python:lib.op{i}" for i in range(8)]


def offline(base):
    """This hook runs during spawn too. A single slot exposes nested lease waits."""
    r.ROOT = r.meter.HERE = base
    root = base / BANK

    def setup(bank):
        raw = (root / "D1.md").read_bytes()
        return None, APIS, raw, *r.n.sections(raw.decode())

    @contextmanager
    def lease():
        with (base / "one-slot").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with (base / f"active-{os.getpid()}").open("x"):
                yield

    def example(env, bank, item, entry):
        api = item["api"]
        # A second coordinator cannot obtain this lock while any process works.
        with (root / "worker.lock").open("a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise AssertionError("unlocked development")
        assert (base / f"active-{os.getpid()}").exists()
        if (base / "fail").exists() and api == APIS[1]:
            raise RuntimeError("simulated child failure")
        with (base / item["key"]).open("x") as marker:
            marker.write(str(os.getpid()))
        if APIS.index(api) % 2:
            return ["compile"] * 3, "accepted", entry.replace("initial", "revised")
        return ["pass"], "passed", None

    r.n.setup = setup
    r.meter.worker_lease = lease
    r.develop = example


class DevelopmentWorkers(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / BANK
        self.root.mkdir()
        self.driver = self.base / "driver.py"
        self.driver.write_text(
            f"import sys\nsys.path.insert(0,{str(Path(__file__).resolve().parent)!r})\n"
            "from test_development_workers import Path, offline, r\n"
            "offline(Path(__file__).parent)\n"
            'if __name__=="__main__": r.main()\n'
        )
        entries = {api: f"## API Test: `{api}`\ninitial\n" for api in APIS}
        (self.root / "D1.md").write_text("Header\n" + "".join(entries.values()))
        r.save(
            self.root / "inventory.json",
            [
                dict(api=api, key=r.key(api), entry=r.digest(e.encode()))
                for api, e in entries.items()
            ],
        )
        r.save(
            self.base / "release.json",
            dict(
                model=r.meter.MODEL,
                cap_usd=30,
                files={
                    BANK + "/" + f: r.fingerprint(self.root / f)
                    for f in ("inventory.json", "D1.md")
                },
            ),
        )

    def launch(self, *args, success=True):
        cmd = [sys.executable, "-B", str(self.driver), "develop", "--bank", BANK, *args]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result

    def test_limit_then_resume_in_different_partitions(self):
        self.launch("--workers", "3", "--limit", "4")
        self.assertEqual(len({(self.base / r.key(api)).read_text() for api in APIS[:4]}), 3)
        self.assertTrue(all(not (self.base / r.key(api)).exists() for api in APIS[4:]))
        self.assertFalse((self.root / "D2.md").exists())
        self.launch("--workers", "2")
        verified = r.read(self.root / "verified.json")
        self.assertEqual(verified["changes"], APIS[1::2])
        doc = self.root / "D2.md"
        self.assertEqual(list(r.n.sections(doc.read_text())[1]), APIS)
        self.assertEqual(doc.read_text().count("revised"), 4)
        self.launch()
        self.assertEqual(verified["document"], r.fingerprint(doc))

    def test_failure_does_not_publish_or_repeat_cases(self):
        (self.base / "fail").touch()
        self.launch("--workers", "2", success=False)
        self.assertFalse((self.root / "verified.json").exists())
        self.assertFalse((self.root / "D2.md").exists())
        (self.base / "fail").unlink()
        self.launch()
        self.assertEqual(r.read(self.root / "verified.json")["changes"], APIS[1::2])

    def test_lock_and_release_are_checked(self):
        with (self.root / "worker.lock").open("a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            self.launch("--workers", "2", success=False)
            self.assertFalse((self.root / "development").exists())
        self.launch("--limit", "1")
        summary = self.root / "development" / r.key(APIS[0]) / "summary.json"
        r.save(summary, dict(r.read(summary), release="other"))
        self.launch("--workers", "2", success=False)
        self.assertFalse((self.base / r.key(APIS[1])).exists())
        self.assertFalse((self.root / "verified.json").exists())

    def test_template_integrity(self):
        def preview(env, bank, api, folder, invoke):
            invoke("system", "Documentation:\nfirst entry\nquestion")

        env = (None, None, None, None, {a: "first entry" for a in APIS})
        with patch.object(r.n, "native_attempt", side_effect=preview) as attempt:
            prompt = r.render(env, BANK, APIS[0], self.root)
            self.assertEqual(set(prompt), {"system", "user"})
            self.assertEqual(r.render(env, BANK, APIS[0], self.root), prompt)
            with self.assertRaisesRegex(RuntimeError, "prompt"):
                r.render(env, BANK, APIS[1], self.root)
            path = self.root / "template.json"
            r.save(path, dict(r.read(path), system="changed"))
            with self.assertRaisesRegex(RuntimeError, "prompt"):
                r.render(env, BANK, APIS[0], self.root)
            self.assertEqual(attempt.call_count, 1)

    def test_reuse_only_exact_attempt_files(self):
        folder = self.root / "development" / "case" / "R0"
        loc = folder / "trial-1"
        loc.mkdir(parents=True)
        result = {"path": str(loc.relative_to(self.base))}
        r.save(loc / "execution.json", {"exit_code": 0})
        with (
            patch.object(r, "ROOT", self.base),
            patch.object(r.n, "native_attempt", return_value=result) as run,
        ):
            for _ in range(2):
                self.assertEqual(r.check(None, BANK, APIS[0], "code", folder), result)
            self.assertEqual(run.call_count, 1)
        path = folder / "verdict.json"
        data = r.read(path)
        with self.assertRaisesRegex(RuntimeError, "changed"):
            r.checked_result(folder, "other", self.base)
        r.save(path, dict(data, result=dict(path=BANK)))
        with self.assertRaisesRegex(RuntimeError, "directory"):
            r.checked_result(folder, "code", self.base)
        r.save(path, dict(data, files={**data["files"], "../../other": "fake hash"}))
        with self.assertRaisesRegex(RuntimeError, "changed"):
            r.checked_result(folder, "code", self.base)
        r.save(path, data)
        (loc / "stdout.txt").symlink_to(self.root / "D1.md")
        with self.assertRaisesRegex(RuntimeError, "link"):
            r.checked_result(folder, "code", self.base)
