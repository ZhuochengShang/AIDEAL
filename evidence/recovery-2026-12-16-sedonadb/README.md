# SedonaDB native alias and hint study

This study asks whether the same audience model can use more of SedonaDB 0.5.0's 217 selected SQL functions when it receives a generated README, two SQL aliases, or an error hint from a native exception. Each condition gives the audience one initial attempt per target and up to two repairs after a checked failure. The program must call and materialize its requested target and pass its own checks. A separate independent task can test an expected output.

## Results and source branches

The two documentation baselines have complete audience evidence. The other six branches contain the proposed source changes. The lab is building and testing the four native library versions before it runs those six audiences. The empty measurement cells below mean pending. Each column of pass counts is cumulative over the same 217 targets.

| Study branch suffix | Documentation | Library change | First try | By repair 1 | By repair 2 |
|---|---|---|---:|---:|---:|
| [original](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/original) | Original | None | 80 | 132 | 159 |
| [readme-only](https://github.com/ZhuochengShang/AIDEAL-SedonaDB/tree/study/2026-12-16-gemini-3.1-flash-lite/readme-only) | Generated | None | 101 | 159 | 177 |
| alias-only | Original | Two aliases | — | — | — |
| error-hints-only | Original | Embedded hint | — | — | — |
| readme-alias | Generated | Two aliases | — | — | — |
| readme-error-hints | Generated | Embedded hint | — | — | — |
| alias-error-hints | Original | Both | — | — | — |
| combined | Generated | Both | — | — | — |

In the baselines the generated README raised final acceptance from 73.3% to 81.6%. Matched outcomes show that 34 targets passed only with the generated README and 16 only with the original. This is one trial per target and document. [Target comparisons](PAIRED_DOCUMENTATION.json) · [Per-API, per-round outcomes and resources](BASELINE_PER_API_ROUND.csv)

| Measured work | Model calls | Input tokens | Output tokens | Model request time | Cost at study rates |
|---|---:|---:|---:|---:|---:|
| Original, including repairs | 439 | 2,881,379 | 139,522 | 816.9 s | $0.9296 |
| Generated README, including repairs | 391 | 1,230,553 | 119,034 | 712.3 s | $0.4862 |
| Alias and hint authoring, including rejected proposals | 5 | 29,642 | 1,812 | 19.9 s | $0.0101 |

The two baseline audiences ran sequentially in 95.0 minutes of elapsed time including evaluation overhead. Three more conditions use each document. If they match the two baselines in cost and throughput, their audiences would use about $4.25 and 4 hours 45 minutes after runtime validation. The separate native builds and any wait for a shared model slot add time. [Audience usage receipts](BASELINE_COST_AND_TIME.json) · [Authoring usage receipts](TREATMENT_DEVELOPMENT.json)

## What the source changes do

- **Aliases.** The two new names, `rs_fromgeotiff` and `st_fromgeoraster`, resolve to `RS_FromGDALRaster`. The original function expects raster bytes. A caller that supplies a file path can still fail. Under Original, 58 of 217 initial programs reported the unrecognized name `rs_fromgeotiff`. Under the generated README, 21 did. Those counts measure opportunities for an alias. [Recorded audience instructions](ALIAS_AUDIENCE_PREVIEW.json) · [Matched failures](BASELINE_TREATMENT_OPPORTUNITIES.json)
- **Embedded hint.** `RS_Tile` rejects a fill value when padding is disabled. The treatment appends guidance to the existing Rust exception. The two repairs are to enable padding or omit the fill value. Seven direct SQL checks covered both forms of the call, both repairs, and a failure using unsupported named SQL arguments. The exact padding error occurred once in the Original baseline and zero times under the generated README. [Source diff](CANDIDATE_SOURCE.patch) · [SQL examples and outputs](TILE_HINT_SQL_EXAMPLES.json)
- **What counts as validation.** The build produces a separate wheel and installation for Original, aliases, hint, and both. Runtime controls compare output and errors across the relevant versions. A completed audience run additionally needs the frozen 217 targets and their terminal results. The CSV report separates authoring from audience costs and records the number of new passes at each round.

## Inspect the source without disturbing a run

All eight refs on the Mac and the lab start with `study/2026-12-16-gemini-3.1-flash-lite/`. The GitHub links above point to the two measured baselines. [Every source commit and tree](SOURCE_BRANCHES.json) · [Comparison with the staged native source](SOURCE_TREE_COMPARISON.json)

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

## Find the live results on the lab

Under `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/sedonadb-treatments-matched-r0-2026-12-16/native-caller-screen/isolated-wheel-builds/`:

| What to inspect | Relative path |
|---|---|
| Frozen evaluation plan and selected API manifest reference | `evaluation-plan.json` |
| Build, install, and preflight evidence for each native version | `admission/build/` |
| Decision after alias and hint runtime controls | `admission/COMPLETE.json` or `admission/STOPPED.json` |
| Original wheel comparison with the measured release | `BASELINE_COMPARISON.json` |
| Audience progress after admission | `evaluation-controller/STATE.json` |
| Task prompt, program, diagnostic and repair history | `evaluation-results/<condition>/apis/<task>/round_*/` |
| Checked gains, tokens and time by condition and round | `final-report/condition_rounds.csv` after completion |

The separate third-repair follow-up continues from checked failures in the two original documentation conditions. Its results and costs belong to its own [study folder](../repair-depth-followup-2026-12-16/README.md).
