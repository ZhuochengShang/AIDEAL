"""Complete the resource audit when the unchanged audience evaluator finishes."""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("reporter", type=Path)
    parser.add_argument("reporter_sha256")
    args = parser.parse_args()
    run = args.study / "s2-geos-matched-repair-policy"
    completion = run / "evaluation-controller/COMPLETION.json"
    output = run / "audited-final-report"
    if digest(args.reporter) != args.reporter_sha256:
        raise ValueError("Resource reader changed")
    with (run / "resource-audit.lock").open("a+") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if (output / "REPORT.json").is_file():
            return
        # Evaluation and admission are owned by the existing controller. This
        # reader only consumes the completed evidence and never issues a model call.
        pid = int((args.study / "matched-repair-pipeline.pid").read_text())
        while not completion.is_file():
            os.kill(pid, 0)
            time.sleep(45)
        receipts = json.loads((run / "authoring-source.json").read_bytes())["receipts"]
        if len(receipts) != 4 or len({r["path"] for r in receipts}) != len(receipts):
            raise ValueError("Expected one alias and three hint authoring receipts")
        options = []
        for receipt in receipts:
            path = Path(receipt["path"])
            if digest(path) != receipt["sha256"]:
                raise ValueError("An authoring receipt changed")
            options.extend(["--authoring", str(path)])
        if digest(args.reporter) != args.reporter_sha256:
            raise ValueError("Resource reader changed while waiting")
        subprocess.run([sys.executable, "-B", str(args.reporter),
                        "--controller-completion", str(completion), *options,
                        "--input-price", "0.25", "--output-price", "1.50",
                        "--output", str(output)], check=True)


if __name__ == "__main__":
    main()
