"""Verify the published Study 2 outcome arithmetic using standard Python only."""
import csv
import hashlib
from pathlib import Path

PATH = Path(__file__).with_name("study2-pairs.csv")
DIGEST = "55839522108d8f5d559b8af7b825c2ef5cbba0df069083484ec7d58e9e713be3"
FIELDS = "library edited generated_pass revised_pass gain loss setup_flag same_prompt same_program".split()
# Paired APIs, edited, generated passes, revised passes, gains, losses, setup flags.
EXPECTED = {
    "RDPro Scala": (261, 4, 12, 12, 1, 1, 2),
    "SedonaDB SQL": (217, 8, 95, 96, 3, 2, 0),
    "MDAnalysis": (1482, 45, 594, 615, 27, 6, 0),
    "tslearn": (352, 17, 217, 228, 12, 1, 5),
    "mir_eval": (178, 11, 136, 143, 8, 1, 0),
    "Thumbnailator": (221, 0, 63, 62, 0, 1, 0),
}


def require(test, message):
    if not test:
        raise SystemExit("Verification failed. " + message)


def load():
    raw = PATH.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "File digest mismatch.")
    reader = csv.DictReader(raw.decode("utf-8").splitlines())
    require(reader.fieldnames == FIELDS, "Unexpected header.")
    pairs = []
    for line, row in enumerate(reader, start=2):
        message = "Invalid pair on line " + str(line)
        require(row["library"] in EXPECTED and None not in row, message)
        for field in FIELDS[1:]:
            require(row[field] in ("0", "1"), message)
            row[field] = int(row[field])
        a, b = row["generated_pass"], row["revised_pass"]
        require(row["gain"] == (b > a) and row["loss"] == (a > b), message)
        require(row["edited"] + row["same_prompt"] == 1, message)
        if row["same_program"]:
            require(a == b, message)
        if row["setup_flag"]:
            require(row["same_prompt"] and row["same_program"] and a == b == 0, message)
        pairs.append(row)
    return pairs


def report(label, rows, expected):
    actual = (len(rows),) + tuple(sum(row[k] for row in rows) for k in FIELDS[1:7])
    require(actual == expected, label + " totals differ from the screened release.")
    n, edited, a, b, gains, losses, flags = actual
    require(b - a == gains - losses, label + " gain and loss counts disagree.")
    print(f"{label:24} {n:5} {edited:5} {a:5} {b:5} {gains:5} {losses:5} {flags:5} "
          f"{b-a:+5} {100*(b-a)/n:+8.4f}")


def main():
    pairs = load()
    print("Group                     APIs Edits   Gen   Rev  Gain  Loss  Flag   Net       pp")
    for library, expected in EXPECTED.items():
        report(library, [r for r in pairs if r["library"] == library], expected)
    report("Main comparison", pairs, (2711, 85, 1117, 1156, 51, 12, 7))
    report("Edited", [r for r in pairs if r["edited"]], (85, 85, 10, 53, 50, 7, 0))
    unchanged = [r for r in pairs if not r["edited"]]
    report("Unchanged", unchanged, (2626, 0, 1107, 1103, 1, 5, 7))
    require(sum(r["same_program"] for r in unchanged) == 2573, "Program count differs.")
    report("Omit seven setup cases", [r for r in pairs if not r["setup_flag"]],
           (2704, 85, 1117, 1156, 51, 12, 0))
    print("Verified the published pair counts and sensitivity arithmetic.")


if __name__ == "__main__":
    main()
