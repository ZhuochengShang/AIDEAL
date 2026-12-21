# tslearn · Automatic hint validation

**Development check, 21 December 2026.** A single Gemini 3.1 Flash-Lite request produced a candidate for `tslearn.utils.utils.check_dims` in tslearn 0.10.0. The prompt included the actual array shapes. The recorded request used 3,510 input tokens and 264 output tokens. The validation used no additional model calls.

The fit set contained eight series with 40 samples each. The query set contained four series with 32 samples each. For this Euclidean search, the program had to match the sampling dimensions. The automatic proposal appended eight zeros to each query with `np.pad(X2, ((0, 0), (0, 8), (0, 0)))`. The isolated patch appended the following instruction to the existing exception.

> Pad the query array with zeros along the time axis to match the length of the fitted data.

| Test | Original | Isolated change |
|---|---|---|
| Incompatible dimensions | ValueError | Same exception plus the hint |
| Corrected query | Passed | Same result |
| Separate valid query | Passed | Same result |
| Unrelated failure | Original diagnostic | Unchanged diagnostic |

## When is the advice appropriate?

The independent check computed the two closest training series with Euclidean distance using Python's `math.dist`. Five extension modes and nine placements of the eight extra samples gave 45 variants. Across 180 queries, all 360 returned distances agreed to within 9 × 10⁻¹⁶ and every pair of neighbor indices matched. The 45 variants reuse four queries.

The first neighbor for each query depended on the data assumption. Appending zeros returned indices **7, 1, 5, 1**. Repeating the final value returned **7, 0, 6, 3**. Zero padding makes the input executable. A developer still needs to decide whether zeros represent the missing observations. This proposal alone supplies no estimate of an improvement in task success.

The frozen evaluation scores remain unchanged. A validated exception message does not count as an evaluated configuration. The four hint configurations require separate trials under original and generated documentation, each with and without aliases.

The offline launcher verified both isolated runtime copies and all four configurations on the same 354 targets each. This covered 1,416 planned trials with zero audience calls and zero measured outcomes.
