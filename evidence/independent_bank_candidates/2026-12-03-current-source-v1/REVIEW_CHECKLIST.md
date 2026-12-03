# Independent candidate review checklist

**Status: awaiting human review. No candidate is approved or frozen.**

This page contains only public task contracts and redacted fingerprints. Exact
fixtures, oracle answers, and control programs remain in the private lab
namespace. Review those files in place; do not copy their contents into an
audience prompt or this checklist.

## What the controls already establish

| Control | Required observation | What it establishes |
|---|---|---|
| Reference | Executes; oracle passes; required APIs reached; forbidden APIs absent | The task has at least one executable solution accepted by the independent checker. |
| Wrong output | Executes; oracle fails; required APIs reached; forbidden APIs absent | The checker rejects a plausible program that calls the target API but returns an incorrect result. |
| No target | Executes; oracle passes; required APIs not reached; forbidden APIs absent | Correct output alone cannot satisfy the API-use requirement. |

Each candidate passed all three controls twice. These checks establish harness
behavior, not task quality, oracle independence, audience accuracy, or approval.

## Public candidate contracts

| Library | Candidate | Kind / difficulty | Fixture role | Required APIs | Forbidden APIs |
|---|---|---|---|---|---|
| RDPro | `rdpro_raster_bounds_and_tiles_01` | Puzzle / medium | `grid_spec`: raster bounds, tile dimensions, and two query pixels | `RasterMetadata.isPixelInRange`; `RasterMetadata.numTiles` | `AIDEALAliases.pixelInRange`; `AIDEALAliases.totalTiles` |
| SedonaDB | `sedonadb_polygon_area_01` | Puzzle / easy | `polygon_wkt`: one polygon in WKT | `ST_GeomFromText`; `ST_Area` | `shapely.geometry` |
| MDAnalysis | `mdanalysis_pair_distances_01` | Micro / easy | `coordinates`: two corresponding 3D coordinate arrays | `MDAnalysis.lib.distances.calc_bonds` | `numpy.linalg.norm` |
| tslearn | `tslearn_dtw_distance_01` | Micro / easy | `series`: two one-dimensional numeric series | `tslearn.metrics.dtw` | `scipy.spatial.distance` |
| mir_eval | `mir_eval_beat_f_measure_01` | Micro / easy | `beats`: reference beats, estimated beats, and matching window | `mir_eval.beat.f_measure` | `sklearn.metrics.f1_score` |
| Thumbnailator | `thumbnailator_fit_dimensions_02` | Puzzle / easy | `dimensions`: source and maximum output dimensions | `Thumbnails.of`; `Thumbnails.Builder.size` | `Image.getScaledInstance` |

## Redacted evidence bindings

| Library | Candidate SHA-256 | Clean validation 1 | Clean validation 2 |
|---|---|---|---|
| RDPro | `1d505200ca5cfe4051a1cd7717bbdbf56c5e1f0b96d553ad932fc9b2b608278e` | `2ef05da50beb1a5c2b95d04a00b64ba509f0f9ddfb2e10cd50efce8d98287740` | `d381a104f9386b9b0211fc14d1eda72d4cf77829cb761fd1492a65355827662b` |
| SedonaDB | `d92b96b6fdd64a5d8e7fbac3701b76233472cb449999ef3ebf6fbd405cd55fe8` | `fb1ba59c24410f06b78316c90ad91e80ad4d5b3467dab6ce26a5274e7bab49c1` | `4d5812121e79114dbf51dd646a9384c9d3c753987bc84c817f72931b568f795c` |
| MDAnalysis | `75240fe9daa8d3b4fe7eaea91d54690a87b8a788d455cd1b7a18f037d548e7d7` | `bd58a9b5d1658c42b7c2d8cdaf05fd8ad38688bdb1398ca75482f2e3b0bc4942` | `a63145d623141613b1aad028bb8aed358086fbbc10ed930dd570747fcb3e2e0c` |
| tslearn | `3352d6644cbe3b20fc3f8d740a32f95a5dd967da3c9ba2911acdc7561b46cbcf` | `5389b3fcb3455066f7d337dfbe45e651cb769e984d6c905b4af78b40a7f9e9b6` | `8a5f332a568fb9de06086c194df9bfe6d104b8acf2b95352047b5939552101f5` |
| mir_eval | `1e74fc41e239bcfa45e73b1677985dcd469e108bacaeb56b773a49c76413e18d` | `82e329a52e478032e1bbca5bbf8408564f19c25767b5948332e086617a5871a3` | `e958022298c9a505e166bc3c106d83c7ed0aed67df6a10e81f941cf34ed76637` |
| Thumbnailator | `cfa495a6ce5f4fcf3d868637659ae7b94b2f8e1516dcbeb6a9d2d4c3c54dd112` | `44a41a4aaafb06fb3f799ae8e1082e27133486ed290133be629220a1517099d7` | `4291f19e0abe413992bf5eb3ad0b4956ae231832ebde8943160e2c8c1238e50c` |

## Required decisions for each candidate

Leave every box unchecked until the public contract and corresponding private
evidence have been inspected. Record approve or reject in a separate review
receipt only after all five decisions are resolved.

| Candidate | Task contract clear | Oracle independent | Fixture roles correct | API constraints correct | No private answer in public contract | Final decision |
|---|---|---|---|---|---|---|
| RDPro | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| SedonaDB | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| MDAnalysis | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| tslearn | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| mir_eval | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| Thumbnailator | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |

The five receipt keys are `task_contract_clear`, `oracle_independent`,
`fixture_roles_correct`, `required_forbidden_apis_correct`, and
`private_answers_absent_from_public_contract`.

Private evidence root:

```text
/home/zshan011/apps/aideal/studies/2026-11-17-latest-stable-canonical/operator/independent-bank-candidates-2026-12-03-v1
```

Do not run audience evaluation until each approved candidate has an explicit,
hash-bound review receipt and a verified freeze.
