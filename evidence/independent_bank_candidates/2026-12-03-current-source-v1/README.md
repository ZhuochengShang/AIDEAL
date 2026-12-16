# Current-source independent-bank candidates

This directory records the **public contracts** and redacted validation summary
for nine candidates across six libraries. Private fixtures, reference programs, wrong-output
programs, no-target programs, and exact oracle answers remain in the lab
namespace named by `CONTROL_SUMMARY.json`; they are not audience inputs and are
not copied into this repository.

| Library | Candidate | Kind | Difficulty | No-provider controls |
|---|---|---:|---:|---:|
| RDPro | raster bounds and tile count | puzzle | medium | 3 x 2 clean runs |
| SedonaDB | SQL polygon area | puzzle | easy | 3 x 2 clean runs |
| MDAnalysis | coordinate distances; alpha-carbon structure summary | micro + puzzle | easy + medium | 6 x 2 clean runs |
| tslearn | DTW distance; DTW nearest-neighbor classification | micro + puzzle | easy + medium | 6 x 2 clean runs |
| mir_eval | beat F-measure; note-transcription report | micro + puzzle | easy + medium | 6 x 2 clean runs |
| Thumbnailator | aspect-ratio-preserving fit | puzzle | easy | 3 x 2 clean runs |

For each case, the reference program had to execute, satisfy the private oracle,
reach every required API, and avoid every forbidden API. The wrong-output
program had to execute and reach the target while failing the oracle. The
no-target program had to produce the correct output while failing the required
API check. All 54 control executions passed these role-specific expectations;
no model or provider call occurred.

These artifacts are **candidate prerequisites**, not a completed bank. They
still require human review and freezing before any audience evaluation. One
additional Thumbnailator candidate expands its current-source authoring pool
beyond the earlier two-case pilot, but it has not been evaluated by an audience
model. Failed preparation namespaces from earlier candidate revisions remain
separate and are never scored.

Review the candidates with the [Markdown checklist](REVIEW_CHECKLIST.md) or the
[print-friendly HTML checklist](REVIEW_CHECKLIST.html). Both remain explicitly
unapproved and contain no private oracle answers.
