# Results reported in the paper

**[Open the complete experiment roadmap](library-results/EXPERIMENT_ROADMAP.md).**

**[Open the Excel-compatible results for each library](library-results/README.md).** Start with the by-round file for new and cumulative passes, the condition comparison for changes in percentage points, or the API attempt file for individual failures, tokens and times.

[Open the paper in Overleaf](https://www.overleaf.com/project/6994c3a9272624262d5bba44). This snapshot includes the compiled study tables, results discussion, repair analysis and conclusion. Table 3 shows the complete study sequence. Stage 1 compares five primary conditions and three paired ablations. Stage 2 applies the same eight conditions to the independent microbenchmark and puzzle bank. Stage 3 compares the generated README with the deep dive revision in fresh runs under README only and Combined, using separate development failures to produce the revision. Table 5 reports cumulative native acceptance by the second repair for each named condition. Table 9 separates the independent pilot from the pending full banks and revised README results. Table 6 pairs Original and generated documentation for each API bank. It gives initial and cumulative acceptance over the full bank, new passes over attempted repairs at each round, and mean input tokens, output tokens and seconds per scheduled API. Table 7 reports new passes from a separate third repair on the remaining checked failures. Table 8 gives independent task examples, and Table 9 compares available Original, generated and revised README task-bank results. [Third-repair measurements](../repair-depth-followup-2026-12-16/VERIFIED_PROGRESS.csv) · [Rebuild the repair table from the verified round CSV](render_repair_table.py).

[Download the 36 verified results](CURRENT_RESULT_SOURCES.csv). Each row identifies one completed library, language and condition. It includes the API count, cumulative passes at each round, and the study-relative path and SHA-256 digests for the completion record and its launch. The lab study root is `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical`. All 36 completion records reconcile with the selected targets and have zero pending provider or infrastructure outcomes. The separate third-repair launcher uses the [frozen 34-condition index](NATIVE_RESULT_SOURCES.csv) to select its original and generated README cohorts.

O uses original documentation. R uses the generated README. A adds aliases, H adds source-embedded hints, and combinations enable their named resources. The Table 5 footnote identifies RDPro comparisons with different repair policies. R0 is the initial program. R1 and R2 include earlier successes and up to one or two repairs, respectively.

| Documentation | Targets | Initial passes | After one repair | After two repairs |
|---|---:|---:|---:|---:|
| Original | 2,814 | 1,149 | 1,579 | 1,777 |
| Generated README | 2,814 | 1,176 | 1,591 | 1,786 |

Across both documents, the first repair added 845 passes (15.0 percentage points) and the second added 393 (7.0 points). With each bank weighted equally, the corresponding gains were 17.2 and 7.3 points. Second repairs still recovered 393 of 2,456 attempted programs (16.0%). A separate third repair follows the 2,061 checked failures. Four other nonpasses lacked a checked program eligible for repair. The [follow-up protocol](../repair-depth-followup-2026-12-16/README.md) specifies both denominators.

These runs check programs and assertions written by the audience model. [Runnable examples and independent task contracts](https://github.com/ZhuochengShang/AIDEAL/blob/e7afe97/evidence/independent_bank_candidates/2026-12-16-parallel/LIBRARY_EXAMPLES.md) show how a separate suite defines its expected outputs.

## Time and token use

The 36 completed configurations contain 30,966 attributed audience calls, 129,507,123 input tokens and 8,480,550 output tokens. Their recorded attempt times sum to 58.54 hours. At the study rates of $0.25 and $1.50 per million input and output tokens, respectively, these attempts account for $45.10. Imported attempts count toward the conditions that used them. Billing for additional retries, selectively rerun jobs and resource development requires separate records.

| Bank | Completed configurations | Audience calls | Input tokens | Output tokens | Recorded hours | Attributed cost |
|---|---:|---:|---:|---:|---:|---:|
| RDPro Java | 4 | 705 | 2,107,701 | 171,385 | 3.24 | $0.78 |
| RDPro Scala | 4 | 2,909 | 9,493,554 | 853,786 | 11.44 | $3.65 |
| SedonaDB | 2 | 830 | 4,111,932 | 258,556 | 0.68 | $1.42 |
| MDAnalysis | 6 | 18,476 | 87,227,867 | 5,010,678 | 29.33 | $29.32 |
| tslearn | 4 | 2,290 | 10,420,919 | 699,552 | 7.90 | $3.65 |
| mir_eval | 8 | 2,001 | 5,651,645 | 542,559 | 2.37 | $2.23 |
| Thumbnailator | 8 | 3,755 | 10,493,505 | 944,034 | 3.58 | $4.04 |

[Per-round timing, tokens and failure categories for every completed condition](ROUND_RESOURCES.csv) · [Reproduce the totals or inspect an individual API with the --api option](summarize_round_resources.py). The accompanying paper table compares only Original and D1 to keep the workloads comparable across libraries.

The newly completed MDAnalysis alias-only run accepted 619 programs initially, 831 after one repair and 943 after two, out of 1,514. Compared with Original, 86 targets gained a pass and 72 lost one, giving 14 more final passes. This outcome difference does not by itself establish alias use. Its 3,092 attempts account for 4.82 recorded hours and $5.92 in model tokens. All 37,128 evidence bindings passed verification, and the successor with aliases and hints had started.

The MDAnalysis generated README plus aliases run accepted 634 programs on the first try, 839 after one repair and 946 after two. Only one target received an alias description. Both accepted programs for that target imported the original function. All 65 newly accepted and 72 newly unsuccessful targets had matching recorded initial prompts across the two runs. [Paired prompt and executable program audit](MDANALYSIS_ALIAS_EXPOSURE.json)

## Which APIs changed outcome?

We paired every Original trial with the D1 trial for the same API and counted whether each had passed by the second repair. Of 2,814 pairs, 1,498 passed under both documents and 749 passed under neither. Among the other 567 pairs, 288 passed only with D1 and 279 passed only with Original. These are observed differences from one trial under each document. Repeating the trials would help distinguish reproducible effects from variation in model output.

| Library | Only D1 passed | Only Original passed | Net D1 change |
|---|---:|---:|---:|
| RDPro Java | 2 | 14 | −12 |
| RDPro Scala | 14 | 26 | −12 |
| SedonaDB | 34 | 16 | +18 |
| MDAnalysis | 183 | 159 | +24 |
| tslearn | 24 | 27 | −3 |
| mir_eval | 9 | 10 | −1 |
| Thumbnailator | 22 | 27 | −5 |
| **All banks** | **288** | **279** | **+9** |

[Download all three rounds, including both-pass and neither-pass counts](PAIRED_DOCUMENTATION_OUTCOMES.csv). [Reproduce the comparison from the 14 completed runs](compare_documentation_outcomes.py).

## What the comparison measures

Each target contributes one Gemini 3.1 Flash-Lite trial per condition. The model writes both the program and its assertion. The native runner checks target use and execution. An independent microbenchmark supplies an input and checks the output against a separately specified answer. The only reported independent audience pilot covers two Thumbnailator tasks. The current candidate counts and controls appear under cluster progress below.

| Library or language | Selected APIs | Original, after two repairs | Generated README, after two repairs | Difference in accepted targets |
|---|---:|---:|---:|---:|
| RDPro Java | 69 | 37 | 25 | −12 |
| RDPro Scala | 261 | 50 | 38 | −12 |
| SedonaDB | 217 | 159 | 177 | +18 |
| MDAnalysis | 1,514 | 929 | 953 | +24 |
| tslearn | 354 | 293 | 290 | −3 |
| mir_eval | 178 | 157 | 156 | −1 |
| Thumbnailator | 221 | 152 | 147 | −5 |

Across the 2,814 targets, program repair recovered 628 initially unsuccessful programs with Original and 610 with D1. The document comparison depends on the library and on the round. In mir_eval, the initial seven-program D1 advantage vanished as the Original programs recovered more often. The final difference across all banks was nine programs in favor of D1.

The SedonaDB traces show both mechanisms. A documented raster loader helped the agent reach its target on the first attempt. A whitespace assumption in another generated example caused the agent to reject the correct geometry. A separate Original test followed the documented behavior for a line passed to ST_Y, yet the pinned library raised an exception. Each case identifies a concrete source of failure. None alone explains every difference in a bank. [Matched SQL counts and traces](../recovery-2026-12-16-sedonadb/PAIRED_DOCUMENTATION.json) · [Original diagnostic replay](../recovery-2026-12-16-sedonadb/ORIGINAL_TRIGGER_REPLAY.json)

For aliases and hints, the native treatment table indicates which repair policies match. In Thumbnailator, no completed hint condition emitted the added message. In mir_eval, the message about matching interval and pitch counts was observed, and two treatment combinations recovered that case where their paired baselines failed. Both observations matter when interpreting differences from a single trial per target. [Full condition table](tables/completed_single_factor.tex) · [Code, public inputs, expected outputs, puzzles and treatment examples for all six libraries](https://github.com/ZhuochengShang/AIDEAL/blob/e7afe97/evidence/independent_bank_candidates/2026-12-16-parallel/LIBRARY_EXAMPLES.md)

Pairing each target across conditions shows how gains and losses offset each other. The counts below are cumulative through R2. Each pair uses the same documentation and differs in whether one resource is enabled.

| Comparison | Passed only with the resource | Passed only without it | Net change | What the recorded runs show |
|---|---:|---:|---:|---|
| Thumbnailator, add hints to Original | 10 | 8 | +2 | No embedded hint appeared in any of the four hint-enabled conditions. |
| MDAnalysis, add hints to D1 | 81 | 74 | +7 | The hint appeared twice. Both corresponding D1 trials recovered in the same rounds. |
| tslearn, add aliases to D1 | 9 | 9 | 0 | Eighteen targets changed outcome even though the totals were identical. |
| mir_eval, add aliases to Original | 7 | 4 | +3 | More targets gained a pass than lost one in this run. These paired counts do not measure alias use. |

[Download the 26 available single-factor comparisons at all three rounds](PAIRED_TREATMENT_OUTCOMES.csv). Run the linked comparison script with `--treatments` to reproduce the file. Four RDPro comparisons carry a different-repair-policy flag. All rows report one trial per target and condition.

The completed RDPro Scala run with D1 and aliases accepted 14 programs initially, 33 after the first repair and 40 after the second, out of 261. Its repair policy differs from that of the D1-only baseline. Table 5 marks this result with a dagger.

On SedonaDB, the same missing loader name appeared in 58 of 217 initial programs with Original and 21 with D1. In 57 and 17 of those programs, respectively, every visible call also used an unavailable inner function. For the remaining five, replaying the loader expression under its canonical name revealed an argument mismatch. Supplying raster bytes to the canonical loader returned the expected width of 10 on the recorded fixture. The proposed padding hint's exact error appeared once with Original and never with D1 across all rounds. The proposed aliases and hint came from Original failures on this bank. Fresh audience comparisons are pending. [Verified argument types and unavailable functions](../recovery-2026-12-16-sedonadb/BASELINE_LOADER_ARGUMENTS.json) · [Exact error counts](../recovery-2026-12-16-sedonadb/BASELINE_TREATMENT_OPPORTUNITIES.json) · [Fixture control](../recovery-2026-12-16-sedonadb/RASTER_LOADER_CONTROLS.json)

## Cluster progress at 11:47 a.m. Pacific on December 16

The table below records the December 16 snapshot. The [SedonaDB study guide](../recovery-2026-12-16-sedonadb/README.md) identifies the eight source branches prepared on December 16, links the measured baselines, and lists the live build checks and audience result paths.

| Library | Completed configurations out of eight per bank | Current work |
|---|---|---|
| RDPro | Java 4/8 and Scala 4/8 | Both alias and D1 plus alias comparisons finished. Neither bank has an admitted embedded hint. |
| SedonaDB | 2/8 | All four source versions were staged. All four native builds passed admission. The alias-only audience is running. Five other frozen conditions follow. |
| MDAnalysis | 6/8 | Aliases with original documentation completed at 943/1,514 after two repairs. Original plus aliases and hints has started. The generated README plus aliases and hints comparison remains active. |
| tslearn | 4/8 | The proposed hint failed validation. The four configurations requiring a hint remain unavailable. |
| mir_eval | 8/8 | All native configurations complete. |
| Thumbnailator | 8/8 | All native configurations complete. |

The 36 complete configurations cover 15,446 API/condition runs. Partial jobs are excluded from the percentages. The native ablation, independent task bank and later revised README (D2) are separate parts of the study. D2 has no fresh six-library comparison to report.

The independent candidate bank has 17 microbenchmarks for 16 distinct API targets and six puzzles. Four SedonaDB cases passed 24 additional controls in 11.79 seconds on two workers. They await review. [Public task definitions and control receipts](https://github.com/ZhuochengShang/AIDEAL/blob/2df5a13/evidence/independent_bank_candidates/2026-12-16-parallel/sedonadb/FOUR_GEOMETRY_CASES.json)
