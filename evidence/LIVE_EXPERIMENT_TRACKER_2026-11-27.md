# AIDEAL live experiment tracker

Snapshot: **2026-12-10 21:22 PST**. This file is an operational status record,
not a frozen study input and not a paper-results source by itself. Paper tables
may use a row only after its `completion.json` reports `complete: true`, the
selected denominator matches the frozen bank, and terminal counts contain no
infrastructure or provider-pending cases.

## Completed, paper-admissible matched runs

All rows below use `gemini-3.1-flash-lite`, one trial per selected API, native
execution plus the configured audience-generated self-check, and at most two
program repairs. They measure **native acceptance**, not correctness under an
independent output oracle.

| Bank and condition | Selected | R0 | By R1 | By R2 | Integrity |
|---|---:|---:|---:|---:|---|
| RDPro Java Original | 69 | 11 | 28 | 37 | Complete; infra 0; provider pending 0 |
| RDPro Java Generated README D1 | 69 | 4 | 19 | 25 | Complete; infra 0; provider pending 0 |
| RDPro Java Alias only | 69 | 11 | 26 | 33 | Complete under v2 and matched v3; infra 0; provider pending 0 |
| RDPro Java Generated README + aliases | 69 | 4 | 20 | 25 | Complete; infra 0; provider pending 0; repair protocol differs from the cited D1 baseline |
| RDPro Scala Original | 261 | 22 | 41 | 50 | Complete; infra 0; provider pending 0; generation invalid 1 |
| RDPro Scala Generated README D1 | 261 | 14 | 32 | 38 | Complete; infra 0; provider pending 0 |
| Thumbnailator Original | 221 | 74 | 130 | 152 | V4 validated; infra 0; provider pending 0 |
| Thumbnailator Generated README D1 | 221 | 62 | 122 | 147 | V4 validated; infra 0; provider pending 0 |
| Thumbnailator Error hints only | 221 | 74 | 128 | 154 | Complete; infra 0; provider pending 0; no embedded hint emitted |
| Thumbnailator Generated README + hints | 221 | 62 | 125 | 150 | Complete; infra 0; provider pending 0; no embedded hint emitted |
| SedonaDB Original | 217 | 80 | 132 | 159 | Complete; infra 0; provider pending 0; generation invalid 1 |
| SedonaDB Generated README D1 | 217 | 101 | 159 | 177 | Complete; infra 0; provider pending 0 |
| mir\_eval Original | 178 | 129 | 149 | 157 | Complete; infra 0; provider pending 0 |
| mir\_eval Generated README D1 | 178 | 136 | 153 | 156 | Complete; infra 0; provider pending 0 |
| mir\_eval Error hints only | 178 | 129 | 149 | 155 | Complete; infra 0; provider pending 0 |
| mir\_eval Aliases only | 178 | 129 | 153 | 160 | Complete; infra 0; provider pending 0 |
| mir\_eval Generated README + aliases | 178 | 136 | 151 | 154 | Complete; infra 0; provider pending 0 |
| mir\_eval Generated README + hints | 178 | 136 | 151 | 156 | Complete; infra 0; provider pending 0 |
| mir\_eval Aliases + hints | 178 | 129 | 153 | 160 | Complete; infra 0; provider pending 0 |
| mir\_eval Generated README + aliases + hints | 178 | 136 | 152 | 159 | Complete; infra 0; provider pending 0 |
| MDAnalysis Original | 1,514 | 619 | 832 | 929 | Complete; infra 0; provider pending 0; generation invalid 1 |
| MDAnalysis Generated README D1 | 1,514 | 636 | 833 | 953 | Complete; infra 0; provider pending 0; generation invalid 1 |
| MDAnalysis Error hints only | 1,514 | 619 | 827 | 921 | Complete; infra 0; provider pending 0; generation invalid 1 |
| MDAnalysis Generated README + hints | 1,514 | 634 | 852 | 960 | Complete; infra 0; provider pending 0 |
| tslearn Original | 354 | 214 | 267 | 293 | Complete; infra 0; provider pending 0 |
| tslearn Generated README D1 | 354 | 223 | 273 | 290 | Complete; infra 0; provider pending 0 |

