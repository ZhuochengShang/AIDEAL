# SedonaDB experiment

All four SedonaDB builds passed admission. All eight branches match on the Mac, cluster and GitHub. The two documentation conditions have complete results on 217 SQL targets. All 32 packaged SedonaDB software checks passed. The first of six new conditions, aliases with original documentation, is running. Its [first complete three-attempt trace](recovery-2026-12-16-sedonadb/FIRST_LIVE_ALIAS_CHAIN.json) records the SQL diagnostics, requests and responses. [Study branches, validation and audience progress](recovery-2026-12-16-sedonadb/README.md)

## Measured audience results

Gemini 3.1 Flash-Lite wrote one program and assertion per selected API under each README. A checked failure could receive up to two repairs. Each acceptance column counts distinct programs that passed by that attempt. [Spreadsheet by round](paper-results-2026-12-16/library-results/by-round/sedonadb.csv)

| Condition | First attempt | After one repair | After two repairs | Audience calls | Recorded work | Token cost at study rates |
|---|---:|---:|---:|---:|---:|---:|
| Original documentation | 80/217 | 132/217 | 159/217 (73.3%) | 439 | 1,307.8 s | $0.929628 |
| Generated README | 101/217 | 159/217 | 177/217 (81.6%) | 391 | 1,154.7 s | $0.486189 |

D1 yielded 18 more final passes (+8.3 percentage points) and required 48 fewer repair calls. Its requests also used fewer input tokens per call. Together these reduced the listed audience token cost by 47.7%. These costs cover evaluation of the two documents and exclude writing D1.

| Condition and round | Programs attempted | Newly accepted | Input tokens | Output tokens | Model seconds | SQL execution seconds | Token cost |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original, initial | 217 | 80 | 1,285,179 | 60,175 | 378.9 | 183.6 | $0.4116 |
| Original, repair 1 | 137 | 52 | 978,148 | 43,622 | 259.0 | 113.4 | $0.3100 |
| Original, repair 2 | 85 | 27 | 618,052 | 35,725 | 179.0 | 69.0 | $0.2081 |
| D1, initial | 217 | 101 | 564,699 | 61,594 | 391.0 | 189.2 | $0.2336 |
| D1, repair 1 | 116 | 58 | 441,589 | 36,946 | 214.4 | 99.8 | $0.1658 |
| D1, repair 2 | 58 | 18 | 224,265 | 20,494 | 106.8 | 49.8 | $0.0868 |

The audit reconciled 830 provider receipts, including the Original R2 attempt for `RS_BandToDim`. That response reached the output limit. It used 7,900 input and 8,188 output tokens in 15.66 seconds and never reached SQL execution. Accordingly, the study has 830 measured model calls and 829 execution receipts. It has no additional abandoned or zero-call transport receipts in these two conditions. [Per-API and per-round ledger](recovery-2026-12-16-sedonadb/BASELINE_PER_API_ROUND.csv) · [Totals with source hashes](recovery-2026-12-16-sedonadb/BASELINE_COST_AND_TIME.json)

Both conditions started with 217 calls. Average input at R0 fell from 5,922 to 2,602 tokens per request under D1. The mean model call across all rounds took 1.86 seconds with Original and 1.82 seconds with D1. A smaller prompt lowered token cost here, while the measured time per initial model call was slightly longer with D1. The two-condition controller took 95 minutes end to end. Its elapsed time includes intervals outside the model and SQL timers. Study rates are $0.25 per million input tokens and $1.50 per million output tokens.

Based on the two documentation conditions, the six new conditions would use about 2,490 model calls and $4.25 in audience tokens. The launcher that verifies the treatment installations added 3.78 seconds per execution in a timed control. Including this overhead gives about **7 hours 22 minutes after admission**, plus time waiting for a shared model slot. The estimate assumes similar repair counts. [Timing control and calculation](recovery-2026-12-16-sedonadb/BASELINE_LAUNCHER_REPLAY.json)

