# Independent micro-candidate expansion

This directory adds one public microbenchmark candidate for RDPro, SedonaDB,
and Thumbnailator. Each library already has a separate public puzzle candidate
in `../2026-12-03-current-source-v1/`. Together, the two distinct case IDs can
support a future development/held-out split after human review and freezing.

| Library | New public micro candidate | Existing public puzzle candidate | Control status |
|---|---|---|---|
| RDPro | `rdpro_tile_id_at_pixel_01` | `rdpro_raster_bounds_and_tiles_01` | 3 controls x 2 clean validations |
| SedonaDB | `sedonadb_point_distance_01` | `sedonadb_polygon_area_01` | 3 controls x 2 clean validations |
| Thumbnailator | `thumbnailator_scale_dimensions_01` | `thumbnailator_fit_dimensions_02` | 3 controls x 2 clean validations |

For each new case, the reference control executed, passed the independent
checker, reached the required API, and avoided the forbidden API. The
wrong-output control reached the required API but was rejected by the checker.
The no-target control produced the correct result but was rejected because it
did not reach the required API. The complete three-control protocol passed
twice for every candidate, and no model or provider call occurred.

Only public contracts and redacted hashes are stored here. Fixtures, correct
answers, checker code, and all three control programs remain in private lab
storage. They are not audience inputs and are not committed to Git.

These candidates are **not approved, frozen, or evaluated**. The
[review checklist](REVIEW_CHECKLIST.md) must be completed by a human before a
candidate can enter a development or held-out split. The split roles must then
be recorded explicitly; this preparation does not assign either case to a
role.
