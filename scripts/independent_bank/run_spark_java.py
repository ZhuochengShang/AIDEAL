#!/usr/bin/env python3
"""Compile one Java program and run it with the pinned Spark/RDPro classpath."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile
import shutil


JAVA17_OPENS = (
    'java.base/java.lang', 'java.base/java.lang.invoke', 'java.base/java.lang.reflect',
    'java.base/java.io', 'java.base/java.net', 'java.base/java.nio',
    'java.base/java.util', 'java.base/java.util.concurrent',
    'java.base/java.util.concurrent.atomic', 'java.base/sun.nio.ch',
    'java.base/sun.nio.cs', 'java.base/sun.security.action',
    'java.base/sun.util.calendar', 'java.security.jgss/sun.security.krb5',
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--java', required=True)
    parser.add_argument('--classpath-file', required=True)
    parser.add_argument('--program', required=True)
    parser.add_argument('--fixture', required=True)
    parser.add_argument('--work', required=True)
    args = parser.parse_args()
    java = Path(args.java).resolve()
    javac = java.with_name('javac')
    classpath_file = Path(args.classpath_file).resolve()
    program = Path(args.program).resolve()
    fixture = Path(args.fixture).resolve()
    if not all(path.is_file() for path in (java, javac, classpath_file, program, fixture)):
        raise FileNotFoundError('Java runtime, classpath, program, or fixture is missing')
    jars = json.loads(classpath_file.read_text(encoding='utf-8'))
    if not isinstance(jars, list) or not jars or any(not Path(item).is_file() for item in jars):
        raise ValueError('every pinned RDPro classpath entry must exist')
    classpath = os.pathsep.join(jars)
    work = Path(args.work).resolve()
    classes = work / 'classes'
    classes.mkdir(parents=True, exist_ok=False)
    local_program = work / 'ApiTest.java'
    shutil.copyfile(program, local_program)
    compiled = subprocess.run(
        [str(javac), '-cp', classpath, '-d', str(classes), str(local_program)],
        cwd=work, check=False)
    if compiled.returncode:
        return compiled.returncode
    app = work / 'app.jar'
    with zipfile.ZipFile(app, 'w', zipfile.ZIP_DEFLATED) as archive:
        for item in sorted(classes.rglob('*.class')):
            archive.write(item, item.relative_to(classes))
    env = os.environ.copy()
    env['SPARK_LOCAL_IP'] = '127.0.0.1'
    command = [
        str(java), '-ea', '-Xmx2g', '-XX:+IgnoreUnrecognizedVMOptions',
        *['--add-opens=' + item + '=ALL-UNNAMED' for item in JAVA17_OPENS],
        '-Djdk.reflect.useDirectMethodHandle=false', '-Djava.net.preferIPv4Stack=true',
        '-cp', classpath, 'org.apache.spark.deploy.SparkSubmit', '--master', 'local[2]',
        '--conf', 'spark.ui.enabled=false', '--conf', 'spark.driver.bindAddress=127.0.0.1',
        '--conf', 'spark.driver.host=127.0.0.1', '--conf', 'spark.sql.shuffle.partitions=2',
        '--conf', 'spark.sql.warehouse.dir=' + str(work / 'warehouse'),
        '--conf', 'spark.local.dir=' + str(work / 'spark-tmp'),
        '--class', 'ApiTest', '--jars', ','.join(jars), str(app), str(fixture),
    ]
    return subprocess.run(command, env=env, cwd=work, check=False).returncode


if __name__ == '__main__':
    sys.exit(main())
