# Independent micro-candidate review checklist

**Status: awaiting human review. No candidate is approved, frozen, or assigned
to development or held-out evaluation.**

This checklist contains only public task contracts and redacted fingerprints.
Inspect the corresponding private evidence in place on the lab host. Do not
copy fixtures, correct answers, checker code, or control programs into Git or
an audience prompt.

## Public candidate contracts

| Library | Candidate | Goal | Fixture role | Required API | Forbidden API |
|---|---|---|---|---|---|
| RDPro | `rdpro_tile_id_at_pixel_01` | Determine a row-major tile ID for a supplied pixel. | `tile_query`: raster bounds, tile dimensions, and one query pixel | `RasterMetadata.getTileIDAtPixel` | `AIDEALAliases.tileIdForPixel` |
| SedonaDB | `sedonadb_point_distance_01` | Compute planar distance between two supplied point geometries. | `point_pair`: two point WKT strings | `ST_Distance` | `shapely.geometry` |
| Thumbnailator | `thumbnailator_scale_dimensions_01` | Scale an in-memory image and report output dimensions. | `scale_spec`: source dimensions and a scale factor | `Thumbnails.Builder.scale` | `Image.getScaledInstance` |

## Redacted evidence bindings

| Library | Candidate SHA-256 | Validation receipt 1 | Validation receipt 2 |
|---|---|---|---|
| RDPro | `3c234230270fcfd232a3a258037d5165a8c10f9d443aab055bb260f0c343d216` | `74108083651ad61dcf5d43a4fe22c9f642e11609c3ca516030151d2b25c5ffb8` | `f96f13b45c5ea832d5a665d4c1e85f4d788a8a68f820ba0991b43c3cd7a61779` |
| SedonaDB | `e1ce598f50bfbc2a15678c7b1ec5df7b9692ff9366f009cb246ecd01009d8c1e` | `5ac12fba25b4a1d9344c8bae758473bf362a987c2ff67b0748152ace027e2b7f` | `c24d9d7b014da5d44f71909b068387dce7fa11f18aa33a3ace006dc8514b2f7d` |
| Thumbnailator | `36dbbf13306b6264f4bb16db0dfb405e1a9125f243359b23a848b74353b36eb0` | `402f4b639dc564fe74b40ab8120371bc248f89bf60a645f6898790c35cf23724` | `caad7f720185e7be8e056053d180310c222475d1d51077447a2dff737771c062` |

## Required human decisions

Leave every box unchecked until both the public contract and its private
evidence have been inspected. A review receipt must bind the candidate and both
validation receipts before freezing.

| Candidate | Contract clear | Checker independent | Fixture role correct | API constraints correct | Public contract contains no private answer | Final decision |
|---|---|---|---|---|---|---|
| RDPro micro | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| SedonaDB micro | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |
| Thumbnailator micro | ☐ | ☐ | ☐ | ☐ | ☐ | ☐ Approve / ☐ Reject |

After approval, record which distinct case is development evidence and which is
held out. Do not use the held-out case, its diagnostics, or its private evidence
to author D2.
