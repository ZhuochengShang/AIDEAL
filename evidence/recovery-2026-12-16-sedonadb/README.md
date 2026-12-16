# SedonaDB native alias and hint study

This study asks whether the same audience model can use more of SedonaDB 0.5.0's 217 selected SQL functions when it receives a generated README, two SQL aliases, or an error hint from a native exception. Each condition gives the audience one initial attempt per target and up to two repairs after a checked failure. The program must call and materialize its requested target and pass its own checks. A separate independent task can test an expected output.

## Results and source branches

All four library builds passed the shared admission checks. The rebuilt baseline matched the original installation. Both alias-enabled builds exposed two additional SQL names. Both hint-enabled builds emitted the padding guidance at the specified native exception. All four builds registered the 217 selected SQL targets and passed eight operator checks. All six fresh conditions are frozen. The alias-only audience started on December 16. The other five conditions follow in the same cluster queue. The first launcher stopped before generation because it expected a two-field file receipt and encountered an optional byte count. The corrected launcher verifies both the checksum and any recorded byte count, and uses the admitted installations. [Admission receipt](ADMITTED_RUNTIMES.json) · [Fixture checks](RUNTIME_FIXTURES.json) · [Continuation](resume_after_admission.py)

The first completed alias-only chain tested `RS_AsGeoTiff`. Its three programs tried the unregistered loaders `ST_ReadRaster`, `RS_ReadRaster` and `RS_ReadGeoTiff`, respectively. SQL rejected each name before the program could test its output. These were three completed model calls and native executions. [Exact request, response, diagnostic and token receipts](FIRST_LIVE_ALIAS_CHAIN.json)

Empty measurement cells mean pending. Each column of pass counts is cumulative over the same 217 targets.

| Study branch suffix | Documentation | Library change | First try | By repair 1 | By repair 2 |
|---|---|---|---:|---:|---:|
| [original](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/original) | Original | None | 80 | 132 | 159 |
| [readme-only](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/readme-only) | Generated | None | 101 | 159 | 177 |
| [alias-only](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/alias-only) | Original | Two aliases | — | — | — |
| [error-hints-only](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/error-hints-only) | Original | Embedded hint | — | — | — |
| [readme-alias](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/readme-alias) | Generated | Two aliases | — | — | — |
| [readme-error-hints](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/readme-error-hints) | Generated | Embedded hint | — | — | — |
| [alias-error-hints](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/alias-error-hints) | Original | Both | — | — | — |
| [combined](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/combined) | Generated | Both | — | — | — |

In the baselines the generated README raised final acceptance from 73.3% to 81.6%. Matched outcomes show that 34 targets passed only with the generated README and 16 only with the original. This is one trial per target and document. [Target comparisons](PAIRED_DOCUMENTATION.json) · [Per-API, per-round outcomes and resources](BASELINE_PER_API_ROUND.csv)

| Measured work | Model calls | Input tokens | Output tokens | Model request time | Cost at study rates |
|---|---:|---:|---:|---:|---:|
| Original, including repairs | 439 | 2,881,379 | 139,522 | 816.9 s | $0.9296 |
| Generated README, including repairs | 391 | 1,230,553 | 119,034 | 712.3 s | $0.4862 |
| Alias and hint authoring, including rejected proposals | 5 | 29,642 | 1,812 | 19.9 s | $0.0101 |

The two baseline audiences ran sequentially in 95.0 minutes including evaluation overhead. Three more conditions use each document. At the same rate of model use, their audiences would cost about $4.25. [Audience usage receipts](BASELINE_COST_AND_TIME.json) · [Authoring usage receipts](TREATMENT_DEVELOPMENT.json)

