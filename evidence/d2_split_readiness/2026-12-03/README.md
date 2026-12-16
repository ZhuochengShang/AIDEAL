# D2 split readiness, 2026-12-03

Every current library now has two distinct current-source public cases: one
microbenchmark and one puzzle. This resolves the earlier candidate-count gap,
but no contamination-safe D2 split is ready to freeze. The cases still require
explicit human approval, separate development and held-out freezes, and a
recorded split assignment.

This re-audit made zero provider, authoring, checker, and evaluation calls. It
uses the existing twice-validated candidate receipts and exposes no private
fixture, answer, checker, or control-program content.

## Current decision

| Library | Public micro case | Public puzzle case | Packaging | D2 split |
|---|---|---|---|---|
| RDPro | `rdpro_tile_id_at_pixel_01` | `rdpro_raster_bounds_and_tiles_01` | Separate candidate packages | Blocked |
| SedonaDB | `sedonadb_point_distance_01` | `sedonadb_polygon_area_01` | Separate candidate packages | Blocked |
| MDAnalysis | `mdanalysis_pair_distances_01` | `mdanalysis_ca_structure_summary_02` | One combined candidate package | Blocked |
| tslearn | `tslearn_dtw_distance_01` | `tslearn_dtw_nearest_neighbor_02` | One combined candidate package | Blocked |
| mir_eval | `mir_eval_beat_f_measure_01` | `mir_eval_note_transcription_report_02` | One combined candidate package | Blocked |
| Thumbnailator | `thumbnailator_scale_dimensions_01` | `thumbnailator_fit_dimensions_02` | Separate candidate packages | Blocked |

All twelve public cases have reference, wrong-output, and no-target controls
that passed twice with zero provider calls. Those controls establish checker
behavior, not human approval, bank freezing, or a development/held-out role.
The case IDs and kinds are distinct in every row.

For MDAnalysis, tslearn, and mir_eval, the two cases currently share one
candidate package. They must be repackaged into two separately validated and
reviewed banks before either can be frozen for a split. RDPro, SedonaDB, and
Thumbnailator already have separate candidate packages, but they still lack
human review receipts and freezes.

## Proposed assignment for review

The following table is a sanitized proposal, not an active assignment. It uses
the focused micro case for D2 development and preserves the broader puzzle as
held-out evaluation. A human reviewer may reverse or reject any row.

| Library | Proposed development case | Proposed held-out case | Status |
|---|---|---|---|
| RDPro | `rdpro_tile_id_at_pixel_01` | `rdpro_raster_bounds_and_tiles_01` | Proposed only |
| SedonaDB | `sedonadb_point_distance_01` | `sedonadb_polygon_area_01` | Proposed only |
| MDAnalysis | `mdanalysis_pair_distances_01` | `mdanalysis_ca_structure_summary_02` | Proposed only; separate packaging required |
| tslearn | `tslearn_dtw_distance_01` | `tslearn_dtw_nearest_neighbor_02` | Proposed only; separate packaging required |
| mir_eval | `mir_eval_beat_f_measure_01` | `mir_eval_note_transcription_report_02` | Proposed only; separate packaging required |
| Thumbnailator | `thumbnailator_scale_dimensions_01` | `thumbnailator_fit_dimensions_02` | Proposed only |

No held-out case, diagnostic, or private evidence may be supplied to the D2
author. The proposal becomes an assignment only after the public contract and
corresponding private evidence are reviewed, the development and held-out
banks are frozen separately, and a hash-bound split receipt records the roles.

## Remaining D2 gates

Candidate coverage alone does not satisfy `workflow.d2_freeze`. A
`ready_to_freeze` contract also requires:

1. explicit human approval and two verified freezes for the disjoint banks;
2. a recorded development/held-out assignment with disjoint case IDs and
   private artifacts;
3. completed D1 development R0--R2 failure evidence;
4. the exact D2 authoring prompt, request, response, model, and usage receipts;
5. a candidate D2 document stored separately from D1;
6. passed README example checks and library build checks; and
7. proof that held-out IDs, failures, answers, and private paths were absent
   from every D2 authoring artifact.

The broad native API banks do not replace these requirements. They measure
native acceptance and do not supply the independent private evidence required
by the D2 contract. Historical banks also use different sources, documents,
prompts, or protocols and remain separate.

## Smallest safe next step

Review each public case and its private evidence. Repackage the combined
MDAnalysis, tslearn, and mir_eval candidates into one-case banks and rerun their
three controls twice because the candidate fingerprints will change. Then
approve and freeze each development and held-out bank separately and record the
final assignment. Only after that may D1 development failures be used to author
D2. Do not reuse a held-out failure in its own revision.

Machine-readable status: [READINESS.json](READINESS.json).
