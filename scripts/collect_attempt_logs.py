"""Export a diagnostic excerpt and the failing check per saved native failure.

Use --lab to read the supplied study root through the lab SSH alias, or omit
it to read a local study. The only output on stdout is gzip-compressed JSONL.
One object corresponds to one Failures.csv row in input order. Never export
programs, responses, prompts, file contents or the complete output streams.
Treat exports as private research data even after path and credential masking.
"""
import argparse
import concurrent.futures
import csv
import gzip
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys

ATTEMPT = re.compile(
    r"(?:[A-Za-z0-9_.-]+/)+apis/([a-f0-9]{20})/round_0([012])/execution/"
    r"run_[A-Za-z0-9_.-]+--([a-f0-9]{64})/attempt_[0-9]{4}"
)
PROGRAMS = ("api_test.py", "ApiTest.py", "ApiTest.java", "ApiTest.scala")
SECRET = re.compile(
    r"\b(?:AIza|AQ\.|sk-|ghp_|github_pat_)[A-Za-z0-9_.-]{16,}"
    r"|(?i:\bBearer\s+[A-Za-z0-9_.+/=-]{8,})"
    r"|(?i:\b(?:api[_-]?key|access[_-]?token|password|authorization)[\"']?\s*[=:]\s*[\"']?[^\s,\"']+)"
    r"|(?i:\b[a-z]+://[^/\s:@]+:[^/\s@]+@)"
)
HOME = re.compile(r"/(?:home|Users)/[A-Za-z0-9_.-]+")
TEMP = re.compile(r"/(?:private/)?(?:var/)?tmp/")
EXCEPTION = re.compile(
    r"(?m)^(?:__RUN_ERR__ )?(?:[\w$.]+(?:Error|Exception|Panic)|"
    r"StopIteration|UnsupportedOperation|Fatal Python error)(?::[^\n]*)?$"
)
COMPILER = re.compile(r"ApiTest\.(?:java|scala):\d+: error:[^\n]*")
CHECK = re.compile(r"(?:\bassert\w*\b|\b(?:require|check)\s*\(|\bAssertionError\b)")
SENSITIVE = re.compile(r"(?i)(?:^|[^\w])(?:secret|api[_-]?key|password|authorization|"
                       r"bearer|private[_-]?key|credential|access[_-]?token)\b")
IDENTIFIER = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def excerpt(stream):
    """Prefer the runner's error to secondary failures during Spark shutdown."""
    compiler = COMPILER.search(stream)
    if compiler:
        return compiler[0]
    matches = list(EXCEPTION.finditer(stream))
    for match in matches:
        if match[0].startswith("__RUN_ERR__ "):
            return match[0][len("__RUN_ERR__ "):]
    if matches:
        return matches[-1][0]
    return ""


def validate(path):
    match = ATTEMPT.fullmatch(path)
    if not match or not match[3].startswith(match[1]) or any(
            part in (".", "..") for part in path.split("/")):
        raise ValueError("Unexpected attempt path")
    return match[2]


def read_index(file):
    rows = []
    with file.open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            path = row["Lab attempt directory"]
            if row["Round"] != "R" + validate(path):
                raise ValueError("Round and attempt path disagree")
            rows.append((path, row["Diagnostic group"] == "Model output"))
    if not rows or len({p for p, _ in rows}) != len(rows):
        raise ValueError("Empty or duplicated attempt index")
    return rows


def locate(source, stderr, stdout):
    """First compiler error, innermost Python frame or JVM frame at the throw site."""
    name = re.escape(source)
    for stream in (stderr, stdout):
        match = re.search(name + r":(\d+):\s*error\b", stream)
        if match:
            return int(match[1])
    for stream in (stderr, stdout):
        if source.endswith(".py"):
            frames = re.findall(r'File "(?:[^"\n]*/)?' + name + r'", line (\d+)', stream)
            if frames:
                return int(frames[-1])
        else:
            # JVM stack traces list the throw site first and main() last.
            for cause in reversed(stream.split("Caused by:")):
                match = re.search(r"\(" + name + r":(\d+)\)", cause)
                if match:
                    return int(match[1])
    return None