A timing control replayed the same saved `ST_Area` program against both the original installation and a separately compiled baseline wheel. Both returned 1.0 for a unit square in all three trials and both rejected an expected area of 2.0. Median execution time was 0.93 s on the original installation and 4.71 s with the treatment launcher. The launcher verifies about 251 MB of installed files three times per execution. Three separate measurements of one scan each took 1.24–1.25 s. This overhead matters when comparing time across the original and treatment runs. [Inputs, timing samples and diagnostics](BASELINE_LAUNCHER_REPLAY.json)

For scheduling, tripling the two baseline runs gives 4 h 45 min and 2,487 native executions. If the additional 3.78 s observed for this query applies to each execution, the six audiences would take **about 7 h 22 min after admission**. Compilation, validation and the shared model queue add time. The timing sample covers one query and the treatment conditions can change the number of repairs.

## What the source changes do

- **Aliases.** The two new names, `rs_fromgeotiff` and `st_fromgeoraster`, resolve to `RS_FromGDALRaster`. The original function expects raster bytes. A caller that supplies a file path can still fail. Under Original, 58 of 217 initial programs reported the unrecognized name `rs_fromgeotiff`. Under the generated README, 21 did. Those counts measure opportunities for an alias. [Recorded audience instructions](ALIAS_AUDIENCE_PREVIEW.json) · [Matched failures](BASELINE_TREATMENT_OPPORTUNITIES.json)
- **Would fixing the name alone rescue these programs?** In 57 of the 58 Original programs and 17 of the 21 generated README programs, every visible call to `RS_FromGeoTiff` nested another unavailable SQL function. For the remaining five, changing only the outer name in the saved expression exposed an incompatible argument in every case. One supplied a geometry, two supplied a geometry plus a path, one supplied an existing raster, and one supplied a text path. One additional Original program used `ST_FromGeoRaster` with the unavailable `ST_Read` helper. The checks used the original SQL installation and zero model calls. Fresh audience runs measure whether programs or repairs change when the resources are installed. [Program hashes, native planner probes and five expression replays](BASELINE_LOADER_ARGUMENTS.json)
- **Which tasks see the alias description?** The runner adds both names to the prompt for the `RS_FromGDALRaster` target. Every task using the alias-enabled library can call the names. All 58 Original failures and all 21 generated-README failures above occurred while the audience was testing another target and used the missing loader as a helper.
- **What proves alias use?** The study keeps the original program template, `inputs/api_test_scaffold.py` (SHA-256 `d320b62cc235b9f35687c67129ed6e8a10053fd8fc4e574b44d0e16041e22989`). It calls `_tracked_connection.verify()` and prints `__DONE__`. The check accepts a materialized call to the requested function or one of its registered aliases. This template omits the newer per-name output. Consequently, a passing audience program establishes target use but leaves the choice of name open. A saved program can show that the audience wrote an alias. A replay tracing the SQL call and its result would establish that it executed, including when the alias served as a helper.
- **Embedded hint.** `RS_Tile` rejects a fill value when padding is disabled. The treatment appends guidance to the existing Rust exception. The two repairs are to enable padding or omit the fill value. Seven direct SQL checks covered both forms of the call, both repairs, and a failure using unsupported named SQL arguments. The exact padding error occurred once in the Original baseline and zero times under the generated README. [Source diff](CANDIDATE_SOURCE.patch) · [SQL examples and outputs](TILE_HINT_SQL_EXAMPLES.json)
- **What counts as validation.** The build produces a separate wheel and installation for Original, aliases, hint, and both. Runtime controls compare output and errors across the relevant versions. A completed audience run additionally needs the frozen 217 targets and their terminal results. The CSV report separates authoring from audience costs and records the number of new passes at each round.

The alias controls also ran on the measured installation and an independent rebuild of Original. Both rejected the two proposed names, accepted the canonical call, rejected its invalid arguments, and returned identical results for the unrelated raster query. For a negative hint control, the validator received the proposed Rust source while both roles loaded the same unmodified binary. Across eight executions it rejected the hint because the original trigger emitted no guidance. The corrected program, valid use and unrelated failure met their paired checks. These development runs used zero model calls. [Control outputs, timings and evidence hashes](OFFLINE_SQL_CONTROL_CHECKS.json)

