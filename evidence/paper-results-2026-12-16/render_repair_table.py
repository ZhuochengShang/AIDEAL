"""Render the paper table from verified per-round counts, tokens and times."""
import csv
from collections import defaultdict
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BANKS = ("RDPro Java", "RDPro Scala", "SedonaDB", "MDAnalysis", "tslearn", "mir_eval", "Thumbnailator")
DOCS = ("O", "R")
FIELDS = ("attempted_targets", "new_passes", "input_tokens", "output_tokens", "recorded_seconds")
records = defaultdict(lambda: defaultdict(lambda: defaultdict(Decimal)))
with (ROOT / "ROUND_RESOURCES.csv").open() as stream:
    for item in csv.DictReader(stream):
        bank, doc, stage = item["bank"], item["condition"], item["round"]
        if doc not in DOCS:
            continue
        if stage in records[bank, doc]:
            raise ValueError("Duplicate round for " + bank + "/" + doc + "/" + stage)
        for field in FIELDS:
            value = Decimal(item[field])
            records[bank, doc][stage][field] = value
            records["All APIs", doc][stage][field] += value

def final_count(stages):
    return sum(stages[r]["new_passes"] for r in ("R0", "R1", "R2"))

def recovery(row):
    new, attempted = row["new_passes"], row["attempted_targets"]
    return rf"{new:,}/{attempted:,} ({100*new/attempted:.1f})"

lines = [r"""\begin{table*}[t]
\centering
\caption{Native program acceptance, repair success, and evaluation cost}
\label{tab:repair-gains}\label{tab:documentation-resources}
\footnotesize
\setlength{\tabcolsep}{3.4pt}
\begin{tabular}{@{}llrrr@{\hspace{1em}}rr@{\hspace{1em}}rrr@{}}
\toprule
& & & \multicolumn{2}{c}{Accepted (\% of all APIs)} &
\multicolumn{2}{c}{New passes / repairs attempted (\%)} &
\multicolumn{3}{c}{Mean cost per scheduled API} \\
\cmidrule(lr){4-5}\cmidrule(lr){6-7}\cmidrule(l){8-10}
Library bank & README & APIs & First try & By repair 2 & First repair & Second repair &
\shortstack{Input\\(k tokens)} & \shortstack{Output\\(k tokens)} & Time (s) \\
\midrule"""]
for bank in (*BANKS, "All APIs"):
    if bank == "All APIs":
        lines.append(r"\midrule")
    counts = [final_count(records[bank, doc]) for doc in DOCS]
    for index, doc in enumerate(DOCS):
        stages = records[bank, doc]
        if set(stages) != {"R0","R1","R2"}:
            raise ValueError("Incomplete bank " + bank)
        n = stages["R0"]["attempted_targets"]
        if n != records[bank, "O"]["R0"]["attempted_targets"]:
            raise ValueError("Document versions need the same API bank")
        final = f"{100*counts[index]/n:.1f}"
        if counts[index] == max(counts):
            final = r"\textbf{" + final + "}"
        shared = bank.replace("_",r"\_") if index == 0 else ""
        label = "Original" if doc == "O" else "Generated"
        cells = [shared, label, f"{n:,}" if index==0 else "", f"{100*stages['R0']['new_passes']/n:.1f}",
                 final, recovery(stages["R1"]), recovery(stages["R2"])]
        for key in ("input_tokens","output_tokens","recorded_seconds"):
            mean = sum(r[key] for r in stages.values()) / n
            cells.append(f"{mean:.1f}" if key=="recorded_seconds" else f"{mean/1000:.2f}")
        lines.append(" & ".join(cells) + r" \\")
    if bank not in ("Thumbnailator", "All APIs"):
        lines.append(r"\addlinespace[1.5pt]")
lines.append(r"""\bottomrule
\end{tabular}
\end{table*}""")
(ROOT/"tables/documentation_resources.tex").write_text("\n".join(lines)+"\n")
