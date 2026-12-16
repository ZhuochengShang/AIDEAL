# Six examples from the AIDEAL experiment

Each example below exercises the API named in a current microbenchmark candidate, with separate public inputs that can be shared in a meeting. The abbreviated code shows what the reference computation does. Each library also has a linked puzzle contract with its exact task text, input roles, output format and API restrictions. All six public examples ran on the pinned lab runtimes and produced the stated output. [Execution receipts](PUBLIC_EXAMPLE_RESULTS.json)

The six assignment lists cover the full 2,814-target inventory. They include targets that still need independently checked tasks.

The treatment examples describe the resources available for each library. A library can have a validated alias for one API and a hint for another. Installing either resource does not show that an audience program used it. [Full assignment lists and control receipts](README.md)

## RDPro

- **Microbenchmark.** Count in-bounds pixels on a grid with half-open bounds. For a grid from (3,4) to (9,8), the point (3,4) is inside and (9,7) is outside. This Scala API can also be called from Java. [Task contract](rdpro/rdpro_ispixelinrange_bound_input.json)
- **Puzzle.** Classify two pixel positions and report the total number of tiles for the supplied raster grid. [Full puzzle and API requirements](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/independent_bank_candidates/2026-12-03-current-source-v1/rdpro/public_bank.json)
- **Alias.** The Scala wrapper `getTotalTiles(metadata)` calls `metadata.numTiles`. The Java wrapper `hasModelTransformation(metadata)` calls the original method spelled `hasModelTrasformation()`. The recorded Java audience called the original spelling in the audited target. [Scala validation](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/alias_salvage/rdpro_scala/Validation0004.scala)
- **Embedded hint.** The current Java and Scala studies have no admitted hint. The failure review found no eligible existing source exception for the selected development evidence. A compiler diagnostic about a missing method cannot trigger a message inside that method. [Authoring review](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/source_hint_authoring/2026-12-03-v3/BATCH_REVIEW.json)

```java
import edu.ucr.cs.bdlab.beast.geolite.RasterMetadata;
import java.awt.geom.AffineTransform;

public class ApiTest {
    public static void main(String[] args) {
        RasterMetadata grid = new RasterMetadata(3, 4, 9, 8, 2, 2, 0, new AffineTransform());
        System.out.println("RESULT " + grid.isPixelInRange(3, 4) + "," + grid.isPixelInRange(9, 7));
    }
}
```

Expected output: `RESULT true,false`.

## SedonaDB

Four additional candidate microbenchmarks cover polygon boundaries, closed lines, polygon holes and minimum coordinates. Each has a public task, input contract and output contract. [Inspect all four](sedonadb/FOUR_GEOMETRY_CASES.json)

- **Microbenchmark.** Compute the planar length of a line with two segments. The first segment below has length 3, the second length 4. The expected total is 7 coordinate units. [Task contract](sedonadb/sedonadb_st_length_bound_input.json)
- **Puzzle.** Construct the supplied polygon from its WKT representation, compute its planar area in SQL, and return the numeric result as JSON. [Full puzzle and API requirements](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/independent_bank_candidates/2026-12-03-current-source-v1/sedonadb/public_bank.json)
- **Alias.** From 152 eligible SQL targets, the model proposed two names for the same loader. Both `rs_fromgeotiff` and `st_fromgeoraster` forward to `RS_FromGDALRaster`. The pinned reference example supplies binary raster data. An alias preserves that input contract. Both proposals have prepared development controls and await validation on a compiled treatment wheel.
- **Embedded hint.** A development program supplied a nodata value to `RS_Tile` with padding disabled. The proposed message says “Set pad_with_no_data to true or remove the no_data_value argument.” The author's corrected SQL used `RS_Tile(RS_Example(), 128, 128, true, 0.0)`. It produced one tile on the original library. Corrections for two other APIs failed when their code imported the wrong client package. No SedonaDB hint effect has been measured. [Source and study evidence](https://github.com/ZhuochengShang/AIDEAL/blob/5221361/evidence/SEDONADB_MATCHED_STUDY_PROGRESS.md)

```python
import sedonadb

table = sedonadb.connect().sql(
    "SELECT ST_Length(ST_GeomFromText('LINESTRING (2 1, 2 4, 6 4)')) AS length"
).to_arrow_table()
print("RESULT", table.column("length")[0].as_py())
```

Expected output: `RESULT 7.0`.

## MDAnalysis

- **Microbenchmark.** Measure a bond angle with B as the vertex. The function returns radians. The public example converts the result to degrees and should obtain 90. [Task contract](mdanalysis/mdanalysis_calc_angles_bound_input.json)
- **Puzzle.** Select alpha-carbon atoms in a molecular structure and report their count, center of mass and radius of gyration. [Full puzzle and API requirements](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/independent_bank_candidates/2026-12-03-current-source-v1/mdanalysis/public_bank.json)
- **Alias.** `calculate_range_length(0, 9, 2)` forwards to `range_length` and returns 5. The error control also checks that an invalid argument raises the same exception. [Validation code](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/alias_salvage/mdanalysis/Validation0080.py)
- **Embedded hint.** Supplying `None` to `check_box` raises a `ValueError`. The edited message tells the caller to supply an array of unit cell dimensions. In the completed D1 plus hint run it appeared twice. The matched D1 trials recovered both cases in the same rounds without the hint.