The hint-only build passed all four paired development checks across eight executions. The original build emitted the padding error. The hint build appended both remedies to that error. Corrected and valid programs returned the same results on both builds. An invalid tile width still produced the same separate error. Replaying the saved audience program also produced the full guidance. On the hint-only build, the two proposed alias names remained unavailable. On the alias-only build, the padding failure retained its original message. [Paired hint controls](HINT_BINARY_CONTROLS.json) · [Saved program on the hint build](SAVED_PROGRAMS_HINT.json) · [Hint-only alias tests](AUDIENCE_ALIAS_CREDIT_HINT.json) · [Alias-only hint tests](ALIAS_HINT_NEGATIVE_CONTROL.json)

The fixture check opens the two raster files named in the measured configuration. On the measured installation and all four newly built versions, SQL returned widths of 514 for `cea.tif` and 10 for `test4.tiff`, matching an independent raster reader. Each version registered all 217 selected SQL names and passed the same eight operator checks. Both alias-enabled builds added exactly two scalar names. The hint-only build had the same registry as Original. [Installation and fixture receipts](RUNTIME_FIXTURES.json) · [Reproduce the check](check_runtime_fixtures.py)

## Inspect the source without disturbing a run

The native builder runs in the [original pinned release](https://github.com/ZhuochengShang/AIDEAL/tree/b9c2428c533cb63af3f7e6df7834c77d9957e1a5/scripts/sedonadb). Start a code review with the [current validator release](https://github.com/ZhuochengShang/AIDEAL/tree/6176ed040f7b13f4de1c775c105f4c4eb952f835/scripts/sedonadb). It adds post-build recovery and recognizes each variant’s isolated compiler directories. The Mac copy is `AIDEAL_WORKSPACE/01_Runtime/SedonaDB_0.5.0_validation_6176ed0/`. Its 189 files match the deployment in `/home/zshan011/apps/aideal/releases/2026-12-16-sedonadb-validation-6176ed0/` and the corresponding published Git files. The full Mac test suite passed 901 tests and 455 subtests in 230.85 seconds. The SedonaDB subset passed 97 tests and 18 subtests. On the deployed cluster release, all 14 packaged build and handoff tests passed. The runtime packages, cluster plan and live outputs have separate evidence paths.

Start with `run_treatment_admission.py` to see where native aliases and embedded hints are checked. Open `run_treatment_evaluation_controller.py` to follow a condition from its frozen inputs through the audience run. Both files are in `scripts/sedonadb/`. To check the installation on the Mac without a model call, run:

```sh
cd /Users/clockorangezoe/Documents/phd_projects/code/geoAI/AIDEAL_WORKSPACE/01_Runtime/SedonaDB_0.5.0_validation_6176ed0
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=.:vendor/aideal_engine/src \
  /Users/clockorangezoe/miniconda3/envs/geo_llm_spark/bin/python -m pytest -q -p no:cacheprovider tests/test_sedona_treatment_build.py
```

For the per-API loop, open [the shared repair runner](https://github.com/ZhuochengShang/AIDEAL/blob/f8b84e25b0da368238c4cfe4a10cd58a7c81977d/experiments/2026-11-17-latest-stable-canonical/operator/ablation/2026-11-18/repair-protocol/matched_alias_repairs_v3.py#L244). Its `prompt_context` function selects prompt additions, `run_chain` handles the three attempts and `run` supplies the per-target alias descriptions. The freeze step copies this runner, the SedonaDB adapter and the [feedback selector](https://github.com/ZhuochengShang/AIDEAL/blob/f8b84e25b0da368238c4cfe4a10cd58a7c81977d/experiments/2026-11-17-latest-stable-canonical/operator/ablation/2026-11-18/repair-protocol/repair_context.py#L387) into the lab package's `operator/` folder.

For local inspection these three matching files are also together under `AIDEAL_WORKSPACE/03_Experiments/2026-11-17-latest-stable-canonical/review/recovery-2026-12-16-sedonadb/operator/`. From that directory, `python3 matched_treatment_repairs.py --help` imports the SedonaDB adapter and the exact shared loop without a provider call. Their corresponding lab review folder is `review_snapshot/review/recovery-2026-12-16-sedonadb/operator/`. A measured run uses the frozen cluster plan, fixtures and verified native builds.

All eight refs on the Mac and the lab start with `study/2026-12-16-gemini-3.1-flash-lite/`. All eight GitHub branches match the corresponding Mac and cluster commits, including both versions with aliases and the embedded hint together. [Every source commit and tree](SOURCE_BRANCHES.json) · [Comparison with the staged native source](SOURCE_TREE_COMPARISON.json)

On the Mac the existing library clone is at `/Users/clockorangezoe/Documents/phd_projects/code/geoAI/AIDEAL_workflow/.local/library_publications/sedonadb`. To inspect the changes without switching any checkout:

```sh
cd /Users/clockorangezoe/Documents/phd_projects/code/geoAI/AIDEAL_workflow/.local/library_publications/sedonadb
study=study/2026-12-16-gemini-3.1-flash-lite
git diff "$study/original" "$study/alias-only" -- rust/sedona-raster-gdal/src/rs_from_gdal_raster.rs
git diff "$study/original" "$study/error-hints-only" -- rust/sedona-raster-gdal/src/rs_tile.rs
git diff --name-status "$study/alias-error-hints" "$study/combined"
```

The last comparison changes only `docs/LLM_readme.md`. On the lab, use the shared Git repository directly for the same inspection:

```sh
ssh lab
study=study/2026-12-16-gemini-3.1-flash-lite
repo=/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/source-branches/sedonadb.git
git --git-dir="$repo" branch --list "$study/*"
git --git-dir="$repo" diff --stat "$study/original" "$study/combined"
```

The experiment runs on its own source checkouts. The public Original snapshot matches the entire upstream source tree at `751453f04cd6e09842adf3073b2b3dac7d1777bc`, including four submodule pins. The source commit and the upstream commit have different history.

## What a corrected call changes in a saved program

The original audience already found one of the two proposed remedies for `RS_Tile`. On its first repair, Gemini read the ordinary padding error and removed the fill value. The call then returned one tile, and the program failed its assertion that there should be four. Its second repair switched to a file and failed on the missing raster loader. With the generated README, the first two attempts failed on that loader. The second repair switched to `RS_Example()`, returned four tiles and passed after checking that the first measured 32 by 16 pixels. Neither trajectory received an embedded hint. These histories give the hint condition a specific comparison. We can check whether the audience clears the padding error and whether its whole program passes. [Six recorded attempts and their evidence files](RS_TILE_BASELINE_REPAIRS.json)

On the rebuilt baseline, five saved first attempts reproduced their original exit status, output and terminal diagnostic. In the original `RS_Tile` program, supplying a fill value with padding disabled raised the native exception. We replayed two manual edits from the proposed hint. Enabling padding and omitting the fill value each let the SQL call return one tile. Both programs then failed their separate assertion, `Expected 4 tiles, got 1`. Correcting the expected count exposed a further error when the program tried to access an `x` field. Clearing the observed exception alone therefore did not make this program pass. The controls used zero model calls. [Saved programs, edits and results](SAVED_PROGRAMS_BASELINE.json) · [Replay script](replay_saved_programs.py)

The frozen audience scaffold awards credit only after a query calls and materializes the requested operation. On the rebuilt baseline, the canonical raster loader returned width 64. Both proposed names raised the expected unknown-function error. A fourth query returned 64 and printed the expected witness while mentioning the two aliases in a string and a comment. The evaluator correctly rejected it for missing the requested operation. On the alias build, the evaluator accepted the canonical loader and each alias. It again rejected the text-only query. [Alias build checks](AUDIENCE_ALIAS_CREDIT_ALIAS.json) The scaffold’s completion marker records successful target verification. Identifying which spelling a program used requires the program and its execution evidence. [Four baseline checks](AUDIENCE_ALIAS_CREDIT_BASELINE.json) · [Run the audience-scaffold checks](check_audience_alias_credit.py)

Replaying five saved programs on the alias build produced the same two passes and three failures as Original. In the `RS_DimSize` failure, registering `RS_FromGeoTiff` changed the engine diagnostic to the next missing function, `ST_ReadRaster`, inside the loader argument. That program still failed before checking the raster dimensions. The audience will write fresh programs in the comparison. [Matched replay results](SAVED_PROGRAMS_ALIAS.json)

## Find the live results on the lab

The study runs under `review_snapshot/operator/sedonadb-treatments-matched-r0-2026-12-16/native-caller-screen/` on the lab. The original native builder writes to `isolated-wheel-builds/`. The [post-build driver](resume_built_wheels.py) uses a separate `validated-isolated-wheels/` directory. It reuses the compiled wheels after checking the completed build record. The new validator checks the separate Cargo directories recorded by the builder, verifies both releases' Python helper bytes, and runs the alias and hint controls. The fresh audience uses the corrected release in `/home/zshan011/apps/aideal/releases/2026-12-16-sedonadb-receipt-sizes/` and writes under `admitted-treatment-evaluation/`. Its matching Mac copy is `AIDEAL_WORKSPACE/01_Runtime/SedonaDB_0.5.0_receipt_sizes_2026-12-16/`. All 32 packaged SedonaDB tests passed on this release.

| What to inspect | Path under `native-caller-screen/` |
|---|---|
| Build, install and preflight for each native version | `isolated-wheel-builds/admission/build/` |
| Fresh evaluation plan and prior admission | `admitted-treatment-evaluation/evaluation-plan.json` and `admitted-treatment-evaluation/HANDOFF.json` |
| SQL controls and admission decision | `validated-isolated-wheels/admission/validation/` and `admission/COMPLETE.json` |
| Rebuilt baseline comparison | `validated-isolated-wheels/BASELINE_COMPARISON.json` |
| Audience progress | `admitted-treatment-evaluation/evaluation-controller/STATE.json` |
| Prompt, program, error and repairs | `admitted-treatment-evaluation/evaluation-results/<condition>/apis/<task>/round_*/` |
| Completed scores, tokens and time | `admitted-treatment-evaluation/final-report/condition_rounds.csv` |
| Failure of the post-build driver | `validated-isolated-wheels/STOPPED.json` |

The hint analysis follows the error from the engine to the next repair request. For each condition it counts native exceptions carrying the exact installed message, subsequent attempts that received it, and passes on those attempts. A message emitted on the last repair has no subsequent attempt. A quoted copy in a later diagnostic receives its own count. The audit found zero instances of the installed guidance in the two documentation baselines across 830 requests and 829 native executions. The ordinary padding error did reach the original audience once. The [audit](audit_treatment_hint_delivery.py) reads finished run evidence and makes zero model calls. Its output is `admitted-treatment-evaluation/hint-delivery/hint_delivery.csv` and a JSON file identifying each observed event.

The separate third-repair follow-up continues from checked failures in the two documentation conditions. One completed example shows what native recovery can mean. With Original documentation, the first three programs for `RS_DimSize` failed while loading a raster. The third repair switched to `RS_Example()`, observed dimensions of 64 by 32, and verified that the raster and its first band had equal widths. The generated README program had passed on the first try using the supplied 10 by 10 file. The two programs passed their own assertions on different inputs. This follow-up adds one observed Original recovery and used 7,670 input tokens and 436 output tokens for that repair. [Five recorded attempts](RS_DIMSIZE_THIRD_REPAIR.json) · [Separate study design and totals](../repair-depth-followup-2026-12-16/README.md)