Newly reconciled completion receipt SHA-256 values are: tslearn O
`116f6ab0fc1e2b3764f8c7533b61584104cef38540ec1513cf6bdeef6402ef5e`
and D1 `c3f76af3d2656a0885631b6afc3988d7e09b77db4a7b4414dd0015fa3eb04bab`;
Thumbnailator H `456377d075a200ab155d02c961a1dc88abd567436aaa494875376af8f2b70727`
and RH `f3fc64a4ab4bc4374fd9b7be9d853bafd038f59341aeddb1a7523a6666bc470a`;
MDAnalysis H `a085da080b7dd2ba69dd14d73e602d7b9da477fb592288fd1c917a265dc59c51`
and RH `ee483b17b51c42458a41c65364437cbfca9fe2f32ad25cb895ff2136e1d8972c`;
RDPro Java RA `e59e48d6e352930dce17ff188e4cf44e3e606db66dda74cbeb70845a6ab2e053`.
The matched-v3 RDPro Java A receipt is
`620399fb6cc9922f5c7a2546fc7072e650664b1f94dad2f6d024b61df6292a6e`;
it preserves the 11/26/33 counts and completes the A-versus-RA protocol
reconciliation, but the older O/R baselines still use their frozen protocol.
The five mir\_eval tail receipts are RH
`a7e1f58543f7865dcfdc639c14f95ce15732a531fffb72efd17866ac3c26d261`,
A `f74c0befd4c9cb5d4870860d5f0b19320c65378cebee9f0ac6b13e78fdc930c7`,
RA `dc8374a2269cf118985fc709d025f451d290fd60e6b7bbee524d760742f633a0`,
AH `18a069373cc4c97c7fb434a20595fb7fb9cc38b62f87997bcf84ff81917d3db4`,
and RAH `805fa6dd8950bd9b37145296782f33a247c006dd0f8d955671859e4c3b87ebf4`.

## Eight-condition coverage

This matrix separates treatment conditions from repair rounds. `R` denotes the
generated README D1 resource; it does not denote repair round R1. Every
condition is evaluated internally at R0, R1, and R2. A dash means that no
complete receipt is available under the current matched protocol; it is not a
zero score. D2 is a later README-revision follow-up and is not one of these
eight initial conditions.

| Bank | O | R | A | H | RA | RH | AH | RAH |
|---|---|---|---|---|---|---|---|---|
| RDPro Java | Complete | Complete | Complete under v2 and matched v3 | -- | Complete under v3 | -- | -- | -- |
| RDPro Scala | Complete | Complete | Admitted for recovery | -- | Admitted for recovery | -- | -- | -- |
| SedonaDB | Complete | Complete | -- | -- | -- | -- | -- | -- |
| MDAnalysis | Complete | Complete | Admitted for recovery | Complete | Admitted for recovery | Complete | Admitted for recovery | Admitted for recovery |
| tslearn | Complete | Complete | Admitted for recovery | Development request validated but unsent | Admitted for recovery | -- | -- | -- |
| mir\_eval | Complete | Complete | Complete | Complete | Complete | Complete | Complete | Complete |
| Thumbnailator | Complete | Complete | Admitted for recovery | Complete | Admitted for recovery | Complete | Admitted for recovery | Admitted for recovery |

Condition key: O = original documentation; R = generated README D1; A =
aliases; H = source-embedded error hints; RA = D1 plus aliases; RH = D1 plus
hints; AH = aliases plus hints; RAH = D1 plus aliases plus hints.

The active Fix-3 chain covers native microbenchmarks only. It does not contain
a puzzle-bank job or a D2/deep-dive README revision job. D2 must be authored
from the designated development failures, frozen, and evaluated with fresh
audience programs in a separate result namespace.

