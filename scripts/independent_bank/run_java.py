#!/usr/bin/env python3
"""Compile and run one Java control program against an exact JAR classpath."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--java', required=True)
    parser.add_argument('--classpath', required=True)
    parser.add_argument('--program', required=True)
    parser.add_argument('--fixture', required=True)
    parser.add_argument('--work', required=True)
    args = parser.parse_args()
    java = Path(args.java).resolve()
    javac = java.with_name('javac')
    jar = Path(args.classpath).resolve()
    source = Path(args.program).resolve()
    fixture = Path(args.fixture).resolve()
    if not all(path.is_file() for path in (java, javac, jar, source, fixture)):
        raise FileNotFoundError('Java runtime, JAR, program, or fixture is missing')
    work = Path(args.work).resolve()
    classes = work / 'classes'
    classes.mkdir(parents=True, exist_ok=False)
    local_source = work / 'Candidate.java'
    shutil.copyfile(source, local_source)
    compiled = subprocess.run(
        [str(javac), '--release', '8', '-cp', str(jar), '-d', str(classes), str(local_source)],
        cwd=work, check=False)
    if compiled.returncode:
        return compiled.returncode
    classpath = os.pathsep.join((str(classes), str(jar)))
    return subprocess.run(
        [str(java), '-ea', '-Djava.awt.headless=true', '-cp', classpath,
         'Candidate', str(fixture)], cwd=work, check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
