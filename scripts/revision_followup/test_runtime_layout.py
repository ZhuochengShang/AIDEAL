"""Study-owner runtime paths must be explicit and stable before execution."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import runtime_layout as paths


class RuntimeLayoutTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.file = self.base / "runtime.local.json"
        context = patch.object(paths, "LAYOUT", self.file)
        context.start()
        self.addCleanup(context.stop)

    def test_refuse_missing_or_linked_manifest(self):
        with self.assertRaisesRegex(RuntimeError, "private runtime manifest"):
            paths.directory("baseline")
        target = self.base / "manifest.json"
        target.write_text(json.dumps({"baseline": str(self.base)}))
        self.file.symlink_to(target)
        with self.assertRaisesRegex(RuntimeError, "private runtime manifest"):
            paths.directory("baseline")

    def test_refuse_guessed_directories(self):
        linked = self.base / "alias"
        linked.symlink_to(self.base)
        for entry in [None, "relative", str(self.base / "missing"), str(linked), str(self.file)]:
            self.file.write_text(json.dumps({"baseline": entry}))
            with self.subTest(entry=entry), self.assertRaises(ValueError):
                paths.directory("baseline")
        self.file.write_text(json.dumps({"baseline": str(self.base)}))
        self.assertEqual(paths.directory("baseline"), self.base)

    def test_worker_fingerprint_includes_overlay_order_and_package_records(self):
        layout = {}
        for layer in ("launcher", *paths.SCIENTIFIC_LAYERS):
            root = self.base / layer
            layout[layer] = str(root)
            (root / "bin").mkdir(parents=True)
            (root / "bin/python").write_bytes(b"program")
            (root / "pyvenv.cfg").write_text("test")
            version = "3.10" if layer == "launcher" else "3.12"
            site = root / f"lib/python{version}/site-packages"
            (site / "tool.dist-info").mkdir(parents=True)
        self.file.write_text(json.dumps(layout))
        baseline = paths.worker_digest("tslearn")
        self.assertEqual(baseline, paths.worker_digest("mdanalysis"))
        self.assertEqual(baseline, paths.worker_digest("mir_eval"))
        (site / "tool.dist-info/RECORD").write_text("new wheel")
        changed = paths.worker_digest("tslearn")
        self.assertNotEqual(baseline, changed)
        (site / "extra.pth").write_text("new path")
        self.assertNotEqual(changed, paths.worker_digest("tslearn"))
