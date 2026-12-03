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
| MDAnalysis | `mdanalysis_ca_structure_summary_02` | Puzzle / medium | `structure`: one PDB molecular structure | `MDAnalysis.Universe`; `Universe.select_atoms`; `AtomGroup.center_of_mass`; `AtomGroup.radius_of_gyration` | None |
| tslearn | `tslearn_dtw_distance_01` | Micro / easy | `series`: two one-dimensional numeric series | `tslearn.metrics.dtw` | `scipy.spatial.distance` |
| tslearn | `tslearn_dtw_nearest_neighbor_02` | Puzzle / medium | `classification`: labeled training series and one query | `KNeighborsTimeSeriesClassifier`; `fit`; `predict`; `kneighbors` | `sklearn.neighbors.KNeighborsClassifier` |
| mir_eval | `mir_eval_beat_f_measure_01` | Micro / easy | `beats`: reference beats, estimated beats, and matching window | `mir_eval.beat.f_measure` | `sklearn.metrics.f1_score` |
| mir_eval | `mir_eval_note_transcription_report_02` | Puzzle / medium | `transcription`: reference and estimated intervals with MIDI pitches | `mir_eval.util.midi_to_hz`; `mir_eval.transcription.evaluate` | `sklearn.metrics.f1_score` |
| Thumbnailator | `thumbnailator_fit_dimensions_02` | Puzzle / easy | `dimensions`: source and maximum output dimensions | `Thumbnails.of`; `Thumbnails.Builder.size` | `Image.getScaledInstance` |

## Redacted evidence bindings

| Library | Candidate SHA-256 | Clean validation 1 | Clean validation 2 |
|---|---|---|---|
| RDPro | `1d505200ca5cfe4051a1cd7717bbdbf56c5e1f0b96d553ad932fc9b2b608278e` | `2ef05da50beb1a5c2b95d04a00b64ba509f0f9ddfb2e10cd50efce8d98287740` | `d381a104f9386b9b0211fc14d1eda72d4cf77829cb761fd1492a65355827662b` |
| SedonaDB | `d92b96b6fdd64a5d8e7fbac3701b76233472cb449999ef3ebf6fbd405cd55fe8` | `fb1ba59c24410f06b78316c90ad91e80ad4d5b3467dab6ce26a5274e7bab49c1` | `4d5812121e79114dbf51dd646a9384c9d3c753987bc84c817f72931b568f795c` |
| MDAnalysis (2 cases) | `50642ecb49223bfb6913f5e08d3e260a7f3881ddf6f7b4aa7bf09cdf4deb95a2` | `c83d5c3fd833d70062327effb6fb14db56b806db92ab47a8e76c3aeb2456f5ad` | `8628c454027c620d996c1c4203770de9eb30cd314d3bc203f4ca5995c1696f0b` |
| tslearn (2 cases) | `c291193c7043fe584c50e90b0b8578ebbba0d93f5b913f4a24c46c92c5dd6d10` | `f535b98fdf846770e4ff9b52e496035fdabeecfa847fc94935e3bfbd2ce58cc8` | `6c5b9f6a919ec82ae18d1e4b2c957599afd6a41c3c89673b227b89798d96a703` |
| mir_eval (2 cases) | `f8a3bc72c349a234d6778bf3bd4113f0eac18f71ec62f007a5a110807700d73e` | `900d444b35c0ee2682fa6eca38c3cc342e26ab80b6ddd9f8810261fb928f31f7` | `35ff679abf76591c4e1d16a6a321f30ef7c16e3c689741392f8f1ca313baaeea` |
| Thumbnailator | `cfa495a6ce5f4fcf3d868637659ae7b94b2f8e1516dcbeb6a9d2d4c3c54dd112` | `44a41a4aaafb06fb3f799ae8e1082e27133486ed290133be629220a1517099d7` | `4291f19e0abe413992bf5eb3ad0b4956ae231832ebde8943160e2c8c1238e50c` |

## Required decisions for each candidate

Leave every box unchecked until the public contract and corresponding private
evidence have been inspected. Record approve or reject in a separate review
receipt only after all five decisions are resolved.

| Candidate | Task contract clear | Oracle independent | Fixture roles correct | API constraints correct | No private answer in public contract | Final decision |
|---|---|---|---|---|---|---|
| RDPro | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| SedonaDB | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| MDAnalysis (micro + puzzle package) | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| tslearn (micro + puzzle package) | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| mir_eval (micro + puzzle package) | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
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
