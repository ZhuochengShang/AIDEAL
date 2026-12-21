# API discovery on 31 puzzles

Run this comparison offline from the repository root with Python 3.10 or later.

```sh
python3 scripts/discovery_metrics.py
```

Each puzzle has four trials. A guided prompt suggests operations. A discovery prompt leaves the choice to the agent. Within each prompt, one trial offers aliases and their signatures. The other uses the original library interface. Both use the original documentation. Each trial ends on success or after two repairs.

| Prompt | Aliases | Initial | By repair 1 | By repair 2 | Output alone | All targets |
|---|---|---:|---:|---:|---:|---:|
| Guided | Off | 14 | 24 | 25 | 25 | 22 |
| Guided | On | 16 | 20 | 22 | 22 | 19 |
| Discovery | Off | 6 | 6 | 6 | 10 | 3 |
| Discovery | On | 17 | 18 | 20 | 21 | 14 |

Every count is out of 31. The 31 puzzles contain 99 input cases. Each puzzle uses three inputs, except the five SedonaDB puzzles, which use four or five. The primary check requires all outputs to match and evidence of library use in the same attempt. The output column counts a puzzle if any attempt matches all its expected outputs. The last column also requires evidence for every intended operation in the accepted program. The JVM check detects compiled calls. A program may skip a call at runtime or discard its result.

With aliases the discovery trials gained 14 passes and lost none. Guided trials gained two and lost five. Three MDAnalysis puzzles already produced correct outputs without evidence of library use when aliases were unavailable. The change in acceptance therefore includes changes in API use. The pilot covers 12 distinct alias targets and one trial per condition. Several puzzles share an operation.

## Reproduce the comparison

* [Outcome flags](outcomes.csv) provide the paired data for the offline command. An ordinal identifies each puzzle. Round labels give the earliest qualifying attempt. Failed means no qualifying attempt. The strict and target_alias flags refer to the accepted program. The latter records evidence of a relevant alias.
* [Summary](summary.csv) distinguishes the original and corrected evaluator. [Round counts](by-round.csv) break the comparison down by difficulty and library. [Verification counts](verification.json) account for replies reused and new calls in the correction.
* The original checker inserted complete Java and Scala methods inside another method. The correction accepts either a body or a single matching outer declaration. It rechecked 43 trials, carried forward 81, and requested 32 new repairs where feedback changed. The original result was 52 passes across 124 trials. The corrected result was 73. Both use Gemini 3.1 Flash-Lite.
* The public command checks pairing, counts and consistency of the exported flags. Replaying programs and verifying worker receipts require the frozen study release, including its private test bank, runtimes and logs. The replay and audit scripts in this branch accompany that release. These private files stay out of the public export.