## Which SQL targets account for the README difference?

Each comparison pairs the same 217 SQL targets. At R0, 42 passed only under D1 and 21 passed only under Original. After up to two repairs, D1 gained 34 and lost 16 relative to Original. Of the remaining targets, 143 passed under both documents and 24 passed under neither.

| SQL name prefix | Targets | Passed under both by R2 | Only Original passed | Only D1 passed | Neither passed | Net D1 change |
|---|---:|---:|---:|---:|---:|---:|
| RS (raster) | 68 | 18 | 5 | 28 | 17 | +23 |
| ST | 144 | 121 | 11 | 5 | 7 | −6 |
| S2 | 2 | 2 | 0 | 0 | 0 | 0 |
| SD | 3 | 2 | 0 | 1 | 0 | +1 |
| **All** | **217** | **143** | **16** | **34** | **24** | **+18** |

**A raster input that worked.** To test `RS_DimSize`, the Original program tried to open the image with `RS_FromGeoTiff` and `ST_ReadRaster`. Planning rejected an unavailable helper on each of the three attempts, before the program measured the raster. D1 named `RS_FromPath` as a way to obtain a raster. The audience used it on the provided fixture, then measured its dimensions and band 1. Its first attempt printed `x=10, y=10, band1_x=10`. A runtime hint inside `RS_DimSize` could not be emitted by the failed Original calls because planning stopped upstream.

**A formatting assertion that failed.** For `ST_AsText`, D1 illustrated a space between `POINT` and the opening parenthesis. Its audience required the exact string `POINT (10.5 20.5)`. SQL returned `POINT(10.5 20.5)`, with the expected coordinates. The audience repeated the whitespace-sensitive expectation in both repairs. Under Original the audience accepted the native spelling on its first attempt. This is a failure of the generated assertion. The trial provides no evidence that SedonaDB computed the wrong point.

These cases illustrate a gain and a regression. They were selected after inspecting the outcomes. The prefix totals use all targets, retain lowercase SQL spellings and match names case-insensitively for grouping. [Paired counts, example code lines, diagnostics and file fingerprints](recovery-2026-12-16-sedonadb/PAIRED_DOCUMENTATION.json)

## Source changes and controls

| Library version | Observation |
|---|---|
| Original, alias-only and hint-only | All 217 selected SQL names were present. Each build read the two supplied rasters at their independently checked widths of 514 and 10 pixels. |
| Alias-only | The SQL registry gained two names for the raster-bytes loader. The original name and both aliases each returned a raster 64 pixels wide on the same input. |
| Hint-only | Supplying a fill value with padding disabled triggered the embedded hint. Enabling padding or omitting the fill value returned one tile. The saved program still failed its separate assertion that expected four tiles. |

The registry and fixture checks also passed on the installation used for the original measurements. Score comparisons for the six new conditions require fresh audience programs. Each will use the same 217 targets and repair policy. The [source guide](recovery-2026-12-16-sedonadb/README.md) links the prompts, code, native controls and individual run folders. The [fixture receipts](recovery-2026-12-16-sedonadb/RUNTIME_FIXTURES.json) identify the inputs and the checked native installations.

Earlier build troubleshooting and the superseded run directories remain in the [dated engineering record](https://github.com/ZhuochengShang/AIDEAL/blob/ca3fe1c9aa83ba51c4e5bf5bd6ef10ebfa538786/evidence/SEDONADB_MATCHED_STUDY_PROGRESS.md).

The separate third-repair follow-up has an observed recovery on `RS_DimSize`. The audience using Original switched to the built-in 64 by 32 raster after three loader failures. The audience using the generated README had already passed on the supplied 10 by 10 raster at the first attempt. This example illustrates why native acceptance and success on a specified input answer different questions. [Saved programs, errors and outputs](recovery-2026-12-16-sedonadb/RS_DIMSIZE_THIRD_REPAIR.json)
