# AIDEAL complete experiment roadmap

This roadmap covers the full study, including work that remains after the current cluster queue finishes. Status is verified on December 16, 2026. The completed native manifest contains **36/56 conditions**. Native acceptance, independent task accuracy and revised-document evaluation answer different questions and need separate result tables.

## 1. Read the experiment labels

| Label | Meaning |
|---|---|
| Original | The pinned library’s existing documentation and source. |
| D1 | The first generated README, frozen before evaluation. |
| D2 | A later README revised using separate development failures and source diagnosis. |
| R0 | The initial audience program. |
| R1 | The first repair of that program after checked failure. |
| R2 | The second repair if failure remains. Stop immediately after a pass. |
| R3 | One additional repair in a separate follow-up on eligible Original/D1 failures. |

D1 and D2 describe documentation versions. R0–R3 describe attempts to solve a task. The audience repairs its program during a chain while the documentation, aliases and embedded hints stay fixed.

## 2. Conditions used throughout the comparison

The first five rows are the primary study. The last three are pairwise ablations. Every condition uses matched tasks, fixtures, model settings and execution checks within its comparison.

| Role | Condition | README | Aliases | Embedded hints |
|---|---|---|---|---|
| Primary | O · Original | Original | No | No |
| Primary | R · README only | D1 | No | No |
| Primary | A · Aliases only | Original | Yes | No |
| Primary | H · Hints only | Original | No | Yes |
| Primary | RAH · Combined | D1 | Yes | Yes |
| Pairwise | RA · README + aliases | D1 | Yes | No |
| Pairwise | RH · README + hints | D1 | No | Yes |
| Pairwise | AH · Aliases + hints | Original | Yes | Yes |

## 3. Every study, its question and its progress

| Study or prerequisite | Question | Conditions and resource versions | Tasks and evaluation | Current result status | Work remaining |
|---|---|---|---|---|---|
| **A. Inventory and execution controls** | Which public APIs belong to the study, and can the configured library run correctly? | Pinned source, original documentation, fixtures and runtime | Owner-qualified APIs, documented-coverage mapping, known-correct and deliberately incorrect controls | Current manifests cover **2,814 targets across seven language banks in six libraries** | Preserve input bindings. Repeat affected controls when source, fixtures or executor changes. |
| **B. Resource development and validation** | Can AIDEAL construct useful documentation, aliases and embedded guidance? | D1, executable aliases, source-embedded hints and development error memory | Source-grounded proposals, README examples and paired behavior controls | D1 exists for all banks. Alias conditions are completed or admitted. RDPro and tslearn still lack validated hints for their remaining conditions. | Validate supported hints, record alias exposure and actual calls, test README examples, preserve proposal and validation evidence. |
| **C. Original versus generated documentation** | Does generated documentation improve initial use and repair? | **O versus R**, using Original versus frozen D1 | Native API programs at **R0 → R1 → R2** | **14/14 bank-condition runs complete**. Native acceptance, round gains, time and tokens are available. | Interpret matched gains and regressions. Continue the independent comparison in Study F. |
| **D. Main resource ablation** | What do aliases, hints and their combinations contribute? | All **eight conditions** above, with the same frozen D1 | Native API programs at **R0 → R1 → R2** | **36/56 total conditions complete**, including Study C. Eight are active/queued and 12 need validated hints. | Finish admitted conditions. Validate the missing hints. Audit actual treatment exposure. Qualify RDPro repair-protocol differences. |
| **E. Repair-depth follow-up** | How much additional recovery does a third repair provide? | O and R, retaining Original/D1 and prior program history | **R3 only**, for eligible programs still failing after R2 | **10/14 groups complete**. At the saved checkpoint, 940/2,061 eligible cases were checked. | Finish RDPro Scala and MDAnalysis. Report incremental gain and cost separately from the main R2 results. |
| **F. Independent microbenchmarks and puzzles** | Do resources improve correctness on fixed tasks rather than only the audience’s own examples? | The same **eight conditions**, using frozen Original/D1, aliases and hints | Separate microbenchmark and puzzle banks, fixed inputs and independent expected outputs, **R0 → R1 → R2** | **17 checked microbenchmark candidates cover 16 APIs**, plus six puzzle candidates. A separate two-task Thumbnailator pilot completed four initial runs. | Expand and independently review the bank, freeze held-out tasks, then run every condition. Full six-library independent results remain pending. |
| **G. Deep-dive README revision** | Can source-informed revision correct the weaknesses of D1? | Build **D2** from designated development failures after repair | Diagnose failed uses and source contracts, revise affected entries, execute examples | No completed full-library D2 study is available | Keep held-out failures out of development. Validate and freeze the revised document and record exactly what changed. |
| **H. Fresh D1 versus D2 evaluation** | Does revised documentation improve fresh task solutions? | Two pairs, **README only D1/D2** and **Combined D1/D2** | Same held-out micro/puzzle tasks and repair policy, fresh **R0 → R1 → R2** programs | **Pending for all six libraries** | Run after Study G and task-bank freezing. Keep aliases and hints identical within the Combined pair. Reuse eligible matched D1 results without double-counting them. |
| **I. Failure, resource and reproducibility analysis** | Why do outcomes change, and what does each improvement cost? | Every completed comparison, with exact resource versions | Per-attempt prompts, code, diagnostics, categories, repair transitions, tokens and timing | Current CSVs cover all 36 completed native conditions, with separate third-repair evidence | Extend exports as conditions finish. Separate development cost, evaluation cost and elapsed queue time. Publish only verified comparable results. |

