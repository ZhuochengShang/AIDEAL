#!/usr/bin/env python3
"""Compile and execute one isolated Scala alias validation harness."""

from argparse import ArgumentParser
import json
import os
from pathlib import Path
import subprocess


def run(argv) -> int:
    completed = subprocess.run([str(item) for item in argv], check=False)
    return completed.returncode


def main() -> int:
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("compile", "forwarding", "output", "error", "smoke"))
    parser.add_argument("--java", type=Path, required=True)
    parser.add_argument("--classpath", type=Path, required=True)
    parser.add_argument("--classes", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--harness", type=Path)
    args = parser.parse_args()
    jars = json.loads(args.classpath.read_text())
    if not isinstance(jars, list) or not jars or any(not Path(item).is_file() for item in jars):
        raise FileNotFoundError("Every pinned Scala runtime JAR must exist")
    classpath = os.pathsep.join(jars)
    args.classes.mkdir(parents=True, exist_ok=True)
    if args.mode == "compile":
        if args.source is None or args.harness is None:
            raise ValueError("compile requires source and harness")
        code = run([args.java, "-cp", classpath, "scala.tools.nsc.Main",
                    "-classpath", classpath, "-d", args.classes,
                    args.source, args.harness])
        if code == 0:
            print("AIDEAL_IMPORT_BUILD_PASS")
        return code
    code = run([args.java, "-cp", f"{args.classes}{os.pathsep}{classpath}",
                "Validation0004", args.mode])
    return code


if __name__ == "__main__":
    raise SystemExit(main())
