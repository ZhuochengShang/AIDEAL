# AIDEAL experiment guide

Updated **December 3, 2026, 05:40 PST**. This guide separates completed
measurements, live jobs, prepared treatments, and development blockers. A live
prefix is never reported as a result. The operational source of truth is the
[live experiment tracker](../../evidence/LIVE_EXPERIMENT_TRACKER_2026-11-27.md).

[Current GitHub branch](https://github.com/ZhuochengShang/AIDEAL/tree/evaluation/2026-11-29-evaluator-recovery)
· [D2 protocol](../../docs/D2_DEVELOPMENT.md)
· [Independent-task review](../../evidence/independent_bank_candidates/2026-12-03-current-source-v1/REVIEW_CHECKLIST.md)
· [Source-hint readiness](../../evidence/source_hint_salvage/README.md)

## 1. Current scope

The current study contains **2,814 selected targets in seven language/interface
banks across six libraries**. RDPro has separate Java and Scala banks. These are
owner-qualified API targets, not counts of unique short names, README headings,
or every declaration found in source.

| Library bank | Release | Interface | Selected targets | Public experiment repository |
|---|---|---|---:|---|
| RDPro Java | 0.10.1 | Java | 69 | [AIDEAL-RDPro](https://github.com/ZhuochengShang/AIDEAL-RDPro) |
| RDPro Scala | 0.10.1 | Scala | 261 | [AIDEAL-RDPro](https://github.com/ZhuochengShang/AIDEAL-RDPro) |
| SedonaDB | 0.5.0 | SQL/Rust | 217 | [AIDEAL-SedonaDB](https://github.com/ZhuochengShang/AIDEAL-SedonaDB) |
| MDAnalysis | 2.11.0 | Python | 1,514 | [AIDEAL-MDAnalysis](https://github.com/ZhuochengShang/AIDEAL-MDAnalysis) |
| tslearn | 0.10.0 | Python | 354 | [AIDEAL-tslearn](https://github.com/ZhuochengShang/AIDEAL-tslearn) |
| mir\_eval | 0.8.2 | Python | 178 | [AIDEAL-mir_eval](https://github.com/ZhuochengShang/AIDEAL-mir_eval) |
| Thumbnailator | 0.4.21 | Java | 221 | [AIDEAL-Thumbnailator](https://github.com/ZhuochengShang/AIDEAL-Thumbnailator) |
| **Total** | | | **2,814** | |

RDPro's strict reduction keeps distinct defining owners, reduces overloads
within an owner, and removes wrappers/adapters, bodyless declarations,
unimplemented bodies, abstract constructors, and inherited framework APIs. Its
69 Java and 261 Scala targets supersede the earlier 171-name README inventory,
the 2,787-site full-repository scan, and intermediate 422/406 counts. See the
[exact RDPro decisions](review/raptor-scope/strict-no-wrappers/ALL_CANDIDATE_DECISIONS.json)
and [count explanation](review/raptor-scope/COUNT_EXPLANATION.md).

The other banks use their final qualified manifests and preserve distinct
owners. Their denominators must not be silently replaced by historical name
inventories. [Selection policy](review/raptor-scope/maintenance/SELECTION_POLICY.md)
records the remaining cross-library differences.

## 2. Conditions and rounds

| ID | Condition | Documentation | Installed source treatment |
|---|---|---|---|
| O | Original | Original documents | None |
| R | README only | Generated README D1 | None |
| A | Aliases only | Original plus alias descriptions | Validated forwarding aliases |
| H | Error Hints only | Original | Validated guidance embedded in existing exception messages |
| RA | README + Aliases | D1 plus alias descriptions | Same alias runtime as A |
| RH | README + Hints | D1 | Same native hint runtime as H |
| AH | Aliases + Hints | Original plus alias descriptions | Separately validated merged alias/hint runtime |
| RAH | README + Aliases + Hints | D1 plus alias descriptions | Same merged runtime as AH |

Every condition uses the same selected bank, fixtures, audience model, repair
budget, and execution policy. **R0** is the initial audience program. **R1** and
**R2** are the first and second repairs after checked failures. A passing chain
stops early. Provider retries are not repair rounds.

D1 is the first generated README. **D2 is not R2.** D2 is a separately authored,
hash-bound README revision developed from designated development failures and
then evaluated with fresh audience programs on disjoint held-out task IDs. The
new `freeze-d2`/`verify-d2` workflow preserves D1 and rejects overlap or changed
bindings. No real-library D2 evaluation is complete.

```mermaid
flowchart LR
  S[Pinned source, bank, fixtures, model] --> O[O and R at R0-R2]
  O --> E[Development failures only]
  E --> A[Validate forwarding aliases]
  E --> H[Validate source-embedded hints]
  A --> F[Freeze A and RA]
  H --> G[Freeze H and RH]
  A --> M[Validate merged runtime]
  H --> M
  M --> C[Freeze AH and RAH]
  O --> D2[Develop and freeze D2]
  F --> X[Matched evaluation]
  G --> X
  C --> X
  D2 --> Y[Fresh held-out D2 evaluation]
```

## 3. Completed matched native results

All rows below are complete and receipt-validated. They use
`gemini-3.1-flash-lite`, one trial per target, and at most two audience-program
repairs. Values are cumulative accepted programs at R0, R1, and R2.

| Bank | Condition | Selected | R0 | By R1 | By R2 |
|---|---|---:|---:|---:|---:|
| RDPro Java | O | 69 | 11 | 28 | 37 |
| RDPro Java | R | 69 | 4 | 19 | 25 |
| RDPro Java | A | 69 | 11 | 26 | 33 |
| RDPro Scala | O | 261 | 22 | 41 | 50 |
| RDPro Scala | R | 261 | 14 | 32 | 38 |
| SedonaDB | O | 217 | 80 | 132 | 159 |
| SedonaDB | R | 217 | 101 | 159 | 177 |
| MDAnalysis | O | 1,514 | 619 | 832 | 929 |
| MDAnalysis | R | 1,514 | 636 | 833 | 953 |
| mir\_eval | O | 178 | 129 | 149 | 157 |
| mir\_eval | R | 178 | 136 | 153 | 156 |
| mir\_eval | H | 178 | 129 | 149 | 155 |
| Thumbnailator | O | 221 | 74 | 130 | 152 |
| Thumbnailator | R | 221 | 62 | 122 | 147 |

The MDAnalysis R condition completed on December 3 with 636/833/953 passes,
zero infrastructure failures, zero provider-pending outcomes, and one invalid
generation retained in the denominator. The paper-ready Original-versus-D1
table and repair increments are in
[the synchronized draft package](../../evidence/overleaf-draft-2026-11-27/).

These results measure **native acceptance**: the audience writes both the
program and its assertions, and the configured executor checks them. They are
not accuracy measurements under an independent hidden oracle. Missing cells are
not zeroes.

## 4. Live, prepared, and blocked work

### 4.1 Condition matrix

`Active` means a paid worker is running. `Queued` means an immutable package is
admitted behind a dependency/capacity gate. `Prepared` means preparation passed
twice with zero provider calls but the package is not admitted to a live queue.
`Development` means no executable treatment exists yet.

| Bank | O | R | A | H | RA | RH | AH | RAH |
|---|---|---|---|---|---|---|---|---|
| RDPro Java | Complete | Complete | Complete (v2); v3 reconciliation waiting | Development | Active | Development | Development | Development |
| RDPro Scala | Complete | Complete | Waiting final successor | Development | Waiting final successor | Development | Development | Development |
| SedonaDB | Complete | Complete | Development | Development | Development | Development | Development | Development |
| MDAnalysis | Complete | Complete | Waiting final successor | Active | Waiting final successor | Active | Waiting final successor | Waiting final successor |
| tslearn | Queued | Queued | Waiting successor | Development | Waiting successor | Development | Development | Development |
| mir\_eval | Complete | Complete | Queued | Complete | Queued | Queued | Queued | Queued |
| Thumbnailator | Complete | Complete | Queued | Queued | Queued | Queued | Queued | Queued |

### 4.2 Active controller and dependency order

At the guide snapshot, global controller **v6**, PID `2880456`, enforces at
most three paid provider streams. Its state is:

`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/resume-2026-12-03-parallel-downstream-v6/STATE.json`

The three active streams are:

1. RDPro Java RA in the external lane; Thumbnailator RH follows it.
2. MDAnalysis H, PID `2884793`.
3. MDAnalysis RH, PID `2884797`.

The controller defers additional work rather than opening a fourth stream.
Its verified schedule contains 14 jobs:

```text
MDAnalysis H                                      active
MDAnalysis RH                                     active
mir_eval RH -> A -> RA -> AH -> RAH              deferred for capacity
tslearn O -> R -> Thumbnailator H                 deferred for capacity
Thumbnailator A -> RA -> AH -> RAH                waits for H and RH
```

The separate external lane is:

```text
RDPro Java RA -> Thumbnailator RH
```

After all admitted controllers and the two earlier successors finish, the final
zero-call watcher at
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/final-alias-follow-on-2026-12-03-v2`
runs:

```text
RDPro Scala A -> RA
MDAnalysis A -> RA -> AH -> RAH
```

These are two parallel lanes, sequential within each library. Watcher PID
`2929111` is currently `waiting_for_all_predecessors` with zero provider calls.

The serial waiter and controllers v1-v5 are superseded evidence. Do not restart
them. The v6 supervisor owns the live MD process groups, so replacing it while
they run would risk duplication or termination. Follow-on work must wait for a
safe terminal handoff.

A sealed zero-call successor waits at
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/tslearn-source-hint-follow-on-2026-12-03-v4`.
It cannot replace or stop v6. After a verified v6 terminal state, it runs
tslearn A then RA, sends one reviewed source-hint authoring request, executes
four paired controls, and stops before hint installation or H evaluation.

RDPro Java Alias-only currently has a complete v2 repair-evaluator result, while
the active RA arm uses v3 diagnostic compaction. Treat its R0 evidence separately
and do not pool R1/R2 until the matched v3 A run completes. Its zero-call watcher
is PID `2915191` in
`.../review_snapshot/operator/rdpro-java-alias-v3-follow-on-2026-12-03-v1`.
It waits for verified terminal completion of both v6 and the external lane before
starting, so it cannot create a fourth paid stream.

### 4.3 Validated treatments not yet in the live controller

| Library | Validated treatment | Executable evidence | Current gate |
|---|---|---|---|
| Thumbnailator | 7 aliases in 3 files | A/RA/AH/RAH exact-221 package; merged hint runtime passed forwarding, error, trigger and non-trigger controls | Already queued in v6 after H/RH |
| tslearn | 1 alias, `get_cached_datasets` | A/RA exact-354 package plus zero-call eight-execution preflight; treatment hash `503d6a28...` | Sealed successor waits for v6, then runs A/RA before the separately gated hint request |
| RDPro Scala | 3 aliases: raster width, height and total tiles | Exact-261 A/RA package `rdpro-scala-alias-arms-freeze1`; manifest `7526ef80...` | Prepared in the offline follow-on queue |
| MDAnalysis | 1 alias, `calculate_range_length` | Exact-1,514 A/RA/AH/RAH package `mdanalysis-alias-hint-arms-freeze2`; merged alias+hint controls passed; manifest `5a0d1b81...` | Prepared in the offline follow-on queue |

Proposal counts are not treatment counts. Static salvage found many rebindable
proposals, but only the aliases above have all required executable receipts.
Rejected proposals remain evidence and never enter a condition runtime.

The original sealed non-admitted queue is
`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/offline-alias-follow-on-2026-12-03-v1`
(manifest SHA `54366316...`). It records `launch_authorized=false`: these arms
cannot start from that record. The separately validated tslearn and final alias
watchers now provide their fail-closed terminal handoff and cap enforcement.

### 4.4 Source-hint, D2, and independent-task readiness

- **Source hints.** Read-only salvage found no installable current hint for
  RDPro Java, RDPro Scala, tslearn, or SedonaDB. A later source-grounded authoring
  pass found exactly one safe unsent tslearn request. It targets the actual
  `check_dims` failure and a proven formatted message-only patch. It remains
  queued behind the three-stream cap; no source is edited until the response
  passes trigger, corrected-call, valid-call, and different-error controls.
- **D2.** `freeze-d2` and `verify-d2` are implemented and tested. No real D2 has
  been authored, frozen, or evaluated. Development and held-out IDs, private
  paths, fixtures, and artifact hashes must be disjoint. A sanitized proposal
  assigns each microbenchmark to development and its library's puzzle to held-out
  evaluation, but no assignment or freeze is approved. MDAnalysis, tslearn, and
  mir\_eval also need separate packaging and repeat validation before freezing.
- **Independent tasks.** Twelve current-source candidates now cover one
  microbenchmark and one puzzle per library. Every candidate passed reference,
  wrong-output, and no-target controls twice with zero provider calls. Private
  answers remain cluster-only. The candidates are not approved, frozen, or
  audience-evaluated, so their admissible denominator remains zero. Review the
  [main checklist](../../evidence/independent_bank_candidates/2026-12-03-current-source-v1/REVIEW_CHECKLIST.md),
  the [micro expansion](../../evidence/independent_bank_candidates/2026-12-03-micro-expansion-v1/REVIEW_CHECKLIST.md),
  and the [D2 split proposal](../../evidence/d2_split_readiness/2026-12-03/README.md).

## 5. Inputs, fairness, and evidence boundaries

| Inspect | Evidence |
|---|---|
| Pinned source versions and public baseline trees | [STUDY_LOCK.json](STUDY_LOCK.json) |
| Current RDPro bank and exclusions | [SELECTED_APIS.json](review/raptor-scope/strict-no-wrappers/SELECTED_APIS.json) |
| RDPro original-document mappings | [Original-document manifest](review/raptor-scope/strict-no-wrappers/original-docs/manifest.json) |
| Current operational results and receipt rules | [Live tracker](../../evidence/LIVE_EXPERIMENT_TRACKER_2026-11-27.md) |
| Executable alias evidence | [Alias salvage evidence](../../evidence/alias_salvage/) |
| Source-hint admission rules and blockers | [Hint salvage evidence](../../evidence/source_hint_salvage/README.md) |
| D2 split and freeze requirements | [D2 guide](../../docs/D2_DEVELOPMENT.md) |
| Independent public contracts and redacted controls | [Candidate evidence](../../evidence/independent_bank_candidates/2026-12-03-current-source-v1/) |
| Actual audience exposure and execution | Per-round request, response, program, stdout/stderr, usage, and result receipts on the cluster |

Original-development failures may be used to build resources, but held-out
tasks and private oracle answers may not. A treatment proposal is not a control.
Aliases require executable behavioral equivalence; hints require a message-only
source patch plus four paired controls; a merged runtime requires its own tests.
All conditions bind exact source, bank, documentation, treatment and evaluator
hashes.

## 6. Branches and isolation

Shared evaluator code and review evidence are on:

`evaluation/2026-11-29-evaluator-recovery`

The six library repositories retain public study branches for Original,
README-only, Alias-only, Error-Hints-only, and Combined versions. A branch name
does not prove that a treatment is installed. The installation/runtime receipt
and frozen evaluation specification are authoritative.

Each live condition has a separate output root and lock. Never switch or modify
a source checkout underneath a running evaluator. Existing measured branches
and rejected development artifacts are preserved. New protocol or treatment
bytes require a new namespace; they are never appended to a frozen result.

## 7. Locations

| Purpose | Location |
|---|---|
| Current release worktree | `/Users/clockorangezoe/.codex/worktrees/aideal-evaluator-release/AIDEAL_workflow` |
| Canonical local project | `/Users/clockorangezoe/Documents/phd_projects/code/geoAI/AIDEAL_workflow` |
| Local experiment workspace | `/Users/clockorangezoe/Documents/phd_projects/code/geoAI/AIDEAL_WORKSPACE/03_Experiments/2026-11-17-latest-stable-canonical` |
| Cluster study | `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical` |
| GitHub evaluator branch | `https://github.com/ZhuochengShang/AIDEAL/tree/evaluation/2026-11-29-evaluator-recovery` |

The cluster is authoritative for live attempts and private oracle material.
GitHub contains code, public/redacted evidence, and timestamped status records.
The local workspace is for review; copying a cluster checkpoint does not make a
Mac runtime compatible with it.

## 8. Monitoring commands

Do not rerun a launcher. Read the controller and external-lane states:

```bash
ssh lab 'python3 -m json.tool \
  /home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/resume-2026-12-03-parallel-downstream-v6/STATE.json'

ssh lab 'python3 -m json.tool \
  /home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/missing-matrix-readiness-2026-12-03-v2/LANE_STATE.json'
```

Print active result prefixes without changing them:

```bash
ssh lab 'python3 - <<'"'"'PY'"'"'
import json
from pathlib import Path

results = {
    "MDAnalysis H": Path("/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/remaining-repairs-2026-11-29-v4h-canonical-19cc8ca/mdanalysis-1514-h-v3-canonical-19cc8ca/error_hints/result.json"),
    "MDAnalysis RH": Path("/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/missing-matrix-2026-12-03-v2/mdanalysis/readme_error_hints/result.json"),
    "RDPro Java RA": Path("/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/missing-matrix-2026-12-03-v2/rdpro_java/readme_alias/result.json"),
}
for name, path in results.items():
    if not path.exists():
        print(name, "not started")
        continue
    result = json.loads(path.read_text())
    print(name, len(result["rows"]), "/", result["selected"],
          result["cumulative_passes"], result["terminal_counts"],
          "complete:", result["complete"])
PY'
```

Inspect live identities without stopping them:

```bash
ssh lab 'ps -p 2880456,2884793,2884797,2840772,2840773 \
  -o pid=,ppid=,etime=,state=,args='
```

PIDs are snapshot aids; state files and PID start-time receipts are the identity
checks. If a process ends, inspect its completion/failure receipt before taking
any action. Never infer failure from an exited PID alone.

## 9. How to inspect one task

For one condition/API chain, review in this order:

1. The frozen spec and `LAUNCH.json`: exact source, bank, docs, treatment,
   evaluator, model, fixtures and repair policy.
2. `apis/<identity-hash>/round_00`: exact prompt, response, program, model usage,
   build/run/check output and public diagnostic.
3. `round_01` and `round_02`: the complete previous program, distilled public
   feedback, repair prompt, new output and checked result.
4. The unit `result.json`: logical round, outcome, hashes, time and tokens.
5. The arm `result.json` and `completion.json`: fixed denominator, cumulative
   passes, terminal categories and integrity receipt.

`ROUND.json.logical_round` is authoritative. Provider transport retries remain
inside one logical round. A partial `result.json` is useful for monitoring but
cannot enter a paper table.

## 10. Reporting and admission rules

For each library and condition, report:

- selected and completed targets;
- R0 passes, new R1 repairs, new R2 repairs, and cumulative R2 passes;
- microbenchmarks and puzzles separately;
- fail-to-pass recoveries and pass-to-fail regressions for matched pairs;
- failure category, input/output tokens, provider calls/retries, model time, and
  build/run/check time; and
- exact source, document, treatment, bank, evaluator and model identities.

A row enters the main paper only when:

1. `completion.json` reports complete for the exact frozen denominator;
2. infrastructure and provider-pending counts are zero;
3. the launch, bank, source, treatment and evaluator hashes match;
4. the result uses the current model/protocol cohort; and
5. no held-out task informed its own resource development.

Historical, partial, rejected, unsupported, and proposal-only artifacts remain
visible evidence but do not fill missing cells. Native-hint controls prove source
behavior, not audience improvement. README authoring coverage proves neither
documentation correctness nor task success.
