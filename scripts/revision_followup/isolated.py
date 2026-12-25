"""Constrain the native study's compile/run step to one Linux namespace.

Only the assembled scaffold and (for SQL) target receipt enter the temporary
working directory. Keep the original absolute paths so native diagnostics,
input bindings and output checks continue to refer to the same attempt.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shlex
from pathlib import Path

from runtime_layout import directory

HERE = Path(__file__).resolve().parent
SOURCES = {
    "rdpro_scala": "ApiTest.scala",
    "thumbnailator": "ApiTest.java",
    "sedonadb": "ApiTest.py",
    "mdanalysis": "api_test.py",
    "tslearn": "api_test.py",
    "mir_eval": "api_test.py",
}


def checked(path, expected):
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise RuntimeError("Changed execution dependency: " + path.name)
    return path


def inputs(bank, ex):
    """Permit declared fixtures only. A shapefile requires adjacent sidecars."""
    root = directory(f"fixtures.{bank}")
    for name, raw in ex["sample_data"].items():
        if name == "output_dir":
            continue
        path = Path(str(raw).removeprefix("file://"))
        target = path.resolve(strict=True)
        if not target.is_relative_to(root) or ".." in path.parts or not path.is_absolute():
            raise ValueError("Fixture outside the frozen input directory")
        if target.is_dir():
            if bank != "mdanalysis" or target != root:
                raise ValueError("Unexpected fixture directory")
            # Its five files are mounted individually from the other bindings.
            continue
        yield path
        if bank == "rdpro_scala" and path.suffix == ".shp":
            for ext in (".shx", ".dbf", ".cpg", ".prj"):
                sidecar = path.with_suffix(ext)
                if sidecar.resolve(strict=True).parent != root:
                    raise ValueError("Unexpected shapefile sidecar")
                yield sidecar


def _python_mounts(bank, command, args, mount):
    """Use only the reviewed Python paths. Never fall back to a login environment."""
    base = directory("python_venv")
    layers = [base]
    if bank == "mdanalysis":
        # The upstream command clears PYTHONPATH. Mount both read-only package
        # layers and use the interpreter that activates them, in that order.
        layers += [directory("mdanalysis_venv"), directory("mdanalysis_extra")]
        sites = [d / "lib/python3.12/site-packages" for d in layers]
        for i, name in enumerate(("aideal_readonly_base.pth", "aideal_readonly_layers.pth"), 1):
            path = sites[i] / name
            if path.is_symlink() or path.read_text().splitlines() != list(map(str, sites[:i][::-1])):
                raise RuntimeError("Unverified Python layer order in " + name)
        old = str(base / "bin/python")
        if command.count(old) != 1 or old not in shlex.split(command):
            raise RuntimeError("Unexpected MDAnalysis worker interpreter")
        command = command.replace(old, str(layers[-1] / "bin/python"), 1)
    for venv in layers:
        mount(venv / "pyvenv.cfg")
        mount(venv / "lib/python3.12/site-packages")
        args.extend(["--symlink", "/usr/bin/python3.12", str(venv / "bin/python"),
                     "--symlink", "lib", str(venv / "lib64")])
    return command


def wrap(bank: str, command: str, attempt: Path, output: Path, ex: dict) -> str:
    """Return one quoted shell command. Never run a fallback on the host."""
    source = attempt / SOURCES[bank]
    if (
        not attempt.is_relative_to(HERE / bank)
        or not re.fullmatch(r"attempt_[0-9]+", attempt.name)
        or output != attempt / "output"
        or not output.is_dir()
        or output.resolve(strict=True) != output
        or any(output.iterdir())
        or source.resolve(strict=True) != source
        or not source.is_file()
    ):
        raise ValueError("Expected a fresh attempt, scaffold and empty output directory")
    bw = checked(
        Path("/usr/bin/bwrap"), "02326bd3e49cd7e6bd16cb387e97d40c76bb775c8602c26a2bbb2f2a6e82161c"
    )
    # Bubblewrap 0.4 lacks --clearenv. Start it with an explicit, blank environment.
    args = [
        "/usr/bin/env",
        "-i",
        str(bw),
        "--unshare-all",
        "--new-session",
        "--die-with-parent",
        "--cap-drop",
        "ALL",
        "--hostname",
        "localhost",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--tmpfs",
        "/etc",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/lib",
        "/lib",
        "--symlink",
        "usr/lib64",
        "/lib64",
        "--dir",
        "/usr/bin",
        "--symlink",
        "bash",
        "/usr/bin/sh",
    ]

    def mount(path, dest=None):
        args.extend(["--ro-bind", str(Path(path).resolve(strict=True)), str(dest or path)])

    for path in (
        "/usr/bin/bash",
        "/usr/bin/env",
        "/usr/bin/mkdir",
        "/usr/bin/id",
        "/usr/bin/groups",
        "/usr/lib",
        "/usr/lib64",
        "/usr/share/fonts",
        "/usr/share/fontconfig",
        "/usr/share/zoneinfo",
        "/usr/share/locale",
        "/etc/ld.so.cache",
        "/etc/localtime",
        "/etc/fonts",
    ):
        mount(path)
    env = dict(
        PATH="/usr/bin:/bin",
        LANG="C.UTF-8",
        LC_ALL="C.UTF-8",
        USER="aideal",
        HOME="/tmp",
        TMPDIR="/tmp",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONNOUSERSITE="1",
        NUMBA_CACHE_DIR="/tmp/numba",
        OPENBLAS_NUM_THREADS="1",
        OMP_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
        RAYON_NUM_THREADS="2",
        TOKIO_WORKER_THREADS="2",
    )
    if bank in {"rdpro_scala", "thumbnailator"}:
        jdk = directory("jdk17")
        mount(jdk)
        env.update(JAVA_HOME=str(jdk), JAVA_TOOL_OPTIONS="-ea", PATH=f"{jdk}/bin:/usr/bin:/bin")
    if bank in {"rdpro_scala", "sedonadb"}:
        # The two Python 3.10 launchers link to Conda. Exclude its package store
        # and expose just its interpreter, standard library and dynamic dependencies.
        base = directory("conda")
        binary = base / "bin/python3.10"
        mount(binary)
        mount(base / "lib/python3.10")
        args.extend(["--tmpfs", str(base / "lib/python3.10/site-packages")])
        for lib in (
            "libffi.so.8",
            "libsqlite3.so.0",
            "libz.so.1",
            "libbz2.so.1.0",
            "libcrypto.so.3",
            "libssl.so.3",
            "liblzma.so.5",
            "libexpat.so.1",
        ):
            mount(base / "lib" / lib)
        mount(directory("launcher") / "pyvenv.cfg")
        args.extend(["--symlink", str(binary), str(directory("launcher") / "bin/python")])
    if bank == "rdpro_scala":
        # Hadoop updates output permissions and Spark removes temporary files.
        # Mount just these executables. All inputs remain read-only.
        for tool in ("/usr/bin/chmod", "/usr/bin/rm"):
            if not os.access(tool, os.X_OK):
                raise RuntimeError("Missing RDPro worker executable: " + tool)
            mount(tool)
        mount(
            checked(
                directory("scala") / "run_spark_scala.py",
                "114ee903966c8e9e2f326375b5fc6e786e38207db5024bc5f8399e344174e64e",
            )
        )
        cp = checked(
            directory("classpath") / "rdpro-classpath.json",
            "9a57a9445c6c149c8cd75d976225ea70e75fc5ffccb985230a7b45430a0d13c5",
        )
        mount(cp)
        for jar in json.loads(cp.read_bytes()):
            mount(jar)
        env.update(SPARK_LOCAL_IP="127.0.0.1", SPARK_USER="aideal", HADOOP_USER_NAME="aideal")
    elif bank == "thumbnailator":
        mount(
            checked(
                directory("jars") / "thumbnailator-0.4.21.jar",
                "9ba7b5a55731932f2aec94e138b0f15166158e5881497dfb555db30836b7d607",
            )
        )
    elif bank == "sedonadb":
        sql = directory("sql")
        mount(
            checked(
                sql / "run_snippet.py",
                "47920fbe30774e6daf84ac2e009d8b5d6f97d436f172034abc3cd236095aa67b",
            )
        )
        mount(
            checked(
                sql / "sedona_runtime.py",
                "11a6e946348234cd6954b34df1542b8ec89d67cdc1c7da6042991e2c89e93359",
            )
        )
        venv = directory("sql_venv")
        mount(venv / "pyvenv.cfg")
        mount(venv / "lib/python3.10/site-packages")
        args.extend(
            ["--symlink", str(directory("launcher") / "bin/python"), str(venv / "bin/python")]
        )
    else:
        mount("/usr/bin/python3.12")
        command = _python_mounts(bank, command, args, mount)
    for path in sorted(set(inputs(bank, ex))):
        mount(path)
    for key, value in env.items():
        args.extend(["--setenv", key, value])
    # A private work tree prevents the program from reading or changing the
    # controller's prompts, previous attempts, receipts or validation evidence.
    args.extend(["--tmpfs", str(attempt)])
    mount(source)
    if bank == "sedonadb":
        receipt = attempt / "requested_target.json"
        if receipt.resolve(strict=True) != receipt:
            raise ValueError("Linked SQL target receipt")
        mount(receipt)
    # Spark's local login needs a uid mapping. Write to the namespace's private
    # /etc only, without exposing lab user records or its hosts database.
    bootstrap = (
        f"printf 'aideal:x:{os.getuid()}:{os.getgid()}::/tmp:/bin/sh\\n' >/etc/passwd && "
        f"printf 'aideal:x:{os.getgid()}:\\n' >/etc/group && "
        "printf '127.0.0.1 localhost\\n' >/etc/hosts && "
        'exec /bin/sh -c "$1"'
    )
    args.extend(
        [
            "--bind",
            str(output),
            str(output),
            "--chdir",
            str(attempt),
            "--",
            "/bin/sh",
            "-c",
            bootstrap,
            "aideal",
            command,
        ]
    )
    return shlex.join(args)