Authoritative cluster receipts:

- RDPro O/D1: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/rdpro-repair-2026-11-25/native-original-d1-r0-r2-selector-v2-1/{rdpro_java,rdpro_scala}/{original,generated_readme}/completion.json`
- RDPro Java Alias only: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/treatments/rdpro-java-alias-arm-v1/evaluation-v1/aliases/completion.json`
- Thumbnailator O/D1 V4: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/remaining-repairs-2026-11-27/thumbnailator-221-v4-receiver-invocations/{original,generated_readme}/completion.json`
- Thumbnailator V4 validation: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/remaining-repairs-2026-11-27/thumbnailator-221-v4-receiver-invocations/VALIDATION.json`
- SedonaDB O/D1: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/ablation-2026-11-27/matched-native-repair-2/sedonadb-interpreter-fix2/{original,generated_d1}/completion.json`
- mir\_eval O/D1/H: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/remaining-repairs-2026-11-27/mir-common-v2-freeze1/{original,generated_readme,error_hints}/completion.json`
- MDAnalysis Original: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/remaining-repairs-2026-11-29/mdanalysis-1514-v3-canonical-19cc8ca/original/completion.json` (SHA-256 `07e9d1428e7f05ecffebbd7ff11a73fe45830914c84fa3bd9613e899b12b26ac`)

## Thumbnailator receiver-route correction

The original 221-target bank already excludes four reviewed internal or
unreachable declarations. A post-run audit found that six retained public
methods defined on the abstract `ThumbnailMaker` owner lacked concrete receiver
routes in their frozen task metadata. V4 keeps the same API IDs and order,
imports 215 unchanged v2 chains per condition, and freshly reruns the six
changed chains per condition with a compiled `FixedSizeThumbnailMaker` route.

The receiver-route implementation and its fail-closed tests are present in the
release worktree. After the change and builder hardening, the complete offline
suite passed **712 of 712 tests** on November 27, 2026.

The first corrected execution namespace, `thumbnailator-221-v3-receiver-routes`,
finished but is **rejected diagnostic evidence**, not a paper result. Its saved
target declaration contained each route, but the historical cluster runner did
not render the full compiled invocation into the delivered prompt. The final
validator caught this mismatch. V4 uses the original v2 predecessor and proves
that every one of its 36 fresh live requests contains the compiled invocation.
It imports exactly 215 v2 chains and reruns six chains in each condition; no
request falls outside the six-ID allowlist; and the launcher exits successfully.
The six corrected chains still fail through R2, so aggregate scores are
unchanged from v2. V4 is admitted; v3 remains diagnostic-only.

## December 10 canonical recovery

The December 10 audit confirmed that all earlier worker PIDs were dead, the
completed receipts above remained intact, and the sealed successors had made
zero calls. The first fresh preparation was rejected without a model call
because it mixed Python 3.10 and 3.12 bindings. The admitted recovery package
was then prepared twice with each job's frozen interpreter, runner, API bank,
runtime, and policy. Its 13-job admission receipt preserved all old evidence
and changed only fresh output destinations.

Controller v2 started at 20:55 PST. RDPro Java matched-v3 A resolved immediately
to a valid 69/69 completion (11/26/33 cumulative passes; SHA
`620399fb6cc9922f5c7a2546fc7072e650664b1f94dad2f6d024b61df6292a6e`).
Thumbnailator A and tslearn A stopped on their first API before any provider
call because the frozen Python 3.12 environment lacked the Gemini adapter.
Their records contain zero calls and tokens and no stable result receipt.

The recorded environment transition installs exactly
`langchain-google-genai==4.2.1` and `google-genai==1.67.0`, saves the pre/post
dependency hashes and install log, passes both imports, and confirms the target
model through an authenticated model-list request with zero generation calls.
The healthy v3 controller then resumed only the untouched work:

- state: `.../review_snapshot/operator/recovery-2026-12-10-v3/STATE.json`
- admission SHA: `3eb18e127e91bee6e321b64abec6b637be634d417e3db4e66abc8ac4f631c2f1`
- controller PID: `1823544`
- active phase-1 children at the snapshot: Thumbnailator A `1823552` and
  tslearn A `1823553`
- stable post-fix evidence: Thumbnailator A has 37 terminal chains out of 221,
  with cumulative prefix passes of 9/17/25 at R0/R1/R2; tslearn A has 34
  terminal chains out of 354, with cumulative prefix passes of 19/25/27
- active paid streams: two, below the cap of three

Phase 1 continues Thumbnailator A/RA/AH/RAH and tslearn A/RA. Phase 2 admits
RDPro Scala A/RA and MDAnalysis A/RA/AH/RAH only after valid phase-1 terminal
receipts. Source-hint authoring, hint installation, puzzles, and D2 remain
outside this controller. Usage receipts are complete, and the live v3 logs show
no quota, deadline, import, or traceback failure.

The active prefixes above are operational progress, not paper results. Based on
the observed completed-run throughput, Phase 1 is estimated at 22--43 hours
from this snapshot. The full 13-job admitted recovery is estimated at 7.5--14
days; 3--5 days is only an optimistic case if the unusually fast early rate
persists. The complete paper plan has no defensible exact date because
unscheduled hint arms, SedonaDB treatments, puzzles, and D2 still require
development, review, and freezing. A practical planning window is at least
2--4 weeks, not a promised deadline.

## Superseded December 3 controller record

The remainder of this section preserves the earlier Fix-3 controller history.
Its paths and blocked states remain useful audit evidence, but its `active`
labels describe the December 3 snapshot and must not be used as current status.

The diagnostic-compaction correction is frozen under a new namespace. It
preserves the blocked Fix-2 outputs, imports a previous round only when its
task identity, inputs, context bytes, and outcome are identical, and regenerates
the first changed repair context. The formerly unconstructable MDAnalysis
diagnostic is deterministically reduced from 90,333 to 2,215 characters while
retaining the error class, violated requirement, representative boundary
objects, and corrective action. Preparation and audit made zero provider calls.

At 05:21 PST on December 3, MDAnalysis Original had completed all 1,514 chains
with cumulative $R_0/R_1/R_2$ passes of 619/832/929, zero infrastructure or
provider-pending outcomes, and one invalid generation. Its completion receipt
passed the admission requirements and 488 stable v2 rounds were imported under
exact compatibility checks.

Generated D1 also completed all 1,514 chains, with cumulative
$R_0/R_1/R_2$ passes of 636/833/953, zero infrastructure or provider-pending
outcomes, and one invalid generation. Its completion receipt exists and opened
the downstream dependency gate. Compared with Original, D1 gains 17 passes at
R0 and 24 by R2 under the matched native-acceptance protocol. This is a
completed native result, not an independent-oracle accuracy claim.
The first downstream waiter, PID `2078174`, was stopped with zero provider
calls after its final Thumbnailator-H specification failed the V4 identity
audit. MDAnalysis was not interrupted.

The canonical order is MDAnalysis O, R, H; tslearn O, R; mir\_eval RH, A, RA,
AH, RAH; and Thumbnailator H. The rejected H specification bound the old v2
selected manifest and no receiver-route receipt. Its preserved plan now has a
rejected status and fails validation before any model call.

The replacement H package binds the admitted V4 selected manifest and receiver
routes, the validated hint JAR, and a route-aware canonical v3 runner. The six
receiver programs compile and execute against the hint JAR. A blocked-provider
prompt preflight delivered the exact route to all six changed APIs, found no
route in all 215 unchanged target declarations, and made zero provider calls.
All nine launch receipts reproduced over two preparations, seven focused tests
passed, and validate-only passed. The serial waiter was superseded with zero
provider calls. Global controller PID `2880456` enforces an aggregate cap of
three paid provider streams. After validating the completed MDAnalysis O/D1
pair, it started MDAnalysis H under PID `2884793` and MDAnalysis RH under PID
`2884797`. The independent RDPro/Thumbnailator treatment lane occupies the
third slot. The mir\_eval and tslearn/Thumbnailator sequences are explicitly
deferred until a slot becomes available. The controller also binds a sequential
Thumbnailator A/RA/AH/RAH lane, which cannot open until both H and RH complete.
Puzzles and D2 are outside the 14-job controller schedule.

An isolated treatment lane is active under PID `2840772`, with evaluator child
PID `2840773`. It runs RDPro Java Generated README plus Aliases over the same 69
targets, then Thumbnailator Generated README plus source hints over 221 targets.
At this snapshot the RDPro arm had one terminal chain, passing at R1, with zero
infrastructure or provider-pending outcomes. This ordered prefix is not a paper
result. MDAnalysis Generated README plus source hints is prepared twice with
stable hashes, but remains gated on valid Original and D1 completions and the
shared three-stream admission rule.

Four additional alias-bearing packages were validated outside the live
controller. RDPro Scala A/RA uses the exact 261-target bank and three executable
aliases. tslearn A/RA uses the exact 354-target bank and one executable alias.
MDAnalysis A/RA/AH/RAH uses the exact 1,514-target bank, one executable alias,
and a separately validated merged alias-plus-hint runtime. Their original
non-admitted record is
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/offline-alias-follow-on-2026-12-03-v1`
with queue SHA
`5436631692347b49cb4618935b48f918a7365f2c497800aa1f63ee07b411a3fa`.
That record remains immutable with `launch_authorized: false`. Tslearn now has
its separately gated successor described below. RDPro Scala and MDAnalysis are
bound into the final two-lane successor at
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/final-alias-follow-on-2026-12-03-v2`.
Thumbnailator A/RA/AH/RAH remains part of controller v6 and cannot start until
both Thumbnailator H and RH have valid completions.

The source-hint authoring audit generated exactly one safe unsent request, for
tslearn. It remains a development request with zero provider calls; no source
change or H-dependent evaluation is admitted until its response is reconstructed
as a message-only patch and passes the four paired controls. The independent-task
pool now contains twelve current-source candidates: one microbenchmark and one
puzzle for each library. Every candidate passed reference, wrong-output, and
no-target controls twice with zero provider calls. Private answers and control
programs remain lab-only. All twelve remain unapproved and unfrozen, so the
audience-evaluation denominator is still zero.

The contamination-safe D2 review proposes each microbenchmark as development
evidence and its library's puzzle as held-out evaluation. This is only a review
proposal. No split assignment, bank freeze, D2 document, or D2 evaluation exists.
MDAnalysis, tslearn, and mir\_eval also require their combined two-case packages
to be separated and revalidated twice before distinct development and held-out
freezes.

The tslearn follow-on is now sealed at
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/tslearn-source-hint-follow-on-2026-12-03-v4`.
Its zero-call preflight passed all eight baseline/candidate executions, and two
validate-only repetitions reproduced the package. Watcher PID `2910314` remains
in `waiting_for_v6` with zero provider calls. It cannot replace or stop the live
controller. After v6 completes, it runs tslearn A then RA, sends the one reviewed
hint-authoring request, runs four paired controls, and stops. It does not install
a hint or start H-dependent evaluation automatically.

