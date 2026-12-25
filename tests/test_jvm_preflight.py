"""No model or library download is needed to check native JVM setup."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vendor/aideal_engine/src"))
from aideal import doc_check_execution as engine


class JVMPreflight(unittest.TestCase):
    def prepare(self, language, command, imports=""):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            name = "ApiTest." + language
            header = ("public class ApiTest { public static void main(String[] args) {"
                      if language == "java" else "object ApiTest { def main(args:Array[String]):Unit = {")
            (root / name).write_text(imports + header +
                "\n// AIDEAL_DATA_BINDINGS\n// TODO API_TEST_START\n// TODO API_TEST_END\n} }\n")
            ex = dict(command=command, scaffold=name, test_filename=name)
            cfg = SimpleNamespace(language=language, root=root, comprehension={"execute": ex})
            targets = [SimpleNamespace(name="ready")]
            with patch.object(engine, "public_api_surface", return_value={"ready"}):
                result = engine.prepare_environment(cfg, targets, None, 0, "original")
            self.assertFalse(list(root.glob(".aideal_exec/preflight-*")))
            return result

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK required")
    def test_java_controls_and_missing_import(self):
        command = 'javac "{test_file}" && java -cp "{work}" ApiTest'
        ok = self.prepare("java", command)
        self.assertEqual(ok.get("jvm_probe"), "compiled_and_assertion_checked", ok)
        blocked = self.prepare("java", command, "import missing.dependency.Class;\n")
        self.assertEqual(blocked["status"], "blocked_setup")
        self.assertEqual(blocked["run"]["attempted_api_count"], 0)
        self.assertIsNone(blocked["score"])

    @unittest.skipUnless(shutil.which("javac") and shutil.which("java"), "JDK required")
    def test_swallowed_assertion_blocks_setup(self):
        command = 'javac "{test_file}" && java -cp "{work}" ApiTest || true'
        blocked = self.prepare("java", command)
        self.assertEqual(blocked["status"], "blocked_setup")
        self.assertIn("assert false", blocked["details"]["error"])

    @unittest.skipUnless(shutil.which("scalac") and shutil.which("scala"), "Scala required")
    def test_scala_controls(self):
        command = 'scalac -d "{work}" "{scala_file}" && scala -cp "{work}" ApiTest'
        ok = self.prepare("scala", command)
        self.assertEqual(ok.get("jvm_probe"), "compiled_and_assertion_checked", ok)

    def test_launcher_success_is_insufficient(self):
        for language in ("java", "scala"):
            blocked = self.prepare(language, 'true "{test_file}"')
            self.assertEqual(blocked["status"], "blocked_setup")
