"""Unit tests for immutable input reuse. All inputs are generated in a private directory."""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

if __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import meter
import status
import worker_cache as wc


class InputReuse(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.cfg = SimpleNamespace(
            root=self.root,
            language="python",
            surface_filter="all",
            exclude_names=[],
            raw={"codebase": {}},
        )
        self.doc = self.file("README.md", "original")
        self.cfg.llm_readme = self.root / "README.md"
        code = self.cfg.raw["codebase"]
        self.source = self.file("source/lib.py", "def test(): pass")
        self.runtime = self.file("available.json", "true")
        facts = {
            "optional": dict(evidence_path="available.json", evidence_sha256=self.runtime["sha256"])
        }
        source = dict(path="lib.py", sha256=self.source["sha256"])
        manifest = dict(
            kind="qualified_source_api_inventory",
            source_root="source",
            source_commit="commit",
            source_tree="tree",
        )
        for key, value in (
            ("canonical_selection", {}),
            ("source_inventory", dict(source_files=[source], binding_environment={"facts": facts})),
            ("selection_exclusions", {}),
            ("api_inventory", manifest),
        ):
            target = code if key == "api_inventory" else manifest
            target[key] = key + ".json"
            target[key + "_sha256"] = self.file(target[key], json.dumps(value))["sha256"]
        git = patch.object(
            wc.subprocess,
            "run",
            side_effect=lambda argv, **kwargs: SimpleNamespace(
                stdout="commit\ntree\n" if "rev-parse" in argv else ""
            ),
        )
        self.git = git.start()
        self.addCleanup(git.stop)
        self.cache = wc.WorkerCache(self.cfg)

    def file(self, name, value):
        p = self.root / name
        p.parent.mkdir(exist_ok=True)
        p.write_text(value)
        return dict(path=str(p), sha256=meter.digest(p.read_bytes()))

    def test_recheck_every_input_even_at_same_size_and_timestamp(self):
        self.cache.verify(self.cfg, self.doc)
        for name in (
            "source/lib.py",
            "available.json",
            "api_inventory.json",
            "selection_exclusions.json",
            "source_inventory.json",
            "canonical_selection.json",
            "README.md",
        ):
            with self.subTest(name=name):
                path = self.root / name
                original = path.read_bytes()
                stat = path.stat()
                path.write_bytes(b"x" * len(original))
                os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns))
                with self.assertRaisesRegex(RuntimeError, "changed|Changed"):
                    self.cache.verify(self.cfg, self.doc)
                path.write_bytes(original)
        self.cfg.exclude_names.append("api")
        with self.assertRaisesRegex(RuntimeError, "configuration"):
            self.cache.verify(self.cfg, self.doc)

    def test_clean_checkout_required(self):
        self.git.side_effect = lambda argv, **kw: SimpleNamespace(
            stdout="commit\ntree\n" if "rev-parse" in argv else " M lib.py"
        )
        with self.assertRaisesRegex(RuntimeError, "checkout"):
            self.cache.verify(self.cfg, self.doc)

    def test_no_cross_trial_mutation(self):
        fn = Mock(return_value=[{"args": ["x"]}])
        fetch = self.cache._lookup(fn, "public_api_details")
        fetch(self.cfg)[0]["args"].clear()
        self.assertEqual(fetch(self.cfg), [{"args": ["x"]}])
        self.assertEqual(fn.call_count, 1)
        fetch(self.cfg, override_filter="all")
        self.assertEqual(fn.call_count, 2)

    def test_cleanup_after_prompt_exit_and_after_input_change(self):
        original = Mock(return_value=[SimpleNamespace(body="text")])
        funcs = SimpleNamespace(
            public_api_details=Mock(return_value=[]),
            public_api_surface=Mock(),
            parse_readme=original,
            _canonical_prompt_targets=Mock(),
        )
        module = SimpleNamespace(
            doc_check_execution=funcs,
            doc_check_sources=funcs,
            readme_agent=funcs,
            readme_format=SimpleNamespace(parse_readme=original),
        )
        with patch.dict(sys.modules, {"aideal": module}):
            with self.assertRaisesRegex(ValueError, "preview"):
                with self.cache.use(self.cfg, self.doc):
                    funcs.parse_readme(self.cfg.llm_readme)[0].body = "accidental edit"
                    raise ValueError("preview")
            self.assertIs(funcs.parse_readme, original)
            with self.assertRaisesRegex(RuntimeError, "README changed"):
                with self.cache.use(self.cfg, self.doc):
                    self.assertEqual(funcs.parse_readme(self.cfg.llm_readme)[0].body, "text")
                    self.cfg.llm_readme.write_text("new")
            self.assertIs(funcs.parse_readme, original)
            self.assertEqual(original.call_count, 1)
            self.assertFalse(self.cache.documents)

    def test_status_distinguishes_frozen_and_evaluated(self):
        with patch.object(status, "ROOT", self.root):
            meter.save(self.root / "release.json", {"counts": {"tslearn": 1}, "cap_usd": 30})
            meter.save(self.root / "tslearn/verified.json", {"complete": True})
            result = status.progress()
            self.assertIsNone(result["requests"])
            self.assertEqual(result["banks"]["tslearn"]["state"], "frozen")
            self.assertEqual(result["banks"]["tslearn"]["native_state"], "waiting")
            meter.save(self.root / "tslearn/native/target/pair.json", {})
            self.assertEqual(status.progress()["banks"]["tslearn"]["native_state"], "partial")
            meter.save(self.root / "tslearn/evaluated.json", {"complete": True, "targets": 1})
            self.assertEqual(status.progress()["banks"]["tslearn"]["native_state"], "complete")

            meter.save(self.root / "tslearn/evaluated.json", {"complete": False, "targets": 1})
            self.assertEqual(status.progress()["banks"]["tslearn"]["native_state"], "review")

    def test_status_exposes_task_alerts_and_counts_only_released_pairs(self):
        with patch.object(status, "ROOT", self.root):
            meter.save(self.root / "release.json", {"counts": {"tslearn": 1}, "cap_usd": 30})
            meter.save(self.root / "queue.json", {"stage": "native-R0"})
            meter.save(self.root / "independent-status.json", {"needs_review": ["tslearn"]})
            meter.save(self.root / "independent-release.json", {"problems": {"tslearn": ["one", "two"]}})
            base = self.root / "tslearn/independent"
            for task in ("one", "old"):
                for arm in ("eval_d1", "eval_d2"):
                    meter.save(base / task / arm / "result.json", {})
            meter.save(base / "two/eval_d2/result.json", {})
            result = status.progress()
            self.assertEqual(result["independent_needs_review"], ["tslearn"])
            self.assertEqual(result["banks"]["tslearn"]["independent_pairs"], 1)
            self.assertEqual(result["banks"]["tslearn"]["independent_planned"], 2)
            meter.save(self.root / "queue.json", {"independent_needs_review": []})
            self.assertEqual(status.progress()["independent_needs_review"], [])