One protocol reconciliation remains for RDPro Java Alias-only. Its completed
69-target result used the v2 repair evaluator, whereas the active RA arm uses v3
diagnostic compaction. The alias runtime matches, so R0 remains interpretable,
but R1/R2 must not be pooled as one protocol until the matched v3 A package
completes. The sealed watcher at
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/rdpro-java-alias-v3-follow-on-2026-12-03-v1`
runs as PID `2915191` in `waiting_for_v6_and_external` with zero provider calls.
It verifies the terminal identities and completion receipts of both live
schedulers before starting the 69-target v3 A arm, and it cannot open a fourth
paid stream.

The final alias successor is PID `2929111`, state
`waiting_for_all_predecessors`, with zero provider calls. It validates exact
terminal success and completion receipts for v6, the external lane, the tslearn
successor, and the RDPro Java A-v3 successor. Only then does it run two parallel
lanes: RDPro Scala A then RA, and MDAnalysis A then RA then AH then RAH. Each
lane is sequential internally, so follow-on concurrency is at most two.

The current-source Thumbnailator independent smoke pilot completed under the
same global admission controller. It contains one microbenchmark and one puzzle
for each of Original and D1. All four units passed at R0; no repair, regression,
unresolved outcome, or provider failure occurred. Its completion receipt SHA is
`a6810c5d1d453465e7d7de0f151b87636d9c5e8bde6b9b6c3660efb0a30e70ad`.
This is a two-case control-validated pilot, not a full-library or six-library
puzzle result. The failed predecessor launch is retained as infrastructure-only
evidence: its interpreter lacked `google.genai`, it completed zero checked units,
and it is excluded from scores.

- Protocol: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/ablation/2026-11-29/matched-native-repair-3-canonical-19cc8ca/`
- MDAnalysis output: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/remaining-repairs-2026-11-29/mdanalysis-1514-v3-canonical-19cc8ca/`
- Rejected downstream state: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/resume-2026-11-29-diagnostic-compaction-fix3-canonical-19cc8ca/downstream/`
- Superseded serial downstream state: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/resume-2026-11-29-diagnostic-compaction-fix3-v4h-canonical-19cc8ca/downstream/STATE.json`
- Active parallel controller: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/resume-2026-12-03-parallel-downstream-v6/STATE.json`
- Active RDPro/Thumbnailator treatment lane: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/missing-matrix-readiness-2026-12-03-v2/LANE_STATE.json`
- Validated Thumbnailator pilot: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/independent-pilots-2026-12-03/thumbnailator-current-v4-original-vs-d1-r0-r2-admission/COMPLETION.json`

