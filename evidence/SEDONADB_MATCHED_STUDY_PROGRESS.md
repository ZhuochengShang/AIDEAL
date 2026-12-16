# SedonaDB experiment

**December 16 update.** [Open the spreadsheet for each program round](paper-results-2026-12-16/library-results/by-round/sedonadb.csv). Two SQL aliases name the same canonical loader. We corrected the audience instructions so a program targeting that loader can see both names. No audience call for the six new conditions had run before the handoff. The existing baseline build continues and the replacement controller waits for the paired runtime checks. [Operator script](recovery-2026-12-16-sedonadb/run_complete_alias_interfaces.py) · [Handoff receipt](recovery-2026-12-16-sedonadb/AUDIENCE_HANDOFF.json)

Status at **December 15, 2026, 11:52 p.m. Pacific**. The 217-target SQL bank has completed the Original and generated README (D1) comparisons with Gemini 3.1 Flash-Lite. In each condition the audience wrote a SQL example and a check. It could revise a failing program twice. The score counts programs accepted by the native runner.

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

If each of the six follow-ups repeats the average behavior and scheduling of the two completed conditions, the audience phase would take about 4 hours 45 minutes, 2,490 model calls and $4.25 at study rates. This scenario starts after admission. Build time, treatment generation, queueing and validation can change the calendar finish date.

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

## Aliases and embedded hints

The six follow-ups compare Original and D1 with aliases, hints, or both. All six audience scores remain pending. The lab is building the two proposed aliases and one source hint for paired execution checks. Two MDAnalysis audience evaluations are running concurrently.

### Inspect the two proposed source edits

The loader change registers two names with SedonaDB's existing SQL function. The tile change adds one sentence to the existing error inside `explode_raster_tiles`. The combined source differs from Original on exactly those two lines. [Exact proposed Rust changes](recovery-2026-12-16-sedonadb/CANDIDATE_SOURCE.patch)

The repair guidance offers two options when a tile has a fill value and padding is disabled. On the original library, turning on padding returned one tile. Omitting the final fill value also returned one tile. Both repairs worked with the all-band call and the overload that selects band 1. A seventh query checked whether a caller could use the parameter labels in the hint as SQL keywords. SedonaDB rejected that syntax because this function accepts positional arguments. For example, `RS_Tile(RS_Example(),128,128,true,0.0)` works. These seven queries test the advice on the original library. [SQL inputs, outputs, and diagnostics](recovery-2026-12-16-sedonadb/TILE_HINT_SQL_EXAMPLES.json)

We also read the names registered in the staged Rust source and ran the actual audience instruction builder with the saved model proposals. The resulting text includes both names and both rationales for `RS_FromGDALRaster`. The native controls still need to establish that both names execute on the rebuilt wheel. [Exact interface preview](recovery-2026-12-16-sedonadb/ALIAS_AUDIENCE_PREVIEW.json)

We checked the experimental repository against the live build inputs. The public Original snapshot and the pinned Apache commit `751453f` have the same Git source tree, `6df26bb6d03c599737addb7002b41d37806c1889`. The public D1 snapshot adds one file, `docs/LLM_readme.md`. Its 691,431 bytes match the document used by the measured D1 run (SHA-256 `27b3059378679f01cd7343a0fbb110dcd1e0a4161d45e15e6ad4c1f2e6515e63`). Applying the proposed patch to fresh copies of the two affected files from either snapshot reproduced the cluster's candidate files byte for byte. The November alias, hint and combined branches still point at the corresponding baseline snapshots. [Original snapshot](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/64d0e42731f4014da53aed40ae7bd9e2964330ab) · [Generated README](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/blob/3c55de8b087ec181741c4890241f8cedb00de499/docs/LLM_readme.md)

The frozen audience scaffold checks that a query using the requested SQL function materializes a result. It records the program and diagnostic, but its final print statement contains only `__DONE__`. Consequently, an alias name in the program by itself cannot establish that the call succeeded. This matters when the alias is nested in the query for another API. The source patch, paired behavior checks and audience outcomes each answer a separate question.

### Build and evaluation status

The first treatment build stopped before any audience call. CMake picked an incomplete installed S2 configuration and could not resolve the geometry library. With the same input paths, the old setup reproduced the failure. The corrected setup selected the pinned S2 source and generated its build target. The lab restarted all variants in a fresh build directory with the same two alias proposals, one hint proposal, and evaluation settings. [Dependency comparison](recovery-2026-12-16-sedonadb/S2_RESOLUTION_CHECK.json)