```python
import numpy as np
from MDAnalysis.lib.distances import calc_angles

a = np.array([2., 3., 0.])
b = np.array([2., 1., 0.])
c = np.array([5., 1., 0.])
print("RESULT", round(float(np.degrees(calc_angles(a, b, c))), 3))
```

Expected output: `RESULT 90.0`.

## tslearn

- **Microbenchmark.** Measure longest common subsequence similarity with zero tolerance. The arrays below match on 2 and 6, giving 2/3 after normalization by the shorter series. [Task contract](tslearn/tslearn_lcss_bound_input.json)
- **Puzzle.** Classify a query time series using one nearest neighbor and dynamic time warping. Return the predicted label and the distance to its neighbor. [Full puzzle and API requirements](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/independent_bank_candidates/2026-12-03-current-source-v1/tslearn/public_bank.json)
- **Alias.** `get_cached_datasets()` delegates to `CachedDatasets.list_datasets()`. The validation checks the list and exception behavior. [Validation code](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/alias_salvage/tslearn/Validation0012.py)
- **Embedded hint.** The candidate repair referred to the internal name `X_fit_dims` and failed its corrected-program control. The study excluded that hint. Its four hint conditions have no measured score. [Source hint authoring request](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/source_hint_authoring/2026-12-03-v3/packages/tslearn/requests/batch-0001.json)

```python
from tslearn.metrics import lcss

similarity = lcss([2, 4, 6], [2, 5, 6, 7], eps=0.0)
print("RESULT", round(float(similarity), 3))
```

Expected output: `RESULT 0.667`.

## mir_eval

- **Microbenchmark.** Convert frequencies to MIDI pitches, preserving input order. At standard tuning, 440 Hz maps to MIDI 69 and twice that frequency maps to 81. [Task contract](mir_eval/mir_eval_hz_to_midi_bound_input.json)
- **Puzzle.** Evaluate an estimated note transcription against reference notes supplied in MIDI pitch units. Report precision, recall, F-measure and average overlap. [Full puzzle and API requirements](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/independent_bank_candidates/2026-12-03-current-source-v1/mir_eval/public_bank.json)
- **Alias.** `validate_beats(reference_beats, estimated_beats)` forwards to `mir_eval.beat.validate`. The alias makes the domain visible in the name.
- **Embedded hint.** `transcription.validate` explains that the number of rows in the reference interval array must equal the number of pitches. The diagnostic reached the audience. Two treatment combinations repaired this task where their corresponding baselines failed. One trial per target limits causal attribution.

```python
import numpy as np
from mir_eval.util import hz_to_midi

print("RESULT", hz_to_midi(np.array([440., 880.])).round(3).tolist())
```

Expected output: `RESULT [69.0, 81.0]`.

## Thumbnailator

- **Microbenchmark.** Resize an image to exactly the requested dimensions. The source below is 16 by 8, but the output must be 3 by 5. Preserving the original aspect ratio would violate this task. [Task contract](thumbnailator/thumbnailator_forcesize_bound_input.json)
- **Puzzle.** Fit an image inside a bounding box while preserving its aspect ratio, then report the resulting width and height. This differs from the exact-size microbenchmark. [Full puzzle and API requirements](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/independent_bank_candidates/2026-12-03-current-source-v1/thumbnailator/public_bank.json)
- **Alias.** `fromStream(stream)` constructs an `InputStreamImageSource`. The controls compare its read behavior and failures with the original constructor. [Validation code](https://github.com/ZhuochengShang/AIDEAL/blob/8e7f6cd5c487438d3ea6b088a34719ded096083b/evidence/alias_salvage/thumbnailator/Validation0026.java)
- **Embedded hint.** Calling `addFilter(null)` throws the existing `NullPointerException`. The edited message says to supply a non-null `ImageFilter`, or omit the call when no filter is needed. None of the four completed hint conditions emitted a hint marker. Their score differences therefore cannot establish a benefit from reading a hint.

```java
import java.awt.image.BufferedImage;
import net.coobird.thumbnailator.Thumbnails;

public class Candidate {
    public static void main(String[] args) throws Exception {
        BufferedImage src = new BufferedImage(16, 8, BufferedImage.TYPE_INT_RGB);
        BufferedImage out = Thumbnails.of(src).forceSize(3, 5).asBufferedImage();
        System.out.println("RESULT " + out.getWidth() + "x" + out.getHeight());
    }
}
```

Expected output: `RESULT 3x5`.
