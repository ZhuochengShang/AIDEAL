# RDPro Scala initial compiler diagnostics

Run `python3 -B verify_rdpro.py` from this directory in the release checkout. To use a different location, pass the path to the released `review-2026-12-27/paired-apis.csv` as the first argument. The check runs offline with the Python standard library.

Each row in [rdpro-r0.csv](rdpro-r0.csv) identifies one API by the one-based data row in the full paired file, excluding the header. O means Original and R means README only. The first pass is the earliest credited round, or `-` for no credited pass. The initial categories are mutually exclusive.

| Initial status | Original | README only |
|---|---:|---:|
| Credited pass | 21 | 14 |
| Pass withheld during screening | 1 | 0 |
| Compiler rejected metadata access on the raster collection | 62 | 47 |
| Other compiler error | 170 | 181 |
| Runtime failure | 7 | 19 |
| Total | 261 | 261 |

Of 522 trials, 486 failed during compilation or execution at R0. One additional initial pass lost credit during review and never entered repair. That trial contributes to the screened denominator for API passes but has no failure diagnostic.

We counted `rdd_metadata` only when the first compiler diagnostic read `value metadata is not a member of edu.ucr.cs.bdlab.beast.cg.SpatialDataTypes.RasterRDD[Array[Float]]`. We checked the offending line in each of the 109 programs against the diagnostic. They covered 71 distinct APIs. One Original program passed at R1 and another at R2. The other 107 did not pass by R2. A later failure can have a different cause.

The public check verifies counts and recovery against the released outcomes and broad error classes. It cannot independently reconstruct the finer diagnostic flags without the private compiler logs. Both conditions in this comparison have hints disabled.

## Conditions with hints enabled

The remaining columns describe the four separate conditions that enable hints. H adds hints to Original, RH adds hints to Generated, AH adds aliases and hints to Original, and RAH adds both to Generated. The `repairs` fields count repair requests in each trial. The verifier reads actual hint delivery from the corresponding `*_seen` fields of the paired file and checks totals against `hint-counts.csv` in the same folder.

| Condition | Credited at R0 | Withheld at R0 | Compiler errors | Runtime errors | Hints delivered / repair requests |
|---|---:|---:|---:|---:|---:|
| H | 21 | 1 | 232 | 7 | 1 / 459 |
| RH | 14 | 0 | 228 | 19 | 2 / 479 |
| AH | 20 | 1 | 233 | 7 | 1 / 462 |
| RAH | 13 | 0 | 228 | 20 | 2 / 475 |
| Total | 68 | 2 | 921 | 53 | 6 / 1,875 |

Compilation stopped 921 of 974 recorded initial failures before the program could raise an exception. A later repair could still reach one. In these runs, all six hint deliveries occurred in four trials on the same API, each of which had a runtime error at R0. The four conditions cover 1,044 initial attempts on 261 APIs.
