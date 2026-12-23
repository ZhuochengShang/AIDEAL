"""Offline native positive and negative checks. No generated programs or model calls."""

import os
import sys
import time

from native import ROOT, native_attempt, require, save, setup

PROBES = {
    "mir_eval": (
        "python:mir_eval.util.hz_to_midi",
        "import mir_eval.util\nimport numpy as np\nvalue = mir_eval.util.hz_to_midi(np.array([440.0]))[0]",
        69,
    ),
    "mdanalysis": (
        "python:MDAnalysis.lib.util.convert_aa_code",
        'from MDAnalysis.lib.util import convert_aa_code\nvalue = ord(convert_aa_code("TRP"))',
        87,
    ),
    "tslearn": (
        "python:tslearn.utils.utils.ts_size",
        "import tslearn.utils.utils as api_utils\nimport numpy as np\nvalue = api_utils.ts_size(np.array([[2.],[1.],[3.]]))",
        3,
    ),
    "sedonadb": (
        "sql:ST_Z",
        """value = sd.sql("SELECT ST_Z(ST_GeomFromText('POINT Z (3 4 77)')) AS result").to_arrow_table().column("result")[0].as_py()""",
        77,
    ),
    "rdpro_scala": (
        "scala:edu.ucr.cs.bdlab.beast.geolite.RasterSchemaHelper.detectType",
        "val value = edu.ucr.cs.bdlab.beast.geolite.RasterSchemaHelper.detectType(1).typeName.length",
        7,
    ),
    "thumbnailator": (
        "java:net.coobird.thumbnailator.geometry.AbsoluteSize.calculate",
        "double value = new net.coobird.thumbnailator.geometry.AbsoluteSize(5, 7).calculate(32,16).getWidth();",
        5,
    ),
}


def example(bank, expected):
    target, body, _ = PROBES[bank]
    marker = "__CHECK__ " + target + " result="
    if bank == "rdpro_scala":
        return body + f'\nassert(value == {expected})\nprintln("{marker}" + value)'
    if bank == "thumbnailator":
        return body + f'\nassert value == {expected};\nSystem.out.println("{marker}" + value);'
    return body + f'\nassert value == {expected}, value\nprint("{marker}" + str(value))'


def check(bank):
    env, ids, *_ = setup(bank)
    api, _, answer = PROBES[bank]
    require(api in ids, "Probe outside eligible set")
    dest = ROOT / bank / "controls" / str(time.time_ns())
    results = {}
    for name, wanted in [("correct", answer), ("wrong", answer + 10)]:
        test = example(bank, wanted)
        result = native_attempt(env, bank, api, dest / name, lambda s, u: test)
        print(bank, name, result, flush=True)
        require(result["passed"] == (name == "correct"), "Wrong control verdict")
        if name == "wrong":
            err = (ROOT / result["path"] / "stderr.txt").read_text(errors="replace")
            require(
                "AssertionError" in err and result["rc"] not in (None, 0, 124),
                "Negative control did not reach its assertion",
            )
        results[name] = result
    save(ROOT / bank / "controls.json", dict(target=api, results=results, passed=True))


if __name__ == "__main__":
    os.umask(0o077)
    check(sys.argv[1])