## Terminal state of the dependency chain

The second operational correction used the dependency-complete interpreter
`/home/zshan011/apps/aideal/venv/bin/python` and a new SedonaDB result
namespace. It did not overwrite the blocked first correction. SedonaDB and the
first three mir\_eval arms completed and are admitted above. MDAnalysis then
stopped at a fail-closed repair-context guard, so every dependent stage also
stopped without manufacturing a result.

| Stage | Former PID | Verified terminal state |
|---|---:|---|
| SedonaDB Original then D1 | 1563214 | Complete; receipts admitted above |
| mir_eval Original/D1/H | 1563508 | Complete; receipts admitted above |
| MDAnalysis Original/D1 | 1563631 | Blocked in Original after 232 of 1,514 chains became terminal; D1 never started |
| MDAnalysis H | 1563789 | Blocked by the missing valid MDAnalysis O/D1 pair; provider calls 0 |
| tslearn Original/D1 | 1563915 | Blocked by the missing MDAnalysis H completion; evaluation not launched; provider calls 0 |
| mir_eval RH/A/RA/AH/RAH | 1564071 | Blocked by the missing tslearn O/D1 pair; evaluation not launched; provider calls 0 |
| Thumbnailator H | 1564211 | Blocked by the missing five-arm mir_eval tail; provider calls 0 |
| Independent Thumbnailator smoke | 1564343 | Blocked by the missing Thumbnailator H completion; evaluation never launched; provider calls 0 |

