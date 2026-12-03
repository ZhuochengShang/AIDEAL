# AIDEAL remaining-work snapshot

Snapshot time: **2026-12-03 13:44 UTC**. This is an evidence-bound planning
estimate, not a completion deadline. Active rows will continue changing after
the snapshot.

## Executive estimate

| Scope | State | Remaining target chains | Estimated remaining provider calls | Estimated wall time |
|---|---:|---:|---:|---:|
| Live v6 plus its external lane | Running under cap 3 | 5,968 | 5,967–17,901 | 76–146 h (3.2–6.1 d) |
| tslearn A/RA plus one hint-author request | Package prepared; successor still being sealed | 708 evaluations + 1 author request | 709–2,125 | 19–36 h after admission |
| RDPro Scala + MDAnalysis offline follow-on | Prepared, **not admitted** | 6,578 | 6,578–19,734 | 155–323 h after future admission |
| Native arms lacking a validated treatment | Development/review blocked | 4,107 conditional | 4,107–12,321 evaluation calls only | 105–201 single-stream h after treatments exist |
| Six new independent-task candidates | Human-review blocked | Current admissible denominator: **0** | Unknown | Unknown |
| D2 follow-up | No D2 or frozen held-out bank | Current admissible denominator: **0** | Unknown | Unknown |

The conditional blocked scope is **not** included in the committed live or
prepared totals. Rejected and proposal-only treatments are not counted.

## 1. Live v6 schedule

Three streams are active under a global cap of three.

| Active arm | Completed / denominator | Current result | Calls recorded | Calls remaining, estimate |
|---|---:|---:|---:|---:|
| MDAnalysis H | 15 / 1,514 | 13 pass, 2 fail | 26 | 1,499–4,495 |
| MDAnalysis RH | 15 / 1,514 | 11 pass, 4 fail | 27 | 1,499–4,497 |
| RDPro Java RA | 23 / 69 | 10 pass, 13 fail | 60 | 45–137 |

No active row had an infrastructure or provider-pending outcome at the audit.
The lower remaining-call estimate treats RDPro Java's observed in-flight call
as already issued. Every upper bound stops at R2.

The frozen queued work is:

1. External lane: Thumbnailator RH, 221 targets, after RDPro Java RA.
2. mir_eval lane: RH → A → RA → AH → RAH, 178 targets per arm.
3. tslearn/Thumbnailator lane: tslearn O → tslearn R → Thumbnailator H,
   with denominators 354, 354, and 221.
4. Thumbnailator alias lane: A → RA → AH → RAH, 221 targets per arm,
   only after valid H and RH completions.

Observed prefix throughput ranges from 20.4 to 39.0 terminal target chains per
stream-hour. Applying this range to the frozen dependencies gives a current
critical-path estimate of **76–146 hours**. Later APIs may be harder, and repair
rates may change, so this range should not be presented as a deadline.

## 2. Prepared work outside live v6

### tslearn successor

The exact-354 A and RA treatment package is prepared. A successor lane is being
sealed, but it is not yet launched or represented by a final package hash. Its
planned order is A → RA → one source-hint author request → four offline paired
controls. Only **1 of 142** reviewed failures currently has an attributable
source site. H-dependent installation and evaluation remain disabled unless
the proposal passes trigger, corrected, valid, and nearby-negative controls.

### Non-admitted offline queue

The offline queue is intentionally disconnected from the live controller:

| Library | Arms | Denominator per arm | Target chains | Provider-call estimate |
|---|---|---:|---:|---:|
| RDPro Scala | A, RA | 261 | 522 | 522–1,566 |
| MDAnalysis | A, RA, AH, RAH | 1,514 | 6,056 | 6,056–18,168 |

Its queue declares `launch_authorized=false`, provider cap 0, and no controller
integration. The estimated 155–323 hours begins only after a future reviewed
admission. The lower bound allows both library lanes to overlap; the upper
bound assumes one sequential stream.

## 3. Native arms blocked before evaluation

| Library | Blocked arms | Exact bank | Blocking prerequisite |
|---|---|---:|---|
| RDPro Java | A | 69 | Freeze and audit a matched A package; RA alone is currently active. |
| RDPro Java | H, RH, AH, RAH | 69 | No validated hint; 0/56 reviewed failures map to a proven message-only exception site. |
| RDPro Scala | H, RH, AH, RAH | 261 | No validated hint; 0/232 reviewed failures map to a proven message-only exception site. |
| SedonaDB | A, H, RA, RH, AH, RAH | 217 | No executable-valid alias or hint; 0/139 hint candidates have a proven message-only site. |
| tslearn | H, RH, AH, RAH | 354 | One author request is planned, but no installable hint exists yet. |

These cells represent 4,107 possible target chains only **if** their treatments
later validate. Their conditional 4,107–12,321 evaluation-call range excludes
unknown development calls and time. It is not an authorized queue.

## 4. Independent tasks and D2

The completed Thumbnailator validation pilot contains two tasks (one micro and
one puzzle) under O and R: four units, all passing at R0. It is not a full bank.

The new cross-library candidate set contains one task for each of the six
libraries. All six passed reference, wrong-output, and no-target controls twice
(36 executions, zero model calls). None has completed the required human review
and freeze, so the current admissible audience denominator is **zero**.

No real-library D2 is authored, frozen, or evaluated. R, RA, RH, and RAH D2
follow-ups remain blocked on a validated D2 plus a disjoint, approved held-out
bank and immutable D1/D2/source/evidence bindings. Their current admissible
denominator is also **zero**; assigning calls or time now would be misleading.

## Estimation rules

- Fresh frozen arms use one call per target at minimum and at most three through
  R2.
- In-flight calls already observed on disk are not counted again in the lower
  bound.
- Wall time uses the current observed range of 20.4–39.0 terminal target chains
  per stream-hour and respects sequential lane gates.
- Development- and review-blocked cells are excluded from committed totals.
- Rejected aliases, unvalidated hint proposals, and historical banks contribute
  zero rows and zero calls to this snapshot.

The machine-readable evidence and bound source hashes are in
`REMAINING_WORK.json`.
