"""Offline native positive and negative checks. No generated programs or model calls."""

import fcntl
import json
import os
import sys
import time
from pathlib import Path

from meter import digest, read
from runtime_layout import worker_digest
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
        # Run the same file operations that Spark needs in the isolated worker.
        body = """val scratch = java.nio.file.Files.createTempFile("worker-", ".tmp")
def runTool(args: String*): Unit = {
  val proc = new ProcessBuilder(args: _*).inheritIO().start()
  require(proc.waitFor() == 0, args.head + " failed in the worker")
}
runTool("/usr/bin/chmod", "600", scratch.toString)
runTool("/usr/bin/rm", scratch.toString)
require(java.nio.file.Files.notExists(scratch))
""" + body
        return body + f'\nassert(value == {expected})\nprintln("{marker}" + value)'
    if bank == "thumbnailator":
        return body + f'\nassert value == {expected};\nSystem.out.println("{marker}" + value);'
    return body + f'\nassert value == {expected}, value\nprint("{marker}" + str(value))'


# Load these in the actual worker, including the modules needed for optional
# APIs. The study uses Keras on Torch. TensorFlow is not a prerequisite.
IMPORTS = {
    "mdanalysis": ("MDAnalysis", "parmed", "openmm", "imdclient", "Bio.Align.Applications", "chemfiles"),
    "tslearn": ("tslearn", "keras", "torch"),
    "mir_eval": ("mir_eval", "numpy", "scipy"),
}


def profile_probe(ids):
    """Exercise selected legacy profile methods on two frames without a live X3DNA process."""
    prefix = "python:MDAnalysis.analysis.legacy.x3dna.BaseX3DNA."
    selected = [name for name in ("sorted_profiles_iter", "mean", "mean_std", "std", "save", "plot")
                if prefix + name in ids]
    if not selected:
        return ""
    # Run inside the worker. Importing the class succeeds even when a selected
    # operation uses Python 2 modules or indexes a Python 3 dictionary view.
    return f"""
from collections import OrderedDict
from MDAnalysis.analysis.legacy.x3dna import BaseX3DNA
import numpy as _np
import os as _os
from tempfile import TemporaryDirectory

def _frame(value):
    fields = 'Shear Stretch Stagger Buckle Propeller Opening Shift Slide Rise Tilt Roll Twist'.split()
    return _np.rec.fromarrays([_np.array([value, value + 1.0]) for _ in fields], names=fields)

_failed = []
_cwd = _os.getcwd()
with TemporaryDirectory(dir='output') as _scratch:
    try:
        _os.chdir(_scratch)
        for _method in {selected!r}:
            _profile = BaseX3DNA()
            _profile.profiles = OrderedDict([(2, _frame(3.0)), (1, _frame(1.0))])
            try:
                if _method == 'sorted_profiles_iter':
                    _items = list(_profile.sorted_profiles_iter())
                    assert [item[0] for item in _items] == [1, 2]
                    assert _items[0][1].Shear.tolist() == [1., 2.]
                elif _method == 'save':
                    _profile.save('profiles.pickle')
                else:
                    getattr(_profile, _method)()
            except Exception as _error:
                _failed.append((_method, type(_error).__name__, str(_error)))
    finally:
        _os.chdir(_cwd)
if _failed:
    raise RuntimeError("Profile controls blocked: " + str(_failed))
"""


# The archived worker mounts only PSF, DCD, PDB, GRO and XTC. A file in
# the upstream tests is not a declared input. A wider study must first
# validate and freeze the extra formats, then update this worker contract.
MISSING_FORMATS = {
    "python:MDAnalysis." + suffix: kind
    for kind, suffixes in (
        ("EDR", ("auxiliary.EDR.EDRReader", "auxiliary.EDR.EDRReader.get_data",
                 "auxiliary.EDR.EDRReader.read_all_times")),
        ("TPR", ("topology.TPRParser.TPRParser", "topology.TPRParser.TPRParser.parse")),
        ("Amber topology", ("topology.TOPParser.TOPParser.parse",)),
    )
    for suffix in suffixes
}


def require_offline_support(bank, ids):
    """Hold work that this worker cannot exercise with its frozen fixtures."""
    # Do not contact the remote archive or probe a live analysis service.
    # A cache directory alone is insufficient evidence of usable input data.
    if bank == "tslearn":
        owner = "python:tslearn.datasets.ucr_uea.UCR_UEA_datasets."
        unsupported = {owner + method for method in (
            "baseline_accuracy", "cache_all", "list_datasets", "list_multivariate_datasets",
            "list_univariate_datasets", "load_dataset",
        )}
        reason = "No validated offline UCR/UEA archive in this worker"
    elif bank == "mdanalysis":
        missing = sorted(set(ids) & MISSING_FORMATS.keys())
        require(not missing, "Missing worker input format: " + ", ".join(
            f"{api} ({MISSING_FORMATS[api]})" for api in missing))
        owner = "python:MDAnalysis.analysis.legacy.x3dna."
        unsupported = {owner + "X3DNAtraj", owner + "mean_std_from_x3dnaPickle"}
        reason = "No verified X3DNA tool and trajectory or compatible legacy profile reader"
    else:
        return
    blocked = sorted(set(ids) & unsupported)
    require(not blocked, reason + ". Review before freezing: " + ", ".join(blocked))