The superseded Fix-2 MDAnalysis Original prefix contains 232 terminal chains and cumulative
R0/R1/R2 passes of 85/124/138, with zero infrastructure, provider-pending, and
invalid-generation cases in that prefix. It is **not a result**: the arm has
`complete: false`, 1,282 selected chains are absent, and no completion receipt
exists. While constructing repair feedback for
`MDAnalysis.analysis.polymer.PersistenceLength`, the runner raised
`ValueError: Exact error and embedded guidance exceed diagnostic budget`.
The Original prefix and all downstream blocked states remain only operational
evidence. No measured worker from this Fix-2 dependency chain was still running
at the snapshot time. The separate Fix-3 namespace above is its active,
protocol-versioned replacement.

The stopped Thumbnailator H and smoke stages point to task metadata that does
not resolve those six concrete receivers. They produced no evaluation result.
A corrected-metadata treatment run requires a new frozen namespace before it
can enter the paper comparison.

Fix-2 state root:
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/resume-2026-11-27-interpreter-fix2/`

At package freeze, preparation was repeated twice per SedonaDB arm, both
receipt hashes were stable, the ordered 217-API bank and all non-document
inputs matched, the Gemini adapter import passed, and provider calls equalled
zero. Original completed with cumulative R0/R1/R2 passes of 80/132/159,
zero infrastructure or provider-pending cases, and one invalid generation.
D1 completed with 101/159/177 and no infrastructure, provider-pending, or
invalid-generation case. Both completion receipts passed validation, and the
mir_eval gate opened after the D1 receipt became terminal.

The three mir\_eval arms then completed over the same ordered 178-API bank.
Original reached cumulative R0/R1/R2 acceptance of 129/149/157, Generated
README D1 reached 136/153/156, and Error hints only reached 129/149/155. All
three receipts report `complete: true`, zero infrastructure cases, zero
provider-pending cases, and zero invalid generations. The package validator,
prepared-launch verifier, frozen bank, and launch hashes passed their integrity
checks before these rows entered the paper-admissible section. The later
MDAnalysis Original arm stopped at the diagnostic-budget guard described
above. Its partial prefix remains operational evidence and must not enter a
paper table.

Readiness evidence:
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/resume-2026-11-27-interpreter-fix2/sedona/READINESS.json`