**Study D includes Study C.** They are separate questions, but their shared Original and README-only runs are counted once. Completing all 56 native conditions will finish the native matrix. It will leave the independent task study and D2 follow-up to complete.

## 4. Dependencies from beginning to end

```mermaid
flowchart TD
  A[Pin source, APIs, original docs and fixtures] --> B[Validate execution and input contracts]
  B --> DEV[Development evidence and source diagnosis]
  DEV --> RES[Generate and validate D1, aliases and embedded hints]
  RES --> N[Native evaluation<br/>8 conditions · R0 to R2]
  N --> R3[Separate Original/D1 third-repair follow-up]
  B --> BANK[Author and independently review<br/>microbenchmarks and puzzles]
  BANK --> FREEZE[Freeze held-out tasks and independent checks]
  RES --> I[Independent evaluation<br/>8 conditions · R0 to R2]
  FREEZE --> I
  DEV --> FIX[Designated development failures after repair]
  FIX --> D2[Deep-dive revision, validate examples and freeze D2]
  D2 --> F[Fresh D1/D2 comparison<br/>README only and Combined · R0 to R2]
  FREEZE --> F
  RES --> F
  N --> REPORT[Compare outcomes, failures, tokens and timing]
  R3 --> REPORT
  I --> REPORT
  F --> REPORT
```

Development error memory records categorized failures, attempted fixes and validated outcomes. It supports investigation and resource construction. Cross-trial held-out evaluation history must remain excluded from this development memory. Embedded hints are installed in the library and enter the repair feedback only when execution reaches the corresponding diagnostic.

## 5. Progress by library

The native completion counts below refer to Study D. Every bank has finished its O/R comparison. Live prefixes come from the December 16 snapshot at 11:53:47 a.m. Pacific, rounded to 11:54 a.m., and remain separate from final results.

