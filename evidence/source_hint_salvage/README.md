# Source-embedded hint salvage (2026-12-03)

This namespace records a zero-provider, read-only salvage pass for the currently
blocked Error Hints conditions. The pass used the exact pinned source revisions,
the existing Original-development failure previews, any recorded native-hint
proposals and validations, and supplemental current-run receipts. It did not
call a model, execute a library program, edit source, install a treatment, or
start an evaluation.

## Result

| Bank | Pinned revision | Supported current failures | Rebound proposals | Validated hints | Evaluation admission | Blocker |
|---|---|---:|---:|---:|---|---|
| RDPro Java | `547f7f912131a8032f6b5d26991415a5faf05cef` | 0 | 0 | 0 | Blocked | No Original-development failure reaches a supported existing literal exception path. |
| RDPro Scala | `547f7f912131a8032f6b5d26991415a5faf05cef` | 0 | 0 | 0 | Blocked | No Original-development failure reaches a supported existing literal exception path. |
| tslearn | `f6072f237313d610413359ecc899cdb9038f4b7e` | 0 | 0 | 0 | Blocked | No Original-development failure reaches a supported existing literal exception path. |
| SedonaDB | `751453f04cd6e09842adf3073b2b3dac7d1777bc` | 0 | 0 | 0 | Blocked | The registered SQL bank has no verified source-function failure preview to promote. |

The recorded intake dispositions explain the zero counts. RDPro Java contains
56 failures without a supported source exception frame and 13 recorded passes.
RDPro Scala contains 232 failures without such a frame, 19 oversized native
records and 10 passes. tslearn contains 142 failures without such a frame, 219
passes, one timeout and one provider failure. The full lists and bound
supplemental evidence are in the per-bank receipts.

RDPro's later R0--R2 completion receipts are bound as supplemental current-source
evidence, but they are not silently promoted into development cases. The observed
local runtime sites are implicit null failures, assertions or `require` guards;
the one direct Scala `throw` uses an interpolated message. None supplies the
literal existing exception path and exact function attribution required by the
current safe patcher. This is a blocker, not a negative evaluation result.

## Admission rule

A package can admit a hint only after all of the following replay successfully:

1. the recorded runtime failure identifies the actual failing function and the
   exact existing exception message in the pinned source;
2. the proposal cites source evidence for the violated requirement and appends
   one concise corrective action to that message only;
3. reconstructing the candidate changes no guard, exception type or valid-path
   behavior; and
4. paired baseline/candidate controls pass for the trigger, corrected caller,
   independent valid caller and different-error caller.

An authoring candidate or unvalidated proposal therefore remains blocked. Only a
successfully replayed four-control validation becomes
`validated_ready_for_installation_review`; installation and evaluation remain
separate operations.

## Evidence

The canonical cluster package is:

`/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/review_snapshot/operator/source-hint-salvage-2026-12-03-v3`

Each local subdirectory contains its cluster manifest and the copied immutable
`READINESS.cluster.json`. The cluster replayed every receipt twice. All four
receipts report `provider_calls = 0`, `library_executions = 0`,
`source_modified = false`, `installation_performed = false`, and
`evaluation_performed = false`.

The reusable implementation is `workflow/source_hint_salvage.py`; the command
line entry point is `scripts/validate_source_hint_salvage.py`; and the isolated
fail-closed tests are in `tests/test_source_hint_salvage.py`.
