# Experiment results by library

[Whole experiment plan and progress](EXPERIMENT_ROADMAP.md) · [Verified case explanations and execution evidence](../EXACT_CASE_AUDIT.json)

Open **By round** first. Each row shows one initial attempt or repair across the API bank. Filter by documentation and source changes to compare conditions. All CSV files open in Excel.

[December 16 progress and finish estimates](progress-2026-12-16.md) · [Time, passes, calls and tokens by round](round-timing-2026-12-16.csv)

## Where are the test bank and revised README results?

| Study stage | What to open | Status on December 16 |
|---|---|---|
| Main API evaluation | Per-library attempts and comparisons below | Eight conditions per bank compare the original and generated README, with and without aliases and embedded hints. The audience writes its own program and checks. |
| Independent microbenchmarks and puzzles | [API assignments and microbenchmark coverage](https://github.com/ZhuochengShang/AIDEAL/tree/e7afe97/evidence/independent_bank_candidates/2026-12-16-parallel) · [Task examples and puzzle links for all six libraries](https://github.com/ZhuochengShang/AIDEAL/blob/e7afe97/evidence/independent_bank_candidates/2026-12-16-parallel/LIBRARY_EXAMPLES.md) | The assignments list 2,814 API targets. There are 17 checked microbenchmark candidates for 16 distinct APIs and six puzzle candidates. Task controls check the reference answer and reject deliberately wrong solutions. |
| Independent audience pilot | [Thumbnailator results](https://github.com/ZhuochengShang/AIDEAL/blob/e7afe97/evidence/puzzle_d2_readiness/thumbnailator_v4/RESULT_SUMMARY.json) | One microbenchmark and one puzzle ran under each of the original and generated README versions. All four trials passed on the initial attempt. |
| README revision and fresh evaluation | [Paper protocol](https://github.com/ZhuochengShang/AIDEAL/blob/e7afe97/evidence/paper-results-2026-12-16/experiment.tex#L38) · [Development and held-out bank requirements](https://github.com/ZhuochengShang/AIDEAL/blob/e7afe97/evidence/d2_split_readiness/2026-12-03/README.md) | Pending for all six libraries. The author uses a separate development set to revise the generated README after up to two program repairs. A fresh audience then evaluates the frozen revised document on held-out tasks. |

For the README follow-up, keep the library source fixed within each comparison. Compare the first generated README (D1) with the revised README (D2) on unchanged source, then compare those same documents on source with both aliases and embedded hints. Report microbenchmarks and puzzles separately at the initial attempt and after up to two repairs. The older December 3 design also listed two possible follow-ups with only an alias or only a hint. The December 16 paper specifies the two comparisons above.

## What failed and what recovered?

The [failure and recovery breakdown](failure-recovery.csv) groups initially unsuccessful API trials by their first recorded failure category. Filter by library, documentation, aliases and hints. The three outcome columns count trials that first passed on repair one, first passed on repair two, or finished without a pass. Their sum equals the initial nonpasses in that row. All 36 completed conditions reconcile with the condition totals below. The attempt files identify individual APIs. A category such as `compile` identifies where the program failed. A detailed diagnosis comes from its saved program and diagnostic. Some categories remain `unknown`. Counts in a hint-enabled or alias-enabled condition include trials that never encountered that resource.

For example, in the generated README plus embedded hint condition on `mir_eval.transcription.validate`, the initial program passed different numbers of note intervals and pitches. The library emitted `[AIDEAL fix:interval_pitch_length_match]` with guidance to supply one pitch per interval. The first repair trimmed the arrays to matching lengths. This reached a second check and raised `ValueError: Reference contains at least one non-positive pitch value`. The second repair removed nonpositive pitches and the corresponding intervals together. The program then passed. With the generated README alone, this API still failed after two repairs. This is one native trial in each condition. [Per-attempt outcomes](attempts/mir_eval.csv)

On MDAnalysis the alias `calculate_range_length` appeared in the request, but the generated program called the original `range_length`. Both versions passed immediately. The [saved imports and calls](../MDANALYSIS_ALIAS_EXPOSURE.json) tie that conclusion to the executed programs. The [independent task examples](../../independent_bank_candidates/2026-12-16-parallel/LIBRARY_EXAMPLES.md) document a different measurement in which the task supplies the expected answer.

| Library | By round | All conditions and costs | Individual API attempts |
|---|---|---|---|
| RDPro (Java and Scala) | [By round](by-round/rdpro.csv) | [Conditions](comparisons/rdpro.csv) | [Attempts](attempts/rdpro.csv) |
| SedonaDB | [By round](by-round/sedonadb.csv) | [Conditions](comparisons/sedonadb.csv) | [Attempts](attempts/sedonadb.csv) |
| MDAnalysis | [By round](by-round/mdanalysis.csv) | [Conditions](comparisons/mdanalysis.csv) | [Attempts](attempts/mdanalysis.csv) |
| tslearn | [By round](by-round/tslearn.csv) | [Conditions](comparisons/tslearn.csv) | [Attempts](attempts/tslearn.csv) |
| mir_eval | [By round](by-round/mir_eval.csv) | [Conditions](comparisons/mir_eval.csv) | [Attempts](attempts/mir_eval.csv) |
| Thumbnailator | [By round](by-round/thumbnailator.csv) | [Conditions](comparisons/thumbnailator.csv) | [Attempts](attempts/thumbnailator.csv) |

**New passes** counts programs first accepted at this attempt. **Total passed so far** also includes earlier successes. For SedonaDB with original documentation, 137 programs reached their first repair and 52 passed. That gives a 38.0% success rate among the repairs attempted. It also raises cumulative acceptance from 80 to 132 out of all 217 targets. The second repair added 27, giving 159 accepted programs.

The **Conditions** file includes each planned setting. An empty measurement means the condition has no verified result or the comparison uses different repair policies. A measured zero is written as 0. Comparison columns show percentage-point changes at the same attempt. Adding aliases or hints is compared with the same documentation alone. Changing the documentation alone is compared with original documentation alone. For the RDPro alias runs, only the initial attempt supports a comparison with the documentation baseline.

To see gains and losses that cancel out in a net change, filter the [paired documentation results](../PAIRED_DOCUMENTATION_OUTCOMES.csv) or [paired source changes](../PAIRED_TREATMENT_OUTCOMES.csv) by bank and attempt. The [key to the recorded condition IDs](../README.md) gives their names. The **Attempts** file lets you look up the API, outcome, failure category, tokens and recorded time for an individual round. One API contributes multiple rows when it required repairs.

## What the paper measures

The [shared repair comparison](shared-repairs.csv) counts the exact APIs that reached a given retry under both documents. For SedonaDB, 38 APIs reached the second repair in both runs. Original recovered 7, and the generated README recovered 11. Four recovered under both documents. Across the full second-repair cohorts, Original recovered 27 of 85 and the generated README recovered 18 of 58. Thus the larger total under Original reflects which programs were left to repair. Each document produced its own earlier program and diagnostic, even for a shared API.

The eight main conditions pair original or generated documentation with four source settings. Those settings are unchanged source, aliases only, embedded hints only, and both. For every condition, the initial attempt, first repair and second repair use the same document and source. A pass ends that trial. The logs use R0, R1 and R2 for these attempts.

The main API files measure native acceptance of an audience-written program and its assertions. Each condition contributes one trial per target.

## Reproduce the CSVs

Run these commands from the report directory on a machine with the verified completion files. Use a new output directory to keep this snapshot.

```sh
study=/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical
cd "$study/review_snapshot/review/paper-results-2026-12-16"
python3 export_library_results.py --study "$study" --output "$PWD/library-results-rebuilt"
```

For a later snapshot, pass its verified source list with `--manifest /path/to/NATIVE_RESULT_SOURCES.csv`. The exporter checks each completion digest, the API identities and all three cumulative pass counts. It reads saved records without calling the model. Token cost uses the study rates of USD 0.25 per million input tokens and USD 1.50 per million output tokens. Recorded work sums attempt times and includes overlapping jobs.
