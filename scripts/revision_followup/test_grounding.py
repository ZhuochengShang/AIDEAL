"""Offline source binding tests. No development program or library is imported."""

import unittest
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

if __package__:
    from .grounding import reference
else:
    from grounding import reference


class SourceBinding(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        (self.base / "source").mkdir()

    def put(self, path, text):
        file = self.base / "source" / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)
        return file

    def get(self, target, path, line=1):
        section = f"## API Test: `{target}`\n_Source: source/{path}:{line}_\n"
        return reference(self.base, target, section)

    def test_exact_python_owner_and_hash(self):
        path = self.put(
            "src/pkg/mod.py",
            "class Owner:\n    @staticmethod\n    def run(x): return x\ndef unrelated(): pass\n",
        )
        hit = self.get("python:pkg.mod.Owner.run", "src/pkg.mod.py", 2)
        self.assertEqual(hit["source"], "src/pkg/mod.py")
        self.assertEqual(hit["sha256"], sha256(path.read_bytes()).hexdigest())
        self.assertEqual(hit["excerpt"], "    @staticmethod\n    def run(x): return x")
        for target in (
            "python:pkg.mod.Wrong.run",
            "python:other.mod.Owner.run",
            "python:pkg.mod.run",
        ):
            self.assertIsNone(self.get(target, "src/pkg/mod.py", 3))
        path.write_text("class Owner:\n    @staticmethod\n    def changed(x): return x")
        self.assertIsNone(self.get("python:pkg.mod.Owner.run", "src/pkg/mod.py", 2))

    def test_cython(self):
        self.put("pkg/x.pyx", "@cython.boundscheck(False)\ncpdef double dot(double x): return x*x")
        self.assertIn("cpdef double", self.get("python:pkg.x.dot", "pkg/x.pyx")["excerpt"])

    def test_jvm_nested_and_companion_owners(self):
        self.put(
            "Raster.scala",
            "package pkg\nobject Raster {\n  class Tile extends Base({ 3 }) {\n"
            "    def count(): Int = 5\n  }\n  def apply(): Int = 1\n}\n",
        )
        self.assertIsNotNone(self.get("scala:pkg.Raster.Tile.count", "Raster.scala", 4))
        self.assertIsNone(self.get("scala:pkg.Raster.count", "Raster.scala", 4))
        self.assertIsNone(self.get("scala:class:pkg.Raster.apply", "Raster.scala", 6))
        self.assertIsNotNone(self.get("scala:object:pkg.Raster.apply", "Raster.scala", 6))
        self.put(
            "Example.java",
            "package pkg;\npublic class Example {\n  // }\n"
            "  public class Inner {\n    @Override\n    public int count() { return 4; }\n  }\n}",
        )
        self.assertIsNotNone(self.get("java:pkg.Example.Inner.count", "Example.java", 5))
        self.assertIsNone(self.get("java:pkg.Example.count", "Example.java", 5))
        self.put(
            "Example.java",
            "package pkg;\npublic class Example {\n // formerly count\n"
            " public int count() { return 4; }\n}",
        )
        self.assertIsNone(self.get("java:pkg.Example.count", "Example.java", 3))

    def test_sql_reference_and_registration(self):
        self.put("x.qmd", "title: ST_X\n")
        self.assertIsNone(self.get("sql:ST_X", "x.qmd"))
        self.put("x.qmd", "title: ST_X\nkernels:\n  - returns: double\n    args: [geometry]\n")
        self.assertEqual(self.get("sql:ST_X", "x.qmd")["kind"], "SQL reference")
        self.assertIsNone(self.get("sql:ST_Y", "x.qmd"))
        self.put(
            "x.rs",
            "pub fn st_x_udf() -> SedonaScalarUDF {\n    SedonaScalarUDF::new(\n"
            '        "st_x",\n        functions,\n    )\n}\n',
        )
        self.assertIn("pub fn", self.get("sql:st_x", "x.rs", 3)["excerpt"])
        self.put("lookup.rs", '    .get("st_x")')
        self.assertIsNone(self.get("sql:st_x", "lookup.rs"))

    def test_ambiguous_or_unsafe_input(self):
        self.put("m.py", "def fn(): pass\n")
        target = "python:m.fn"
        section = f"## API Test: `{target}`\n_Source: source/m.py:1_\n"
        self.assertIsNone(reference(self.base, target, section + section))
        self.assertIsNone(reference(self.base, "python:m.other", section))
        outside = self.put("../outer.py", "def fn(): pass")
        (self.base / "source" / "outer.py").symlink_to(outside)
        for path in ["outer.py", "../outer.py", "missing.py", str(outside)]:
            self.assertIsNone(self.get("python:outer.fn", path))
        self.assertIsNone(self.get(target, "m.py", 99))
        self.put("m.py", 'def fn():\n    """Description\n    /home/external/example\n    """\n')
        self.assertNotIn("/home/", self.get(target, "m.py")["excerpt"])


if __name__ == "__main__":
    unittest.main()
