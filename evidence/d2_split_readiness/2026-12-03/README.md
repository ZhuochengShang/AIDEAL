# D2 split readiness, 2026-12-03

No current library has a contamination-safe D2 split ready to freeze. This
audit made zero provider, authoring, checker, and evaluation calls and emitted
no split contract. A placeholder contract would be misleading because
`workflow.d2_freeze` requires real, immutable artifacts at every stage.

## Current decision

| Library | Current-source independent candidates | Development bank | Held-out bank | D2 split |
|---|---:|---:|---:|---|
| RDPro | 1 puzzle | 0 | 0 | Blocked |
| SedonaDB | 1 puzzle | 0 | 0 | Blocked |
| MDAnalysis | 1 micro | 0 | 0 | Blocked |
| tslearn | 1 micro | 0 | 0 | Blocked |
| mir\_eval | 1 micro | 0 | 0 | Blocked |
| Thumbnailator | 1 new puzzle | 0 | 0 | Blocked |

Each current candidate passed its reference, wrong-output, and no-target
controls twice, but remains pending human review. One case cannot serve as both
the development and held-out case because IDs, oracle paths, fixture paths, and
their hashes must be disjoint.

The broad native API banks do not fill this gap. They measure whether an
audience-written example is natively accepted; they do not provide the private
reference, independent oracle, wrong-output, and no-target artifacts required
by the D2 contract. RDPro's historical 32-case bank uses older source,
documentation, prompts, and protocol. Thumbnailator's prior two-case pilot is
held-out O/D1 evidence, not an independent D2-development bank.

## Other missing D2 artifacts

Even after a split exists, `ready_to_freeze` requires all of the following:

1. completed D1 development R0--R2 failure evidence;
2. the exact D2 authoring prompt, request, response, model, and usage receipts;
3. a candidate D2 document stored separately from D1;
4. passed README example checks and library build checks; and
5. a frozen held-out bank that was never exposed to the D2 author.

The current evidence contains zero real D2 documents, zero frozen held-out D2
banks, and zero admissible D2 tasks. Therefore R, RA, RH, and RAH D2 follow-ups
remain blocked. O, A, H, and AH do not need separate D2 arms because they do not
enable the generated-README factor.

## Smallest safe next step

For each library, prepare at least one reviewed development case and one
different reviewed held-out case, with distinct private artifacts. Freeze the
two banks before any D2 authoring. Run D1 on the development bank, author and
validate D2 only from that evidence, then populate the versioned contract and
start fresh held-out programs in a new namespace. Do not reuse D1 audience
programs or a held-out failure in its own revision.

Machine-readable status: [READINESS.json](READINESS.json).
