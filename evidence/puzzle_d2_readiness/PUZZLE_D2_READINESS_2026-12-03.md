# Puzzle and D2 readiness audit

## What is runnable now

| Library / cohort | Independent task state | Decision |
|---|---|---|
| Thumbnailator, current source | Two held-out cases: one microtask and one puzzle, each with a private oracle, a reference program, a wrong-output control, and a no-target-call control. Original and D1 are distinct. The versioned v4 freeze passed all six controls twice. | Run only the four-unit Original-versus-D1 pilot after global provider admission. Do not present it as a full-library or six-library puzzle result. |
| RDPro, historical cohorts | The reviewed 32-case bank (16 microtasks and 16 puzzles) and the smaller eight-case bank are executable, but they use older source, documents, prompts, and protocol. | Preserve as historical evidence; do not pool with the current-source native study. |
| MDAnalysis, tslearn, mir_eval, Thumbnailator, historical portable pilots | One old portable task per library passed its old adapter/runtime validation. | Useful only as harness smoke evidence. They are not current-source task banks. |
| SedonaDB | No validated independent puzzle pilot was found. | Not runnable. Author and validate a bank first. |
| RDPro current-source draft candidates | Draft task records exist, but the reviewed set does not have complete executable private oracles and controls. | Draft only; never score or send to an audience model. |

The native API banks currently used for broad R0/R1/R2 measurements are **native acceptance** banks: the audience writes assertions and the harness checks execution markers. They are not substitutes for independent task accuracy.

## Current Thumbnailator pilot

- Namespace: `/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/independent-pilots-2026-12-03/thumbnailator-current-v4-original-vs-d1-r0-r2-admission`
- Arms: `Original README`, `Generated README`
- Held-out cases: `micro_builder_size`, `puzzle_fit_red_image`
- Attempts: R0 plus at most two audience repairs, with documentation fixed within an arm
- Units: 2 arms x 2 cases x 1 trial = 4
- Provider: one external stream; the exact virtual-environment interpreter is pinned
- Study SHA-256: `c2c36999358000737dcb03a8b7f0fb84cde81dde4420fab3342a8af20d0352b3`
- Prepared-state SHA-256: `e498992a23221787cbcf5c9df15ed77b0aac40225deead5096fb3feec213a142`
- State: completed under the global provider-admission controller; completion independently replay-validated

The admitted process (PID `2838944`) exited zero. All four units passed on the
initial audience attempt: Original and D1 each passed one microtask and one
puzzle. No R1/R2 repair, recovery, regression, provider failure, generation
failure, or unresolved outcome occurred. This validates the current evaluator
path on two cases; the sample is too small to support a comparative library
claim.

The earlier v3 namespace is preserved as an infrastructure-only failure. Its provider interpreter was resolved outside the virtual environment. It produced no checked study unit and must never be scored or resumed.

## Bank-authoring and freeze plan for every missing current-source bank

1. **Pin the study identity.** Record the source commit, document hashes, runtime, adapter, model, fixtures, and selected API IDs. A protocol or artifact change creates a new namespace.
2. **Create two disjoint task sets before any model call.** Assign immutable `development_case_ids` and `held_out_case_ids`. Exact IDs must not overlap. Prefer different fixtures and input values even when the two sets exercise the same API.
3. **Author each public task contract.** A microtask targets exactly one canonical API. A puzzle describes an outcome without prescribing a particular call sequence and may target several APIs. Public prompts contain no expected answer or private path.
4. **Implement private evidence for every task.** Store one reference program, one independent oracle, at least one wrong-output control, and at least one no-target-call control. Keep these files out of audience requests.
5. **Run no-provider controls.** The reference must execute, satisfy the oracle, and reach the target. A wrong-output control must execute but fail the oracle. A no-target control must not pass target-use checking. Infrastructure errors do not validate a control.
6. **Review independence.** A second reviewer signs a receipt for task clarity, oracle independence, target attribution, fixture availability, and absence of answer leakage. Do not use an LLM judgment as the correctness oracle.
7. **Freeze twice.** Build two clean freezes from the same inputs. Require both to pass all controls and bind the same logical inputs. Store their file hashes and the canonical `study_sha256`.
8. **Pilot before expansion.** First run a small current-source pilot in a new namespace. Expand only after every result evidence-replays and all denominators are complete.

