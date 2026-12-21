# RDPro Scala · Finding a tile

A raster is a grid of pixels, stored in smaller rectangles called tiles. A task gives the agent a pixel position and the number of storage slots per tile. The program must find the tile with `RasterMetadata.getTileIDAtPixel`, then return the tile ID and its first and last slot.

For example, if tile 3 owns eight slots, its range is 24 through 31. This arithmetic illustration is separate from the evaluation inputs. The library lookup determines the tile ID.

The revised README included an example that constructs a transform and metadata before looking up the last valid pixel. The development example computed clipped tile dimensions. The evaluation asked for the storage range. The initial program passed using original documentation, failed through the second repair using generated documentation and passed immediately using the revision.

| Independent checks | Original | Generated | Revised |
|---|---:|---:|---:|
| Direct API tasks | 5/10 | 3/10 | **6/10** |
| Guided puzzles | 4/10 | 6/10 | **7/10** |
| All tasks | 9/20 | 9/20 | **13/20** |

[Outcomes for all 20 tasks](tasks.csv) show the first passing attempt in each fresh trial. The experiment reused previously studied tasks, so it is a replication. Three of 261 entries changed after separate development checks. All 20 revised prompts included at least one edited example. Only one of the four additional passes directly targeted an edited API. These observations do not isolate the effect of any individual edit.