## Paper synchronization and local verification

The live Overleaf project `6994c3a9272624262d5bba44` was synchronized on
November 27, 2026 with the five-file replacement package under
`evidence/overleaf-draft-2026-11-27/`. The synchronized files update the
abstract, the empirical contribution, the experiment narrative, the repair
analysis, and the native-acceptance table. Overleaf compiled the revised paper
successfully, and visual inspection confirmed that the results now use one
compact Original-versus-D1 table and a separate repair-gain table instead of
stacking all conditions and rounds into one table.

An arithmetic audit on November 28 corrected the RDPro Scala $R_0$ D1-minus-
Original difference from $-3.0$ to $-3.1$ percentage points, using the exact
counts $(14-22)/261$. Every other displayed percentage, delta, and repair gain
recomputed correctly to one decimal place. The paper was recompiled and the
rendered table and matching prose were verified after this correction. The
table note also discloses receipt-validated chain reuse for the RDPro and
Thumbnailator follow-ups; denominators remain fixed.

The corrected local code and test configuration passed **748 tests plus 430
subtests in 276.97 seconds**. This regression result checks the current
implementation but does not replace the per-condition completion and integrity
requirements above. Partial experiment prefixes remain excluded from paper
tables.

## Preserved blocker evidence

Fix 1 stopped before a paid model response because the receipt-matched Python
environment lacked `langchain_google_genai`. Its provider receipt records zero
calls. The blocked states and logs remain hash-bound in the fix-2 package
manifest; they are not reused as results.

- Fix-1 state root: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/resume-2026-11-27-interpreter-fix1/`
- Fix-2 manifest: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/resume-2026-11-27-interpreter-fix2/PACKAGE_MANIFEST.json`

## Admission rule for the next paper update

1. Wait for the arm's `completion.json`.
2. Require `complete: true` and the exact frozen denominator.
3. Require `infra: 0` and `provider_pending: 0`.
4. Check the frozen `LAUNCH.json` hash and matched condition inputs.
5. Report R0, cumulative R1, and cumulative R2 separately.
6. Keep partial, archived, or protocol-incompatible measurements out of the
   main table.