def collect(root, item):
    path, stopped = item
    validate(path)
    directory = (root / path).resolve(strict=True)
    if directory != root / path:
        raise ValueError("Refusing to follow a link in an attempt directory")
    flags, hashes = [], {}

    def clean(text):
        if SENSITIVE.search(text):
            flags.append("sensitive line omitted")
            return ""
        text = text.replace(str(root) + "/", "<study>/")
        text = TEMP.sub("<tmp>/", HOME.sub("<home>", text))
        text = IDENTIFIER.sub("[email]", text)
        text, count = SECRET.subn("[redacted]", text)
        if count and "redacted" not in flags:
            flags.append("redacted")
        if len(text) > 512:
            flags.append("long line shortened")
            text = text[:512]
        return text

    def read(name):
        # Only fixed artifact names are read. Never read requests, configs or fixtures.
        try:
            with os.fdopen(os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW |
                                   os.O_NONBLOCK), "rb") as f:
                if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                    raise ValueError("Unexpected artifact type")
                raw = f.read()
        except FileNotFoundError:
            flags.append("missing " + name)
            return ""
        hashes[name] = hashlib.sha256(raw).hexdigest()
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            flags.append("invalid UTF-8 " + name)
            return raw.decode("utf-8", "replace")

    diagnostic = statement = source = ""
    exit_code = line = None
    if stopped:
        if (directory / "execution.json").exists():
            raise ValueError("Unexpected execution for a model output failure")
        flags.append("not executed")
    else:
        execution = read("execution.json")
        record = json.loads(execution) if execution else {}
        exit_code = record.get("exit_code")
        stderr = read("stderr.txt")
        if record.get("launched") is False:
            # No traceback exists when the input check rejects a candidate.
            flags.append("rejected before execution")
            diagnostic = clean(record.get("input_contract_error") or "Input check rejected candidate")
        else:
            diagnostic = clean(excerpt(stderr))
        names = set(os.listdir(directory)).intersection(PROGRAMS)
        if len(names) == 1:
            source = names.pop()
            lines = read(source).splitlines()
            line = locate(source, stderr, "")
            if line and line <= len(lines):
                if CHECK.search(lines[line - 1]):
                    statement = clean(lines[line - 1])
            else:
                if line:
                    flags.append("location out of range")
                line = None
        else:
            flags.append("no unique program")
    return dict(path=path, diagnostic=diagnostic, exit=exit_code,
                source=source, line=line, statement=statement, flags=flags, sha256=hashes)


def write_archive(study, rows):
    root = Path(study).resolve(strict=True)
    with gzip.GzipFile(fileobj=sys.stdout.buffer, mode="wb", compresslevel=3, mtime=0) as out:
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            # Bound the amount of Spark output held in memory per batch.
            for i in range(0, len(rows), 128):
                for record in pool.map(lambda item: collect(root, item), rows[i:i + 128]):
                    out.write((json.dumps(record, ensure_ascii=False) + "\n").encode("utf-8"))
                if i % 2048 == 0:
                    print(f"{min(i + 128, len(rows))}/{len(rows)}", file=sys.stderr)
    print(f"Collected {len(rows)} records", file=sys.stderr)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("failures", type=Path)
    parser.add_argument("--study-root", type=Path, required=True)
    parser.add_argument("--lab", action="store_true")
    args = parser.parse_args()
    rows = read_index(args.failures)
    if args.lab:
        # Send this reader and validated relative paths over stdin. No remote files are created.
        program = Path(__file__).read_text(encoding="utf-8").rsplit('\nif __name__ ==', 1)[0]
        program += f"\nwrite_archive({str(args.study_root)!r}, {rows!r})\n"
        subprocess.run(["ssh", "lab", "python3 -B -"], input=program.encode("utf-8"), check=True)
    else:
        write_archive(args.study_root, rows)


if __name__ == "__main__":
    main()