def python_probe(bank, ids):
    """Resolve each qualified symbol without invoking constructors or descriptors."""
    names = [name.removeprefix("python:") for name in ids]
    require(ids and all(name.startswith("python:") for name in ids), "Wrong Python inventory")
    return f"""
import importlib as _importlib
import inspect as _inspect

def _resolve(_name):
    parts = _name.split(".")
    for i in range(len(parts) - 1, 0, -1):
        module = ".".join(parts[:i])
        try:
            obj = _importlib.import_module(module)
        except ModuleNotFoundError as exc:
            if exc.name != module and not module.startswith(str(exc.name) + "."):
                raise
            continue
        for part in parts[i:]:
            obj = _inspect.getattr_static(obj, part)
        return
    raise ImportError(_name)

for _module in {IMPORTS[bank]!r}:
    _importlib.import_module(_module)
_problems = []
for _name in {names!r}:
    try:
        _resolve(_name)
    except Exception as _exc:
        _problems.append((_name, type(_exc).__name__, str(_exc)))
if _problems:
    print("AIDEAL_UNRESOLVED", _problems)
    raise RuntimeError("Unavailable selected APIs: " + str(len(_problems)))
""" + (profile_probe(ids) if bank == "mdanalysis" else "")


def sql_probe(ids):
    """Test the selected names against this worker's live scalar and aggregate registry."""
    names = [name.removeprefix("sql:").casefold() for name in ids]
    require(ids and all(name.startswith("sql:") for name in ids)
            and len(set(names)) == len(ids), "Wrong or duplicate SQL inventory")
    return f"""
_registry = getattr(sd, "_context", sd)._impl
_scalar = {{name.casefold() for name in _registry.list_scalar_udfs()}}
_aggregate = {{name.casefold() for name in _registry.list_aggregate_udfs()}}
_unknown = set({names!r}) - (_scalar ^ _aggregate)
if _unknown:
    raise RuntimeError("Unresolved or ambiguous SQL functions: " + str(sorted(_unknown)))
"""


def require_result(bank, api, role, result):
    """A compile error or an early crash cannot serve as a negative control."""
    loc = ROOT / result["path"]
    require(loc.resolve().is_relative_to(ROOT / bank / "controls"), "Unexpected control path")
    require(loc.parent.parent.parent.name == role, "Control result from a different role")
    check = read(loc / "execution.json")
    require(check["exit_code"] == result["rc"], "Control exit code changed")
    if role == "correct":
        out = (loc / "stdout.txt").read_text(errors="replace").splitlines()
        answer = str(PROBES[bank][2])
        require(result["passed"] is True and result["rc"] == 0
                and result["witness"] in ("result=" + answer, "result=" + answer + ".0")
                and "__CHECK__ " + api + " " + result["witness"] in out,
                "Known-good program did not run and produce the expected witness")
    else:
        error = (loc / "stderr.txt").read_text(errors="replace")
        require(result["passed"] is False and result["rc"] not in (None, 0, 124)
                and "AssertionError" in error, "Negative control did not reach its assertion")
    evidence = ("execution.json", "response.txt", "stdout.txt", "stderr.txt")
    require(all((loc / name).is_file() and not (loc / name).is_symlink() for name in evidence),
            "Missing control evidence")
    return {
        str((loc / name).relative_to(ROOT)): digest((loc / name).read_bytes())
        for name in evidence
    }


def run_controls(bank, env, ids):
    """Exercise the same scaffold, isolation and launcher used for paid examples."""
    require_offline_support(bank, ids)
    api, _, answer = PROBES[bank]
    require(api in ids, "Probe outside eligible set")
    runtime = worker_digest(bank)
    dest = ROOT / bank / "controls" / str(time.time_ns())
    results, files = {}, {}
    for role, wanted in (("correct", answer), ("wrong", answer + 10)):
        snippet = example(bank, wanted)
        if bank in IMPORTS and role == "correct":
            snippet = python_probe(bank, ids) + snippet
        if bank == "sedonadb" and role == "correct":
            snippet = sql_probe(ids) + snippet
        result = native_attempt(env, bank, api, dest / role, lambda system, user: snippet)
        print(bank, role, result["status"], result["path"], flush=True)
        require(result["passed"] == (role == "correct"),
                f"Blocked {bank} at {role} control. Inspect {result['path']}")
        files.update(require_result(bank, api, role, result))
        results[role] = result
    require(runtime == worker_digest(bank), "Worker changed during control execution")
    return dict(target=api, results=results, passed=True, files=files, runtime=runtime,
                control_source=digest(Path(__file__).read_bytes()),
                selected=digest(json.dumps(ids).encode()), imports=list(IMPORTS.get(bank, ())))


def validate_controls(bank, ids):
    """Only admit receipts bound to this ordered inventory and the original logs."""
    require_offline_support(bank, ids)
    row = read(ROOT / bank / "controls.json")
    require(row.get("passed") is True and row.get("target") == PROBES[bank][0]
            and row.get("control_source") == digest(Path(__file__).read_bytes())
            and row.get("selected") == digest(json.dumps(ids).encode())
            and row.get("imports") == list(IMPORTS.get(bank, ())), "Missing or stale controls")
    require(row.get("runtime") == worker_digest(bank), "Worker packages or binaries changed")
    files = {}
    for role in ("correct", "wrong"):
        files.update(require_result(bank, row["target"], role, row["results"][role]))
    require(row.get("files") == files, "Changed control evidence")


def check(bank):
    require(bank in PROBES, "Unknown control bank")
    root = ROOT / bank
    with (root / "controls.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(not (ROOT / "release.json").exists(), "Cannot overwrite frozen control receipts")
        # Invalidate any earlier success before a recheck that may crash.
        save(root / "controls.json", {"passed": False})
        env, ids, *_ = setup(bank)
        save(root / "controls.json", run_controls(bank, env, ids))


if __name__ == "__main__":
    os.umask(0o077)
    check(sys.argv[1])
