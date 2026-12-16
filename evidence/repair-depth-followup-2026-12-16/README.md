# What does a third program repair add?

The main experiment stops after two repairs. This follow-up uses the same two documentation conditions across the same seven API banks. It starts from each checked, still-failing second repair. The model receives its own previous program and the public execution feedback selected by that bank's original runner. There is one additional logical program attempt per eligible case. Earlier passes, original evidence and README versions stay frozen. These are native program-and-assertion checks.

| Bank | Original failures eligible | Generated README failures eligible |
|---|---:|---:|
| RDPro Java | 32 | 44 |
| RDPro Scala | 210 | 223 |
| SedonaDB | 57 | 40 |
| MDAnalysis | 584 | 560 |
| tslearn | 61 | 64 |
| mir_eval | 21 | 22 |
| Thumbnailator | 69 | 74 |
| **Total** | **1,034** | **1,027** |

The primary runs accepted 2,325 of 5,628 programs initially, 3,170 after one repair and 3,563 after two. Four other cases had no checked failure at round two. The new result will report both the percentage of the 2,061 checked failures recovered and the percentage-point gain across the original 5,628 trials. Each library and documentation condition also has its own original denominator. Pending work has no final score.

The cluster study folder is `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/repair-depth-followup-2026-12-16`. Open `DESIGN.json` for the frozen scope and each bank's `COHORT.json` for the exact APIs and original result locations. Each `apis/<id>/round_03/ROUND.json` records the exact prior-program context. The native attempt folder holds the delivered request, model response, generated code and execution evidence. `STABLE.json` binds the checked result. A bank's `COMPLETE.json` marks full coverage. A prepared context alone does not count as a model call.

[Source runs](../paper-results-2026-12-16/NATIVE_RESULT_SOURCES.csv) · [Follow-up runner](third_repair.py)

Five of seven banks have completed both documents. Their third repairs recovered 98 of 484 checked failures (20.2%), adding 4.7 percentage points across the same 2,078 scheduled trials. RDPro Scala and MDAnalysis remain in progress. [Per-bank counts, tokens, and cost](VERIFIED_PROGRESS.csv) · [Paper table](../paper-results-2026-12-16/tables/third_repair.tex)

## Inspect the live comparison

On the lab host, change to the follow-up folder above and run the command below. It prints one CSV row per bank and documentation condition. Final gain, recovery percentage and cumulative acceptance appear only for completed groups. Token cost uses the recorded study rates of $0.25 per million input tokens and $1.50 per million output tokens.

```sh
python3 report_third_repair.py .
```

After all groups finish, `THIRD_REPAIR_RESULTS.csv` contains the full comparison. The total score after three attempts at repair is the 3,563 earlier passes plus newly accepted third repairs, divided by 5,628.