Suggested staged coverage is a harness pilot, then a reviewed multi-API bank, then one microtask per selected API plus a stratified puzzle set. A task count is not declared until its oracle and all controls pass.

## Contamination-safe D2 contract

```text
Pinned D1 + source + DEVELOPMENT tasks
                     |
              development R0-R2
                     |
       categorized failures and source diagnosis
                     |
       revise selected D1 entries -> candidate D2
                     |
    validate examples and freeze D2 hash/provenance
                     |
                     +-------------------------------+
                                                     |
HELD-OUT tasks, never used above                     |
fresh audience process -> D2 R0 -> R1 -> R2 --------+
```

The D2 author may receive only development failures and their source-grounded context. The D2 receipt must bind:

- D1 document hashes and source revision;
- development-bank hash and immutable development IDs;
- failure-evidence bindings, authoring prompts, model, attempts, and usage;
- revised entry identifiers and the final D2 document hash;
- example/build validation evidence;
- an explicit statement that no held-out task, oracle, failure, or answer was exposed.

Fresh D2 evaluation then uses the held-out bank and a new audience namespace. It must not reuse R0/R1/R2 programs generated under D1. API overlap across development and evaluation is allowed only when the exact task, fixture, and oracle remain disjoint; the stronger option is API-disjoint development and evaluation when the bank is large enough.

For the current two-case Thumbnailator pilot, **D2 cannot be authored from either held-out case**. The pilot may compare Original and D1 only. A valid D2 experiment requires a separate development bank first.

## Where D2 belongs in the ablation

D2 is a revised README, not an alias or error-hint treatment. In a full three-factor design, D2 follow-ups apply only to arms with the README factor enabled:

| Base factors | D2 follow-up |
|---|---|
| Original | none |
| Alias only | none |
| Error hints only | none |
| Alias + error hints | none |
| README | D2 README |
| README + alias | D2 + alias |
| README + error hints | D2 + error hints |
| README + alias + error hints | D2 + alias + error hints |

The current treatment runner does not yet implement the complete eight-arm factorial design. Therefore, a full D2-by-alias-by-hint claim remains blocked even after D2 documents exist.

## Blocking work before a six-library puzzle/D2 result

1. Author and independently validate current-source development and held-out banks for RDPro, SedonaDB, MDAnalysis, tslearn, and mir_eval; expand Thumbnailator beyond its two-case pilot.
2. Add a versioned D2 development driver that writes a new document instead of mutating D1 in place, consumes only development evidence, and emits the D2 provenance receipt above.
3. Add and test the complete eight-arm factorial treatment design, or explicitly narrow the paper to the supported paired/five-arm comparisons.
4. Freeze every runtime, prompt, document, treatment, checker, and bank before paid evaluation.
5. Run small zero-provider and live pilots, review every unresolved outcome, then expand under the global provider-concurrency controller.

Until these steps are complete, placeholders in the paper must remain `Pending`, not zero and not inferred from native-acceptance measurements.

## Current-source candidate update

A deterministic authoring and review framework now separates public contracts
from private oracles and requires reference, wrong-output, and no-target
controls. One current-source candidate for each library passed all three
controls in two clean lab runs with zero provider calls. The public contracts
and redacted hashes are under
`evidence/independent_bank_candidates/2026-12-03-current-source-v1/`.

This removes the initial harness-candidate blocker; it does not remove the bank
coverage or review blocker. The six candidates are pending human review and
freeze, and no audience model has received them. Thumbnailator now has one new
validated candidate in addition to its earlier two held-out pilot cases, but
the new case is not part of the completed four-unit pilot result.

Use the [review checklist](../independent_bank_candidates/2026-12-03-current-source-v1/REVIEW_CHECKLIST.md)
or its [print-friendly HTML version](../independent_bank_candidates/2026-12-03-current-source-v1/REVIEW_CHECKLIST.html)
before preparing any approval receipt or freeze.
