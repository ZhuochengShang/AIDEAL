# SedonaDB experiment

Status at **December 15, 2026, 9:08 p.m. Pacific**. The 217-target SQL bank has completed the Original and generated README (D1) comparisons with Gemini 3.1 Flash-Lite. In each condition the audience wrote a SQL example and a check. It could revise a failing program twice. The score counts programs accepted by the native runner.

| Condition | First attempt | After one repair | After two repairs | Audience calls | Recorded work | Token cost at study rates |
|---|---:|---:|---:|---:|---:|---:|
| Original documentation | 80/217 | 132/217 | 159/217 (73.3%) | 439 | 1,307.8 s | $0.929628 |
| Generated README | 101/217 | 159/217 | 177/217 (81.6%) | 391 | 1,154.7 s | $0.486189 |

D1 yielded 18 more final passes (+8.3 percentage points) and required 48 fewer repair calls. Its requests also used fewer input tokens per call. Together these reduced the listed audience token cost by 47.7%. These costs cover evaluation of the two documents and exclude writing D1.

| Condition and round | Programs attempted | Newly accepted | Input tokens | Output tokens | Recorded work |
|---|---:|---:|---:|---:|---:|
| Original, initial | 217 | 80 | 1,285,179 | 60,175 | 625.4 s |
| Original, repair 1 | 137 | 52 | 978,148 | 43,622 | 411.0 s |
| Original, repair 2 | 85 | 27 | 618,052 | 35,725 | 271.4 s |
| D1, initial | 217 | 101 | 564,699 | 61,594 | 637.1 s |
| D1, repair 1 | 116 | 58 | 441,589 | 36,946 | 345.2 s |
| D1, repair 2 | 58 | 18 | 224,265 | 20,494 | 172.4 s |

Each row sums the checked attempts' recorded work. Calendar time includes waiting between attempts. Study rates are $0.25 per million input tokens and $1.50 per million output tokens.

## Aliases and embedded hints

The six follow-up configurations are alias, hint, D1 + alias, D1 + hint, alias + hint, and D1 + alias + hint. The authoring controller has one alias request and three hint requests queued. At the snapshot, every request was still waiting for a worker. The follow-ups had used zero model tokens and produced zero trial results.

Development uses the 137 Original failures at the first attempt on this same API bank. They form 42 diagnostic groups for alias authoring. Six cases had sufficient source evidence for hint proposals. Each available treatment proceeds through native build and behavioral checks before fresh evaluation. This design measures adaptive same-bank performance.

The source build pins SedonaDB 0.5.0 at `751453f04cd6e09842adf3073b2b3dac7d1777bc`. The installed Original runtime exported the `s2geography` feature and passed checks for S2 geography, SQL geometry, raster conversion, projection, aggregation, and actual use of the target function. The treatment builder now requests this feature and checks the installed wheel's feature list.

Before interpreting a treatment difference at R1 or R2, compare its repair prompt, feedback policy, and runtime against its corresponding baseline. A completed run alone permits reporting that arm's outcomes. A matched comparison also requires compatible settings.

## Evidence on the lab cluster

Relative to `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/`:

| What to inspect | Location |
|---|---|
| Original and D1 completions | `ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2/{original,generated_d1}/completion.json` |
| Follow-up study directory | `review_snapshot/operator/sedonadb-treatments-matched-r0-2026-12-16/` |
| Exact alias and hint requests, within the study directory | `alias-readiness/REQUEST.json`, `hint-readiness/requests/batch-000{1,2,3}.json` |
| Authoring status and calls | `authoring-controller/STATE.json` |
| Original runtime and feature evidence | `s2-matched/original-runtime.json` |
| Active downstream evaluation plan | `s2-geos-matched-repair-policy/evaluation-plan.json` |
| Future admission, execution and verified report | `s2-geos-matched-repair-policy/admission/`, `s2-geos-matched-repair-policy/evaluation-results/`, `s2-geos-matched-repair-policy/final-report/` |

The authoring worker uses release `ebfb769`. Admission and evaluation use `fc8d660`, which retains the S2 build correction and restores the baseline repair instructions. The two November completion file hashes are `cb7d8b88f3b56b2fe48b07e9a9c169ef82b12abd50d2f708e67e1d0e87a599fc` and `f0a226e0bd81eb4158a28b738c21822f7489dca9e3e69b6b8c31ad7d13104ecc`, respectively.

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

The independent Original wheel build and the authoring queue operate in parallel. The active evaluation namespace is `s2-geos-matched-repair-policy/`. The build and the admission checks use separate wheels, installations and output directories. Progress on compilation, software tests and prompt replay contributes no audience passes to the six pending conditions.