The corrected run staged all four source variants. At 11:52 p.m. the locked release build was compiling Rust and C dependencies for the baseline wheel. The treatment wheels and their paired checks are still pending. In parallel, four independent geometry microbenchmark candidates passed 24 software controls in 11.79 seconds using two workers. These checks used no model calls. [Four public task contracts and receipts](https://github.com/ZhuochengShang/AIDEAL/blob/2df5a13/evidence/independent_bank_candidates/2026-12-16-parallel/sedonadb/FOUR_GEOMETRY_CASES.json)

On the independently compiled Original wheel, all four `RS_Tile` programs produced their expected behavior through the same adapter used for validation. Setting a nodata value with padding disabled raised the original error. Enabling padding returned one tile, a second valid input returned four, and zero tile width raised the separate dimension error. The paired check on the modified wheels and the audience evaluation are still pending. [Four original-wheel execution records](recovery-2026-12-16-sedonadb/BASELINE_HINT_CONTROLS.json)

The model proposed `rs_fromgeotiff` and `st_fromgeoraster` as alternate names for `RS_FromGDALRaster`. They expose the same binary raster loader. A caller passing a path still needs a function that accepts paths. The first three hint proposals described edits to Rust code and supplied no executable SQL callers. A revised authoring request asked for a correction in the caller's language. Of three new examples, two imported an unavailable package named `sedona`. The third used the actual connection and executed `RS_Tile(RS_Example(), 128, 128, true, 0.0)`, yielding one tile. Its proposed guidance reads “Set pad_with_no_data to true or remove the no_data_value argument.” All three results remain recorded. Only the successful development caller advances to paired runtime checks. [Caller replay](recovery-2026-12-16-sedonadb/CALLER_REPLAY.json) · [Initial proposal review](recovery-2026-12-16-sedonadb/INITIAL_CALLER_REVIEW.json)

Developing these resources used five Gemini calls, 29,642 input tokens and 1,812 output tokens. The calls took 19.93 seconds in total and cost approximately $0.01013 at study rates. This includes the rejected drafts. Reusing the original alias response cost no additional tokens. [Per-call measurements](recovery-2026-12-16-sedonadb/TREATMENT_DEVELOPMENT.json)

The independently compiled Original wheel matched the installed Original on SQL names, enabled features and operator smoke tests. Its build and checks took 53 minutes 34 seconds. The four paired checks for the proposed message and the compiled alias equivalence checks are still open. [Original build and comparison](recovery-2026-12-16-sedonadb/ORIGINAL_WHEEL_BUILD.json)

Development uses the 137 Original failures at the first attempt on this same API bank. They form 42 diagnostic groups for alias authoring. Three cases have a matching source diagnostic for hint authoring. Each available treatment proceeds through native build and behavioral checks before fresh evaluation. This design measures adaptive same-bank performance.

**How many failures could these particular resources address?** We inspected the engine's exception messages for all 829 executed attempts under Original and D1, including unsuccessful repairs. The table counts the first attempt on each of the 217 targets per condition and then all rounds combined. The initial Original failures were also used for treatment development. These frequencies measure opportunities on the same bank.

| Exact native error | Original R0 | D1 R0 | Original attempts, all rounds | D1 attempts, all rounds |
|---|---:|---:|---:|---:|
| Unknown function `rs_fromgeotiff` | 58 | 21 | 104 across 60 targets | 48 across 22 targets |
| Unknown function `st_fromgeoraster` | 1 | 0 | 1 | 0 |
| `RS_Tile` received a nodata value with padding disabled | 1 | 0 | 1 | 0 |

The loader name appears in programs testing many raster APIs. A single alias might help callers reach those APIs, although the input contract still matters. We reran the loader expression from the failed `RS_DimSize` example five ways on the pinned Original. Replacing only the outer name exposed the missing inner function `ST_ReadRaster`. Passing a path directly to the canonical loader raised a type error. Passing the file bytes, or using the documented path loader, gave the expected width of 10. The one padding failure received its original diagnostic at R1 and still failed by R2. Each of the five SQL checks ran offline without model calls. [All matched diagnostics and next repairs](recovery-2026-12-16-sedonadb/BASELINE_TREATMENT_OPPORTUNITIES.json) · [Five SQL expression controls](recovery-2026-12-16-sedonadb/RASTER_LOADER_CONTROLS.json)

Of the 58 Original first attempts that hit the missing GeoTIFF loader, 22 passed with D1, 19 hit the same error and 17 had a different nonpass. These 22 account for just over half of the 42 targets that initially passed only with D1. Two other targets first encountered the missing loader under D1. [Initial outcomes paired by target](recovery-2026-12-16-sedonadb/PAIRED_LOADER_R0.csv)

| Source-bound hint candidate | Misuse in the development run | Diagnostic in the pinned library |
|---|---|---|
| `rs_ensureloaded` | Passed a text value where the function expects raster data | The planner requires a Raster struct and reports the supplied type |
| `ST_Y` | Asked for the Y coordinate of an unsupported geometry | The existing geometry check reports `Expected POINT` |
| `RS_Tile` | Supplied a nodata value while padding with nodata was disabled | The existing check says nodata is meaningful only with `pad_with_nodata = true` |

Three other failures originally matched the same Rust statement during S2 kernel initialization. The statement formats a forwarded error as `"{e}"`, so its text alone could match any diagnostic. In the pinned source, the scalar SQL dispatcher constructs the observed `No kernel matching arguments` wording after checking the registered kernels. This supports recording a kernel-selection failure. It does not establish a function-specific correction to install in S2 initialization. The three failures remain in the development ledger. The original request preview was superseded before any model call. [Source-site review and request fingerprints](recovery-2026-12-16-sedonadb/SOURCE_SITE_AUDIT.json)

The source build pins SedonaDB 0.5.0 at `751453f04cd6e09842adf3073b2b3dac7d1777bc`. The installed Original runtime exported the `s2geography` feature and passed checks for S2 geography, SQL geometry, raster conversion, projection, aggregation, and actual use of the target function. The treatment builder now requests this feature and checks the installed wheel's feature list.

Before interpreting a treatment difference at R1 or R2, compare its repair prompt, feedback policy, and runtime against its corresponding baseline. A completed run alone permits reporting that arm's outcomes. A matched comparison also requires compatible settings.

## Evidence on the lab cluster

Relative to `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/`:

| What to inspect | Location |
|---|---|
| Original and D1 completions | `ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2/{original,generated_d1}/completion.json` |
| Follow-up study directory | `review_snapshot/operator/sedonadb-treatments-matched-r0-2026-12-16/` |
| Exact alias and hint requests, within the study directory | `alias-readiness/REQUEST.json`, `{checked-diagnostics,caller-corrections}/hint-readiness/requests/batch-000{1,2}.json` |
| Authoring status and calls | `checked-diagnostics/authoring-controller/STATE.json`, `caller-corrections/authoring-controller/STATE.json` |
| Original runtime and feature evidence | `s2-matched/original-runtime.json` |
| Active downstream evaluation plan | `native-caller-screen/vendored-s2-matched-repair-policy/evaluation-plan.json` |
| Future admission, execution and verified report | `native-caller-screen/vendored-s2-matched-repair-policy/admission/`, `native-caller-screen/vendored-s2-matched-repair-policy/evaluation-results/`, `native-caller-screen/vendored-s2-matched-repair-policy/final-report/` |

Authoring uses release `bae4aea`. Caller validation, admission and cost reporting use the lab release `ce36ac6`. The audience instructions match the baseline repair audit. The existing Original wheel passed the comparison above. The two November completion file hashes are `cb7d8b88f3b56b2fe48b07e9a9c169ef82b12abd50d2f708e67e1d0e87a599fc` and `f0a226e0bd81eb4158a28b738c21822f7489dca9e3e69b6b8c31ad7d13104ecc`, respectively.

## Subsequent lab build check, December 16 UTC

The S2 source probe failed with the host OpenSSL headers. A second probe bound the OpenSSL 3 headers and static libraries to the build and supplied the host zlib. It compiled all 134 CMake build steps, linked the S2 C interface and loaded a test extension against OpenSSL 3. The successful probe took 187 seconds. The full SedonaDB wheel, its comparison with the recorded Original runtime, and treatment behavior checks are separate steps. The Rust dependency prefetch resumed after the offline check identified a missing crate. The authoring controller was waiting behind three running evaluation workers at this checkpoint. [Build receipt and downstream scripts](recovery-2026-12-16-sedonadb/)

The lab's default `geos-config` reports 3.8.0. The pinned source requests GEOS 3.12 or newer, and Original uses the 3.14.1 libraries from its installed wheel. A compiled Rust program linked the two measured libraries and returned `3.14.1-CAPI-1.20.5` with inherited library search paths removed. The [GEOS receipt](recovery-2026-12-16-sedonadb/GEOS_BUILD_RESULT.json) identifies both binaries by hash.

The first wheel build stopped when concurrent Cargo processes unpacked the same dependency. We checked the downloaded archive against `Cargo.lock` and verified all 2,012 extracted files in `aws-lc-sys 0.44.0`. The lab then started a single build against the checked source. Inspect `single-build.log` and `original-wheel-single-builder/{COMPLETE,FAILED}.json` for its outcome. The source comparison checks the SQL registry, features and operator results before evaluation. [Dependency receipt](recovery-2026-12-16-sedonadb/REGISTRY_CHECK.json)

## Comparing the actual repair prompts

The November baseline launcher replaced an obsolete instruction forbidding repairs with the two-repair policy. The initial treatment adapter loaded the saved configuration without that replacement. The corrected treatment adapter performs the same edit. We verified the effective execution instructions using both saved baseline configurations. The lab also replayed each baseline repair with the selected treatment feedback code and compared its output with the text in the recorded request.

| Documentation | Initial requests verified | First repair feedback reproduced | Second repair feedback reproduced | All requests verified |
|---|---:|---:|---:|---:|
| Original | 217 | 137/137 | 85/85 | 439 |
| Generated README | 217 | 116/116 | 58/58 | 391 |

For each of the 830 requests we checked the target, model, output allowance and study instruction. For all 396 repairs, the prior program and diagnostic produced the same feedback bytes as the saved request. The audit recorded zero differences and used zero provider calls. Its scope is the set of observed baseline failures. A new alias or hint can produce a different program or diagnostic. [Audit record](recovery-2026-12-16-sedonadb/BASELINE_FEEDBACK_AUDIT.json)

The independent Original wheel build and the authoring queue operate in parallel. The active evaluation namespace is `native-caller-screen/vendored-s2-matched-repair-policy/`. The build and the admission checks use separate wheels, installations and output directories. Progress on compilation, software tests and prompt replay contributes no audience passes to the six pending conditions.

The earlier resource-reader audit counted unusable model replies only when the saved provider usage reconciles with the attempt. It rejects inconsistent token counts and any execution attributed to a rejected reply. The SedonaDB regression suite passed on Mac and lab (86 tests plus seven subtests), and replay used no model calls. The current pipeline will generate the final report at `native-caller-screen/vendored-s2-matched-repair-policy/final-report/` from the completed condition receipts.

The lab reproduced the three supported source matches from the 137 original failures without calling Gemini. The combined source-authoring and SedonaDB tests passed on Mac and lab (104 tests and seven subtests). This checkpoint preceded the authoring and build results above.


## What we checked before running a new condition

The historical Original and D1 initial attempts both failed for each of the three hint targets. We used separately labeled reference SQL to test a valid call and a different misuse for each function. All six calls gave the expected value or native exception on the measured Original wheel. We also replayed all three original failing programs. For `rs_ensureloaded`, the program caught the SQL exception and repeated it inside a Python assertion. The control runner records both the final assertion and its visible underlying SQL error. These checks consumed zero model tokens and contributed zero audience trials. [Six reference calls](https://github.com/ZhuochengShang/AIDEAL/blob/4bd9225/studies/sedonadb/evidence/hint_control_replay.json) · [Three original failures](recovery-2026-12-16-sedonadb/ORIGINAL_TRIGGER_REPLAY.json)

| Hint site | Valid reference output | Different misuse checked on the same function |
|---|---|---|
| `rs_ensureloaded` | The loaded example raster has width 64 | Supplying no raster argument gives the zero-argument diagnostic |
| `ST_Y` | A point at (−3, 17.5) returns 17.5 | Supplying a second argument gives a SQL signature error |
| `RS_Tile` | Splitting the example into 32 × 16 tiles yields four tiles | Specifying zero tile width gives a dimension error |

The ST_Y reference in the pinned release promises NULL for a non-point geometry. The saved audience program checked that claim with a line string. Both the original execution and its independent replay raised `Expected POINT`, which also appears in the Rust implementation and its unit test. This documents a disagreement between the published API contract and runtime behavior. The effect of adding a hint requires a separate audience run. [Pinned reference](https://github.com/apache/sedona-db/blob/751453f04cd6e09842adf3073b2b3dac7d1777bc/docs/reference/sql/st_y.qmd) · [Pinned implementation](https://github.com/apache/sedona-db/blob/751453f04cd6e09842adf3073b2b3dac7d1777bc/rust/sedona-functions/src/st_xyzm.rs#L206)

For 123 of the 152 alias-authoring targets, the lab reproduced a non-null result from a published one-expression SQL example and a native error on invalid arguments. The remaining 29 lacked a qualifying pair under this procedure. The report lists their target IDs. Once an alias is proposed, the paired checker compares the alias with its original function on the actual treatment wheel. These 123 reference pairs contribute no accepted aliases or evaluation passes. [Reference SQL, result fingerprints, errors and uncovered targets](https://github.com/ZhuochengShang/AIDEAL/blob/4bd9225/studies/sedonadb/evidence/alias_reference_replay.json)

On December 16 UTC, the SedonaDB and source-authoring suites passed on both Mac and lab (108 tests plus seven subtests). On the earlier source revision the full Mac suite passed 894 tests and 444 subtests. On the current release the full Mac suite passed 896 tests and 448 subtests in 255.12 seconds. The lab verified the final alias reference file against the native replay. Later targeted tests for caller validation and cost accounting also passed on Mac and lab. The current admission build runs independently on the cluster.
