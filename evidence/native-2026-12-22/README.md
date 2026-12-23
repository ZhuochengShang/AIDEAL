# Study 1 · Six libraries and eight configurations

The completed comparison covers **2,711 eligible APIs × 8 configurations = 21,688 trials**. Each trial starts with a fresh program and allows up to two repairs. The agent chooses an example and writes its own checks. These results measure native acceptance. The [fixed tasks](../rdpro-scala/) and [discovery puzzles](../discovery-31/) use independent checks.

## Verify the public results

From the repository root with Python 3.10 or later, run these offline commands.

```sh
python3 scripts/native_metrics.py
python3 scripts/public_dashboard.py --output .local/results.html
```

Open `.local/results.html` to compare rounds. The commands need neither a provider key nor a library installation. The verifier recomputes first passes, gains and losses from paired outcomes and checks the tables against one another. It checks the arithmetic of usage and hint summaries. Verifying individual API calls, execution logs and provider bills requires the original private records.

## Read one result

1. Find an API in [six-trials.csv](six-trials.csv). Each row holds its eight outcomes. **R0** means the initial program passed. **R1** and **R2** identify the first successful repair. **No pass** means the trial earned no credit.
2. Compare the same row in two columns. **O** supplies original documentation. **R** supplies the generated README. **A** adds aliases. **H** adds embedded hints. Joined letters turn on multiple resources. A column without R uses original documentation.
3. Use [the library matrix](Table-4-all-conditions.csv) for final counts or [rounds and costs](six-conditions.csv) for first passes, token usage and timing. Each trial contributes at most one pass. For Original, 1,122 initial passes plus 400 and 183 new passes yield 1,705. Seconds sum recorded operations, which can overlap across jobs.

| Resources | Initial | New at repair 1 | New at repair 2 | Total | Change vs Original |
|---|---:|---:|---:|---:|---:|
| Original | 1,122 | 400 | 183 | 1,705 | 0 |
| README only | 1,138 | 383 | 184 | 1,705 | 0 |
| Aliases only | 1,127 | 396 | 178 | 1,701 | −4 |
| Error hints only | 1,132 | 382 | 165 | 1,679 | −26 |
| Combined | 1,129 | 405 | 188 | **1,722** | +17 |
| README + aliases | 1,124 | 397 | 173 | 1,694 | −11 |
| README + hints | 1,125 | 406 | 182 | 1,713 | +8 |
| Aliases + hints | 1,117 | 405 | 167 | 1,689 | −16 |

Combined gained 285 passes and lost 268 relative to Original. The net difference was 17 passes, or 0.63 percentage points. A single trial per API and condition leaves variation across repeated generations unresolved.

[Hint delivery](hint-delivery.csv) counts the repair requests that actually carried an embedded diagnostic. Across 24 configurations, 22 of 10,902 eligible repairs received a hint. Seven recorded a pass on that attempt. The count alone cannot identify which successes the hint caused.

## Scope and provenance

The December 22, 2026 export completes [the December 21 snapshot](../native-2026-12-21/). It adds RDPro Scala Combined and the four tslearn settings with hints. All 48 configurations finished. The [study metadata](../../CURRENT_STUDY.json) distinguishes 2,745 scheduled targets per condition from the 2,711 eligible targets after removing 32 in MDAnalysis and two in tslearn. This analysis uses the Scala interface for RDPro and SQL for SedonaDB.

An eligible API stays in the denominator when its program skips a check or fails to establish a verifiable result. The [persistent cases](persistent.csv) cover 551 APIs without a credited pass in any configuration. Of these, 518 failed all 24 attempts, 24 had a recorded pass withheld during screening and nine had an incomplete response without a recorded pass. The condition columns in this file show terminal outcomes **before** the check review.

The [original reference coverage](../native-2026-12-21/coverage.csv) still covers all 2,711 screened APIs under the two documentation conditions. The [failure catalogue](../native-2026-12-21/failures_by_initial_error.csv) instead groups their 3,180 initial nonpasses **before screening**. The third repair is a separate follow-up.