| Library bank | Native matrix | Current native work | Third-repair follow-up | Independent tasks | D2 and fresh follow-up |
|---|---|---|---|---|---|
| RDPro Java · 69 APIs | **4/8** · O, R, A, RA | Four hint conditions need validation | **Complete** for O/R | Candidates prepared, full comparison pending | Pending |
| RDPro Scala · 261 APIs | **4/8** · O, R, A, RA | Four hint conditions need validation | **240/433** eligible cases checked | Candidates prepared, full comparison pending | Pending |
| SedonaDB · 217 APIs | **2/8** · O, R | A **75/217** chains finished. H, RA, RH, AH, RAH queued | **Complete** for O/R | Checked geometry candidates, full comparison pending | Pending |
| MDAnalysis · 1,514 APIs | **6/8** · O, R, A, H, RA, RH | AH **7/1,514** and Combined **78/1,514** chains finished | **216/1,144** eligible cases checked | Checked molecular geometry candidates, full comparison pending | Pending |
| tslearn · 354 APIs | **4/8** · O, R, A, RA | Four hint conditions need validation | **Complete** for O/R | Candidates prepared, full comparison pending | Pending |
| mir_eval · 178 APIs | **8/8 complete** | Native matrix finished | **Complete** for O/R | Candidates prepared, full comparison pending | Pending |
| Thumbnailator · 221 APIs | **8/8 complete** | Native matrix finished | **Complete** for O/R | Two-task pilot complete, full comparison pending | Pending |

The full independent bank has assignments for all 2,814 APIs. Another **2,798 targets lack a checked independent microbenchmark candidate**. Candidate validation and independent review are distinct steps. The puzzle bank’s final size and reviewed coverage also remain to be frozen.

## 6. Results that can be reported now

| Finding | Current evidence | Limit on the conclusion |
|---|---|---|
| Generated documentation produces mixed effects | After two repairs, O accepts **1,777/2,814** targets and D1 accepts **1,786/2,814**. There are 288 gains and 279 regressions. | These are native acceptance results with one trial per API. A small net gain conceals many changed outcomes. |
| Repair contributes substantial recovery | In the five banks with complete third-repair groups, repairs one, two and three add **398, 161 and 98** passes. | Two repairs account for 85.1% of recovery observed through the third, but the third still adds 4.7 percentage points across these trials. Two banks remain unfinished. |
| Treatments need exposure checks | MDAnalysis Generated + aliases exposes an alias description to only one target. Thumbnailator’s four hint conditions emit no embedded hint. | Higher counts alone do not establish that reading an alias or hint caused the change. |
| Independent validation has begun | The separate Thumbnailator pilot has **4/4 initial accepted runs** over two tasks and two documentation conditions. | Both documents pass the same two task formulations around one resizing API. This is a tie, not evidence that either document is better. D2 remains untested. |
| D2 remains unmeasured | No full-library revised-README comparison has completed. | Ordinary R1/R2 program repairs cannot fill D2 result cells. |

## 7. What finishes next

The admitted MDAnalysis conditions were estimated at **40–56 more hours**, around December 18, and SedonaDB at **12–19 hours**, into December 17, from the 11:44 a.m. planning estimate. The 11:54 a.m. snapshot shows further progress without a new completion. The remaining third repair needs approximately **15.6 available worker-hours plus queue time**. These estimates assume continued API availability and similar throughput.

A finish date for the **whole study** remains unavailable because the 12 missing hint conditions, full independent task bank and D2 validation still have unmeasured dependencies. The next complete milestone is the admitted native queue, which would bring the matrix to **44/56**, followed by supported hint conditions, independent evaluations and the fresh D2 comparison.

For every run, preserve the exact prompt and selected context, generated code, execution request, output, diagnostic, failure category, repair outcome, provider attempts, token counts and resource-version bindings. Report recorded model/execution work separately from launch-to-finish elapsed time. Development proposals and controls need their own accounting.

[Detailed results, timing and estimates](progress-2026-12-16.md) · [Completed-condition manifest](../CURRENT_RESULT_SOURCES.csv) · [Round resources](../ROUND_RESOURCES.csv) · [Independent bank](../../independent_bank_candidates/2026-12-16-parallel/README.md) · [Failure and repair export](failure-recovery.csv)

[Latest live status](live-progress-current.json) · [Audited example programs and diagnoses](../EXACT_CASE_AUDIT.json)
